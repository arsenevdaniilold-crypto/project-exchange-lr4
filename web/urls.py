"""Маршруты веб-слоя."""

from django.urls import path

from web import auth_views, views


urlpatterns = [
    path("", views.home, name="home"),
    path("login/", auth_views.sign_in, name="sign_in"),
    path("logout/", auth_views.sign_out, name="sign_out"),
    path("cabinet/", auth_views.cabinet, name="cabinet"),
]
