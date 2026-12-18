from datetime import date, timedelta

from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from modules.access.models import Department, DepartmentLevel, Role
from modules.access.repository import assign_role
from modules.accounts.repository import issue_session
from modules.audit.service import record
from modules.moderation.models import Grade
from modules.moderation.test_storage import create_grade_fixture
from modules.projects.models import Comment, ProjectLike
from modules.reports.models import ActivityReport
from modules.reports.service import generate_manual, scheduled_reports


class ActivityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = Department.objects.get(level=DepartmentLevel.UNIVERSITY)
        cls.faculty = Department.objects.create(name="Факультет", level="faculty", parent=cls.root)
        cls.chair = Department.objects.create(name="Первая", level="chair", parent=cls.faculty)
        cls.second = Department.objects.create(name="Вторая", level="chair", parent=cls.faculty)
        cls.admin, cls.manager, cls.student = [cls.add_project(cls.chair) for _ in range(3)]
        cls.add_project(cls.second)
        assign_role(user=cls.admin, role=Role.ADMIN)
        assign_role(user=cls.manager, role=Role.MANAGER, department=cls.chair)
        project = cls.student.authored_projects.get()
        for index in range(4):
            Comment.objects.create(project=project, author=cls.admin, body=str(index))
        Comment.objects.create(project=project, author=cls.admin, body="Закрытый", is_grade_feedback=True)
        Comment.objects.create(project=project, author=cls.admin, body="Ранее",
                               created_at=timezone.now() - timedelta(days=100))
        for person in (cls.admin, cls.manager):
            ProjectLike.objects.create(project=project, user=person)
            Grade.objects.create(project=project, author=person, value=4, kind="review")

    @staticmethod
    def add_project(department):
        author, classroom, project = create_grade_fixture()
        classroom.department = department
        classroom.save(update_fields=["department"])
        record(user_id=author.pk, action="update", entity_type="project", entity_id=project.pk,
               new_value={"status": "approved", "moderator_id": author.pk})
        return author

    def signed_in(self, user):
        client = Client()
        _, token = issue_session(user=user, ip="127.0.0.1")
        client.cookies[settings.SESSION_COOKIE_NAME] = token
        return client

    def test_kp09_and_scope(self):
        day = timezone.localdate()
        fields = {"start": day.isoformat(), "end": day.isoformat(), "department_id": self.chair.pk}
        url = reverse("reports")
        admin = self.signed_in(self.admin)
        self.assertEqual(self.signed_in(self.student).get(url).status_code, 403)
        response = admin.post(url, fields)
        report = ActivityReport.objects.get()
        self.assertRedirects(response, reverse("report_detail", args=[report.pk]))
        self.assertEqual((report.projects, report.comments, report.likes, report.grades, report.decisions), (3, 4, 2, 2, 3))
        other = generate_manual(self.admin.pk, self.second.pk, day, day)
        faculty = generate_manual(self.admin.pk, self.faculty.pk, day, day)
        self.assertEqual(faculty.projects, report.projects + other.projects)
        manager = self.signed_in(self.manager)
        self.assertEqual(manager.post(url, {**fields, "department_id": self.second.pk}).status_code, 403)
        self.assertEqual(manager.get(reverse("report_detail", args=[other.pk])).status_code, 403)
        self.assertNotContains(manager.get(url), self.second.name)

    def test_monday_and_month_start_are_idempotent(self):
        for _ in range(2):
            scheduled_reports(date(2026, 6, 1))
        for kind, start in (("week", date(2026, 5, 25)), ("month", date(2026, 5, 1))):
            rows = ActivityReport.objects.filter(kind=kind, start=start, end=date(2026, 5, 31))
            self.assertEqual(rows.count(), Department.objects.count())
