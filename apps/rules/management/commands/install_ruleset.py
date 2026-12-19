from django.core.management.base import BaseCommand, CommandError

from apps.orgs.models import Organization
from apps.rules import ruleset_templates


class Command(BaseCommand):
    help = "Создать версию правил организации из шаблона (по умолчанию — правила tuyona-msfs) и опубликовать её"

    def add_arguments(self, parser):
        parser.add_argument("organization", help="Код организации")
        parser.add_argument("--template", default="msfs")
        parser.add_argument("--draft", action="store_true", help="Создать черновик, не публиковать")

    def handle(self, organization, template, draft, **options):
        try:
            target = Organization.objects.get(code=organization)
        except Organization.DoesNotExist:
            raise CommandError(f"Нет организации {organization}")
        version = ruleset_templates.install(target, template, publish=not draft)
        self.stdout.write(self.style.SUCCESS(f"{target.code}: версия {version.number} ({version.get_status_display()})"))
