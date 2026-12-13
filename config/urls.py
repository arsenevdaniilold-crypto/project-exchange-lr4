"""Корневой маршрутизатор приложения."""

from django.urls import include, path


urlpatterns = [path("", include("web.urls"))]
