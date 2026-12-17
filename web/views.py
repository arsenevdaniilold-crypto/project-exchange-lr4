"""Обработчики страниц."""

from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
from web.auth_views import request_account


@never_cache
@require_safe
def home(request):
    return render(request, "home.html", {"account": request_account(request)})
