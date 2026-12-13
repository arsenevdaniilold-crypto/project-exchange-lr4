from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone as datetime_timezone
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import TransactionTestCase, override_settings

from modules.access.models import Department, DepartmentLevel
from modules.accounts.models import UserAccount
from modules.classes.models import StudyClass

from .models import Project, ProjectStatus, Subject
from .quota import DailyUploadLimitReached, reserve_daily_upload


@override_settings(TIME_ZONE="Asia/Yekaterinburg")
class DailyQuotaTests(TransactionTestCase):
    def setUp(self):
        self.current_time = datetime(2026, 12, 14, 18, 59, tzinfo=datetime_timezone.utc)
        department, _ = Department.objects.get_or_create(
            level=DepartmentLevel.UNIVERSITY, defaults={"name": "Университет"},
        )
        author = UserAccount.objects.create(pd_consent_at=self.current_time, status="active")
        study_class = StudyClass.objects.create(name="Класс А", department=department, created_by=author)
        subject, _ = Subject.objects.get_or_create(name="Информатика")
        # Django flush не видит таблицы из схем вне search_path, поэтому очищаем свои данные явно.
        self.addCleanup(author.delete)
        self.addCleanup(study_class.delete)
        self.addCleanup(Project.objects.filter(study_class_id=study_class.pk).delete)
        self.fields = {
            "author_id": author.pk, "study_class_id": study_class.pk, "subject_id": subject.pk,
            "title": "Учебная работа", "topic": "Тема", "description": "Описание",
            "file_name": "work.docx", "file_format": "docx", "file_size": 1024,
        }

    def test_quota_includes_archived_and_rejected_resets_at_server_midnight(self):
        Project.objects.bulk_create([
            Project(
                **self.fields, file_key=uuid4().hex, created_at=self.current_time,
                status=ProjectStatus.REJECTED, archived_at=self.current_time,
            )
            for _ in range(500)
        ])
        with patch("modules.projects.quota.timezone.now", return_value=self.current_time):
            with self.assertRaises(DailyUploadLimitReached), reserve_daily_upload():
                self.fail("Лимит не сработал.")
        next_day = self.current_time + timedelta(minutes=1)
        with patch("modules.projects.quota.timezone.now", return_value=next_day), reserve_daily_upload() as created_at:
            Project.objects.create(**self.fields, file_key=uuid4().hex, created_at=created_at)
        self.assertEqual(Project.objects.count(), 501)

    def test_two_parallel_transactions_cannot_take_the_last_slot(self):
        Project.objects.bulk_create([
            Project(**self.fields, file_key=uuid4().hex, created_at=self.current_time)
            for _ in range(499)
        ])
        barrier = Barrier(2, timeout=5)

        def upload():
            try:
                barrier.wait()
                with reserve_daily_upload() as created_at:
                    Project.objects.create(**self.fields, file_key=uuid4().hex, created_at=created_at)
                return "saved"
            except DailyUploadLimitReached:
                return "quota"
            finally:
                connections.close_all()

        with patch("modules.projects.quota.timezone.now", return_value=self.current_time):
            with ThreadPoolExecutor(max_workers=2) as executor:
                jobs = [executor.submit(upload) for _ in range(2)]
                outcomes = [job.result(timeout=10) for job in jobs]
        self.assertCountEqual(outcomes, ["saved", "quota"])
        self.assertEqual(Project.objects.count(), 500)
