from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

from modules.accounts.models import UserAccount

from .models import GradeKind
from .rating import recalculate_rating
from .repository import create_grade
from .test_storage import create_grade_fixture


class ProjectRatingTest(TestCase):
    def add_grades(self, project_id, *values, kind=GradeKind.TEACHER):
        for value in values:
            grader = UserAccount.objects.create(pd_consent_at=timezone.now(), status="active")
            create_grade(project_id=project_id, author_id=grader.pk, value=value, kind=kind)

    def test_rounding_and_empty_project(self):
        _, _, first = create_grade_fixture()
        _, _, second = create_grade_fixture()
        self.assertIsNone(recalculate_rating(first.pk))
        first.refresh_from_db()
        self.assertIsNone(first.rating)
        self.add_grades(first.pk, 4)
        self.add_grades(first.pk, 5, kind=GradeKind.REVIEW)
        self.add_grades(second.pk, 3, 4, 4)
        recalculate_rating(first.pk)
        recalculate_rating(second.pk)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.rating, second.rating), (Decimal("4.50"), Decimal("3.67")))

    def test_rating_rolls_back_with_grade(self):
        _, _, project = create_grade_fixture()
        self.add_grades(project.pk, 4)
        recalculate_rating(project.pk)
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.add_grades(project.pk, 5)
            self.assertEqual(recalculate_rating(project.pk), Decimal("4.50"))
            raise RuntimeError("Искусственный откат.")
        project.refresh_from_db()
        self.assertEqual(project.rating, Decimal("4.00"))
        self.assertEqual(recalculate_rating(project.pk), Decimal("4.00"))
