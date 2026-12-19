from django.core.management.base import BaseCommand

from apps.checks import retention


class Command(BaseCommand):
    help = "Удалить PDF КАТМ и персональные данные заявок старше FILE_RETENTION_DAYS"

    def handle(self, *args, **options):
        files, applicants = retention.purge()
        self.stdout.write(f"PDF удалено: {files}, заявок очищено: {applicants}")
