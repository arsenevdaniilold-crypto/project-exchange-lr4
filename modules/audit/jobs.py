from django.db import transaction
from django.utils import timezone

from .models import ScheduledRun


@transaction.atomic
def begin_run(job, scheduled_at):
    ScheduledRun.objects.filter(
        job=job, scheduled_at__lt=scheduled_at, outcome=ScheduledRun.Outcome.RUNNING,
    ).update(finished_at=timezone.now(), outcome=ScheduledRun.Outcome.FAILED)
    run, created = ScheduledRun.objects.get_or_create(job=job, scheduled_at=scheduled_at)
    return run.pk if created else None


def finish_run(run_id, *, succeeded):
    ScheduledRun.objects.filter(pk=run_id).update(
        finished_at=timezone.now(),
        outcome=ScheduledRun.Outcome.SUCCEEDED if succeeded else ScheduledRun.Outcome.FAILED,
    )
