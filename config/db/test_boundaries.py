from django.test import SimpleTestCase

from .checks import violations


class BoundaryTests(SimpleTestCase):
    def test_imports_and_sql(self):
        cases = [
            ("modules.notifications", "from modules.projects import moderation_api", "П-02"),
            ("modules.moderation", "from ..projects import repository", "П-01"),
            ("modules.projects", "cursor.execute('SELECT * FROM accounts.user_account')", "П-01"),
            ("modules.reports", "cursor.execute('SELECT * FROM accounts.user_account')", None),
            ("modules.reports", "cursor.execute('DELETE FROM projects.project')", "П-01"),
            ("modules.reports", "from modules.projects.models import Project\nProject.objects.all().delete()", "П-01"),
        ]
        for package, source, expected in cases:
            with self.subTest(source=source):
                errors = list(violations(source, package))
                self.assertEqual(errors[0][1] if errors else None, expected)
