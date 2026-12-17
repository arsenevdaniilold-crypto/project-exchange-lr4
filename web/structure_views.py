from collections import defaultdict

from django import forms
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from modules.access import repository, structure
from modules.access.models import DepartmentLevel
from web.auth_views import request_account


class DepartmentForm(forms.Form):
    name = forms.CharField(label="Название", max_length=180)


class NewDepartmentForm(DepartmentForm):
    parent_id = forms.TypedChoiceField(label="Вышестоящее подразделение", coerce=int)
    field_order = ["parent_id", "name"]


@never_cache
@require_http_methods(["GET", "POST"])
def department_tree(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    structure.require_structure_admin(account.pk)
    departments = list(structure.university_structure())
    root = next(department for department in departments if department.level == DepartmentLevel.UNIVERSITY)
    children = defaultdict(list)
    for department in departments:
        children[department.parent_id].append(department)
    faculties = [(faculty, children[faculty.pk]) for faculty in children[root.pk]]
    form = NewDepartmentForm(request.POST if request.method == "POST" else None)
    form.fields["parent_id"].choices = [(root.pk, root.name), *((faculty.pk, faculty.name) for faculty, _ in faculties)]
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            try:
                structure.add_department(user_id=account.pk, **form.cleaned_data)
            except ObjectDoesNotExist:
                form.add_error("parent_id", "Подразделение больше недоступно.")
            except ValidationError as invalid:
                form.add_error("parent_id", invalid)
            else:
                return redirect("department_tree")
    return render(request, "department_tree.html", {
        "account": account, "root": root, "faculties": faculties, "form": form,
    }, status=status)


@never_cache
@require_http_methods(["GET", "POST"])
def department_editor(request, department_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    structure.require_structure_admin(account.pk)
    department = repository.get_department(department_id)
    if department is None or department.level == DepartmentLevel.UNIVERSITY:
        raise Http404
    form = DepartmentForm(request.POST if request.method == "POST" else None, initial={"name": department.name})
    status = 200
    if request.method == "POST":
        status = 400
        action = request.POST.get("action")
        try:
            if action == "delete":
                structure.change_department(user_id=account.pk, department_id=department_id)
                return redirect("department_tree")
            if action != "rename":
                return HttpResponseBadRequest("Выберите действие с подразделением.")
            if form.is_valid():
                structure.change_department(user_id=account.pk, department_id=department_id, **form.cleaned_data)
                return redirect("department_tree")
        except ObjectDoesNotExist:
            raise Http404 from None
        except ValidationError as invalid:
            form.add_error(None, invalid)
    return render(request, "department_editor.html", {
        "account": account, "department": department, "form": form,
    }, status=status)
