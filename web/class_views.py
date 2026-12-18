"""Страницы классов и операции над составом."""

from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_http_methods, require_safe

from modules.access import permissions, users
from modules.access.models import Role
from modules.classes import management_service, repository, service
from web.auth_views import request_account
from web.material_views import MaterialForm
from modules.classes.materials import material_list


class ClassForm(forms.Form):
    name = forms.CharField(label="Название класса", max_length=180)
    department = forms.TypedChoiceField(label="Подразделение", coerce=int)


class StudentForm(forms.Form):
    email = forms.EmailField(label="Почта студента", max_length=254)


class GroupForm(forms.Form):
    group = forms.TypedChoiceField(label="Учебная группа", coerce=int)


class RemovalForm(forms.Form):
    student_id = forms.IntegerField(min_value=1)


@require_safe
def class_list(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    return render(request, "class_list.html", {
        "account": account,
        "memberships": service.get_classes_of(account.pk),
        "can_create": bool(permissions.departments_for_role(account.pk, Role.TEACHER)),
    })


@require_http_methods(["GET", "POST"])
def class_create(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    departments = permissions.departments_for_role(account.pk, Role.TEACHER)
    if not departments:
        raise PermissionDenied
    form = ClassForm(request.POST if request.method == "POST" else None)
    form.fields["department"].choices = [(entry["id"], entry["name"]) for entry in departments]
    if form.is_valid():
        classroom = management_service.create_class(
            teacher_id=account.pk, department_id=form.cleaned_data["department"], name=form.cleaned_data["name"],
        )
        return redirect("class_detail", class_id=classroom.pk)
    return render(request, "class_create.html", {"account": account, "form": form})


@sensitive_variables()
@sensitive_post_parameters("student-email")
@require_http_methods(["GET", "POST"])
def class_detail(request, class_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    classroom = repository.find_class(class_id)
    if classroom is None:
        raise Http404
    teacher = service.is_teacher_of(account.pk, class_id)
    can_view_roster = permissions.can_see_personal_data(
        account.pk, classroom.department_id, teaches_student=teacher,
    )
    participant = teacher or service.is_student_of(account.pk, class_id)
    if not can_view_roster and not participant:
        raise PermissionDenied
    if request.method == "POST" and not teacher:
        raise PermissionDenied
    groups = users.get_groups_in_departments(management_service.classroom_department_ids(classroom)) if teacher else []
    student_form = StudentForm(prefix="student")
    group_form = GroupForm(prefix="group")
    group_form.fields["group"].choices = [(group["id"], group["name"]) for group in groups]
    notice = ""
    error = ""
    if request.method == "POST":
        try:
            notice = _change_students(request, account.pk, class_id, group_form.fields["group"].choices)
        except ValidationError as invalid:
            error = " ".join(invalid.messages)
    ids = list(repository.student_ids(class_id)) if can_view_roster else []
    profiles = {profile["id"]: profile for profile in users.get_active_users(ids)}
    roster = [profiles.get(student_id, {"id": student_id, "full_name": "Участник без активной учётной записи"})
              for student_id in ids]
    return render(request, "class_detail.html", {
        "account": account, "classroom": classroom, "teacher": teacher, "can_view_roster": can_view_roster,
        "participant": participant, "materials": material_list(class_id) if participant else [],
        "material_form": MaterialForm() if teacher else None,
        "roster": roster, "student_form": student_form, "group_form": group_form, "groups": groups,
        "notice": notice, "error": error,
    }, status=400 if error else 200)


@sensitive_variables()
def _change_students(request, teacher_id, class_id, group_choices):
    action = request.POST.get("action")
    if action == "student":
        form = StudentForm(request.POST, prefix="student")
        if form.is_valid():
            added = management_service.enroll_by_email(
                teacher_id=teacher_id, class_id=class_id, email=form.cleaned_data["email"],
            )
            return f"Добавлено студентов: {added}."
    elif action == "group":
        form = GroupForm(request.POST, prefix="group")
        form.fields["group"].choices = group_choices
        if form.is_valid():
            added = management_service.enroll_group(
                teacher_id=teacher_id, class_id=class_id, group_id=form.cleaned_data["group"],
            )
            return f"Добавлено студентов: {added}."
    elif action == "remove":
        form = RemovalForm(request.POST)
        if form.is_valid():
            management_service.remove_student(
                teacher_id=teacher_id, class_id=class_id, student_id=form.cleaned_data["student_id"],
            )
            return "Состав класса обновлён."
    raise ValidationError("Проверьте данные формы.")
