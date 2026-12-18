from django import forms
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from modules.audit.browse import journal, snapshot_pair
from modules.access.role_admin import restore_role
from modules.moderation.grading import restore_grade
from modules.moderation.repository import get_setting
from modules.projects.editing import restore_revision
from web.auth_views import request_account


LABELS = {
    "actions": "Журнал действий", "logins": "Журнал входов", "errors": "Журнал ошибок",
}
ACTIONS = {"create": "Создание", "update": "Изменение", "delete": "Удаление", "withdraw": "Снятие",
           "rollback": "Откат", "cancel": "Отмена"}
ENTITIES = {"account": "Учётная запись", "role": "Роль", "project": "Проект", "grade": "Оценка",
            "comment": "Комментарий", "class": "Класс", "class_member": "Участник класса",
            "class_material": "Материал", "subject": "Предмет", "system_setting": "Настройка",
            "department": "Подразделение"}
FIELDS = {"value": "Оценка", "kind": "Вид", "title": "Название", "topic": "Тема", "description": "Описание",
          "subject": "Предмет", "role": "Роль", "status": "Статус", "moderator_id": "Модератор",
          "project_count": "Число проектов", "user_id": "Пользователь", "department_id": "Подразделение"}


class JournalForm(forms.Form):
    user_id = forms.IntegerField(label="ID пользователя", min_value=1, max_value=2**63 - 1, required=False)
    start = forms.DateField(label="С даты", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(label="По дату", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    event = forms.ChoiceField(label="Тип события", required=False)

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            raise forms.ValidationError("Начало периода позже его окончания.")
        return data


def _describe(snapshot):
    return [(FIELDS.get(key, key), value.get("name") if isinstance(value, dict) else value)
            for key, value in snapshot.items()]


def _restorable(row):
    if row.entity_type == "role":
        return row.action in {"create", "delete"} and "role" in (row.old_value or row.new_value or {})
    if row.action != "update":
        return False
    if row.entity_type == "grade":
        return "value" in (row.old_value or {}) and "project_id" in (row.new_value or {})
    return row.entity_type == "project" and "revision_id" in (row.new_value or {})


@never_cache
@require_POST
def rollback(request, entry_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    try:
        entry = journal(account.pk, "actions").get(pk=entry_id)
        if not _restorable(entry):
            raise ValidationError("Эта операция не поддерживает откат.")
        if entry.entity_type == "grade":
            restore_grade(account.pk, entry)
        elif entry.entity_type == "role":
            restore_role(account.pk, entry)
        else:
            restore_revision(account.pk, entry, int(get_setting("project_lock_minutes")))
    except ObjectDoesNotExist:
        raise Http404 from None
    except ValidationError as error:
        return render(request, "rollback_error.html", {"account": account, "error": error.messages[0]}, status=409)
    return redirect("action_log")


@never_cache
@require_safe
def journal_view(request, kind):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    rows = journal(account.pk, kind)
    form = JournalForm(request.GET)
    if kind == "actions":
        choices = ACTIONS.items()
    elif kind == "logins":
        choices = [("success", "Успешный вход"), ("failure", "Отказ")]
    else:
        choices = [(source, source) for source in rows.order_by("source").values_list("source", flat=True).distinct()]
    form.fields["event"].choices = [("", "Все события"), *choices]
    if form.is_valid():
        filters = form.cleaned_data
        if filters["user_id"]:
            rows = rows.filter(user_id=filters["user_id"])
        timestamp = "attempted_at" if kind == "logins" else "created_at"
        for field, lookup in (("start", "gte"), ("end", "lte")):
            if filters[field]:
                rows = rows.filter(**{f"{timestamp}__date__{lookup}": filters[field]})
        if filters["event"]:
            event = filters["event"]
            condition = {"actions": {"action": event}, "logins": {"success": event == "success"},
                         "errors": {"source": event}}
            rows = rows.filter(**condition[kind])
    else:
        rows = rows.none()
    page = Paginator(rows, 20).get_page(request.GET.get("page"))
    if kind == "actions":
        for row in page:
            row.action_label = ACTIONS.get(row.action, row.action)
            row.entity_label = ENTITIES.get(row.entity_type, row.entity_type)
            row.restorable = _restorable(row)
            before, after = snapshot_pair(row)
            row.before, row.after = _describe(before), _describe(after)
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "journal.html", {
        "account": account, "title": LABELS[kind], "kind": kind, "form": form,
        "page": page, "query": query.urlencode(),
    }, status=200 if form.is_valid() else 400)
