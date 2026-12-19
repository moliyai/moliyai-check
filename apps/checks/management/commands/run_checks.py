import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.checks import pipeline, retention

PURGE_EVERY = 3600


class Command(BaseCommand):
    help = "Обрабатывает очередь проверок. Запускается отдельным сервисом, можно несколько экземпляров."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Обработать очередь и выйти")

    def handle(self, *args, once=False, **options):
        if once:
            pipeline.run_until_idle(limit=10_000)
            retention.purge()
            return
        last_purge = 0.0
        self.stdout.write(f"run_checks started {timezone.now():%Y-%m-%d %H:%M:%S} ({pipeline.WORKER_ID})")
        while True:
            if time.monotonic() - last_purge > PURGE_EVERY:
                retention.purge()
                last_purge = time.monotonic()
            if not pipeline.process_next():
                time.sleep(1)
