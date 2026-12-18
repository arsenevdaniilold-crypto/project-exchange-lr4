from django.db import connection

from .models import ErrorLog, ScheduledRun


def expire_logs(cutoff):
    with connection.cursor() as cursor:
        cursor.execute("SELECT audit.expire_logs()")
        total = cursor.fetchone()[0]
    total += ErrorLog.objects.filter(created_at__lt=cutoff).delete()[0]
    total += ScheduledRun.objects.filter(finished_at__lt=cutoff).delete()[0]
    return total
