from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from modules.access.permissions import can_see_report
from modules.reports.models import ActivityReport
from modules.reports.service import generate_manual, report_departments
from web.auth_views import request_account


class ReportForm(forms.Form):
    department_id = forms.IntegerField(label="Подразделение", min_value=1, widget=forms.Select)
    start = forms.DateField(label="С даты", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    end = forms.DateField(label="По дату включительно", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))


@never_cache
@require_http_methods(["GET", "POST"])
def reports(request):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    departments = report_departments(account.pk)
    if not departments:
        raise PermissionDenied
    form = ReportForm(request.POST if request.method == "POST" else None)
    form.fields["department_id"].widget.choices = sorted(departments.items(), key=lambda entry: entry[1])
    if form.is_valid():
        try:
            report = generate_manual(account.pk, **form.cleaned_data)
        except ValidationError as invalid:
            form.add_error(None, invalid)
        else:
            return redirect("report_detail", report_id=report.pk)
    rows = ActivityReport.objects.filter(department_id__in=departments).select_related("department")
    page = Paginator(rows, 20).get_page(request.GET.get("page"))
    return render(request, "reports.html", {"account": account, "form": form, "page": page},
                  status=400 if form.is_bound else 200)


@never_cache
@require_safe
def report_detail(request, report_id):
    account = request_account(request)
    if account is None:
        return redirect("sign_in")
    report = get_object_or_404(ActivityReport.objects.select_related("department"), pk=report_id)
    if not can_see_report(account.pk, report.department_id):
        raise PermissionDenied
    return render(request, "report_detail.html", {"account": account, "report": report})
