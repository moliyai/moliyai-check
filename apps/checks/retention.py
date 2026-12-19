"""Удаление PDF КАТМ и персональных данных заявки через FILE_RETENTION_DAYS (30 дней).

JSON экстрактора, ответы МИБ, метрики и результаты факторов остаются: на них работают история и симулятор.
"""
import datetime
import logging

from django.conf import settings
from django.utils import timezone

from .models import KatmReport, Verification

logger = logging.getLogger(__name__)


def purge(now=None):
    now = now or timezone.now()
    cutoff = now - datetime.timedelta(days=settings.FILE_RETENTION_DAYS)
    files = 0
    for report in KatmReport.objects.filter(created_at__lt=cutoff).exclude(file=""):
        if report.file.storage.exists(report.file.name):
            report.file.delete(save=False)
            files += 1
        report.file = ""
        report.purged_at = report.purged_at or now
        report.save(update_fields=["file", "purged_at"])
    applicants = (
        Verification.objects.filter(created_at__lt=cutoff, applicant__isnull=False)
        .exclude(status__in=Verification.ACTIVE)
        .update(applicant=None, applicant_purged_at=now)
    )
    if files or applicants:
        logger.info("Retention: %s PDF deleted, %s applicants cleared", files, applicants)
    return files, applicants
