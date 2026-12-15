import os
from time import sleep

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from scheduler.registry import JOBS
from scheduler.runner import tick


class Command(BaseCommand):
    help = "Запустить отдельный процесс планировщика ЛР4."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Проверить текущий интервал и завершиться.")

    def handle(self, *args, **options):
        if os.environ.get("LR4_SCHEDULER_ENABLED") != "1":
            raise CommandError("Задайте LR4_SCHEDULER_ENABLED=1 для процесса планировщика.")
        if options["once"]:
            self.stdout.write(f"Запущено задач: {tick(JOBS)}.")
            return
        try:
            while True:
                close_old_connections()
                tick(JOBS)
                sleep(5)
        except KeyboardInterrupt:
            return
