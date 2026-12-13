"""Маршруты веб-слоя."""

from django.urls import path

from web import auth_views, class_views, project_upload_views, views


urlpatterns = [
    path("", views.home, name="home"),
    path("login/", auth_views.sign_in, name="sign_in"),
    path("logout/", auth_views.sign_out, name="sign_out"),
    path("cabinet/", auth_views.cabinet, name="cabinet"),
    path("classes/", class_views.class_list, name="class_list"),
    path("classes/new/", class_views.class_create, name="class_create"),
    path("classes/<int:class_id>/", class_views.class_detail, name="class_detail"),
    path("projects/upload/", project_upload_views.project_upload, name="project_upload"),
]
