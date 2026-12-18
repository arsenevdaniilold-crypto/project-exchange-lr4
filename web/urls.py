"""Маршруты веб-слоя."""

from django.urls import path

from web import auth_views, class_views, comment_views, grade_views, moderation_views, project_upload_views, project_views, views
from web.search_views import project_catalog, project_search
from web import notification_views
from web import project_archive_views
from web import project_edit_views
from web import password_reset_views
from web.profile_views import profile
from web import subject_admin_views
from web import structure_views
from web.journal_views import journal_view, rollback
from web import material_views
from web import report_views
from web import account_admin_views
from web.settings_views import system_settings
from web.registration_views import CONFIRMATION_PATH, confirm_registration, register, resend_confirmation


urlpatterns = [
    path("journals/actions/<int:entry_id>/rollback/", rollback, name="rollback"),
    path("journals/actions/", journal_view, {"kind": "actions"}, name="action_log"),
    path("journals/logins/", journal_view, {"kind": "logins"}, name="login_log"),
    path("journals/errors/", journal_view, {"kind": "errors"}, name="error_log"),
    path("classes/<int:class_id>/materials/", material_views.material_upload, name="material_upload"),
    path("classes/<int:class_id>/materials/<int:material_id>/", material_views.material_download, name="material_download"),
    path("classes/<int:class_id>/materials/<int:material_id>/remove/", material_views.material_remove, name="material_remove"),
    path("reports/", report_views.reports, name="reports"),
    path("reports/<int:report_id>/", report_views.report_detail, name="report_detail"),
    path("", views.home, name="home"),
    path("login/", auth_views.sign_in, name="sign_in"),
    path("password/reset/", password_reset_views.request_password_reset, name="password_reset_request"),
    path("password/reset/complete/", password_reset_views.complete_password_reset, name="password_reset_complete"),
    path("register/", register, name="register"),
    path(CONFIRMATION_PATH.lstrip("/"), confirm_registration, name="confirm_registration"),
    path("register/resend/", resend_confirmation, name="resend_confirmation"),
    path("logout/", auth_views.sign_out, name="sign_out"),
    path("cabinet/", auth_views.cabinet, name="cabinet"),
    path("profile/", profile, name="profile"),
    path("profile/<int:user_id>/", profile, name="profile_by_id"),
    path("cabinet/settings/", system_settings, name="system_settings"),
    path("cabinet/subjects/", subject_admin_views.subjects_page, name="subjects_admin"),
    path("cabinet/subjects/<int:subject_id>/", subject_admin_views.subject_editor, name="subject_editor"),
    path("cabinet/departments/", structure_views.department_tree, name="department_tree"),
    path("cabinet/departments/<int:department_id>/", structure_views.department_editor, name="department_editor"),
    path("cabinet/accounts/", account_admin_views.account_search, name="account_search"),
    path("cabinet/accounts/<int:user_id>/roles/", account_admin_views.account_roles, name="account_roles"),
    path("cabinet/accounts/<int:user_id>/status/", account_admin_views.account_status_view, name="account_status"),
    path("notifications/", notification_views.notification_list, name="notification_list"),
    path("notifications/read-all/", notification_views.read_all_notifications, name="notification_read_all"),
    path("notifications/<int:notice_id>/read/", notification_views.read_notification, name="notification_read_one"),
    path("classes/", class_views.class_list, name="class_list"),
    path("classes/new/", class_views.class_create, name="class_create"),
    path("classes/<int:class_id>/", class_views.class_detail, name="class_detail"),
    path("projects/upload/", project_upload_views.project_upload, name="project_upload"),
    path("projects/search/", project_search, name="project_search"),
    path("projects/catalog/", project_catalog, name="project_catalog"),
    path("projects/<int:project_id>/", project_views.project_detail, name="project_detail"),
    path("projects/<int:project_id>/edit/", project_edit_views.project_edit, name="project_edit"),
    path("projects/<int:project_id>/history/", project_edit_views.project_history, name="project_history"),
    path("projects/<int:project_id>/download/", project_views.project_download, name="project_download"),
    path("projects/<int:project_id>/like/", project_views.project_like, name="project_like"),
    path("projects/<int:project_id>/cancel/", project_archive_views.cancel_project, name="project_cancel"),
    path("projects/<int:project_id>/archive/", project_archive_views.archive_project_view, name="project_archive"),
    path("projects/<int:project_id>/grade/", grade_views.project_grade, name="project_grade"),
    path("projects/<int:project_id>/comments/", comment_views.add_project_comment, name="add_project_comment"),
    path("projects/<int:project_id>/comments/<int:comment_id>/delete/", comment_views.delete_project_comment,
         name="delete_project_comment"),
    path("moderation/", moderation_views.moderation_queue, name="moderation_queue"),
    path("moderation/<int:project_id>/", moderation_views.moderation_review, name="moderation_review"),
    path("moderation/<int:project_id>/withdraw/", moderation_views.moderation_withdraw, name="moderation_withdraw"),
    path("moderation/<int:project_id>/best-mark/", moderation_views.moderation_best_mark, name="moderation_best_mark"),
]
