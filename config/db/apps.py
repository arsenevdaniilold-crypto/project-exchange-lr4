from django.apps import AppConfig


class DatabaseConfig(AppConfig):
    name = "config.db"

    def ready(self):
        from . import checks  # noqa: F401
