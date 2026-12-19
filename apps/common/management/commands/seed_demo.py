"""Демо-данные для локальной разработки: две организации с филиалами, пользователи всех ролей.

Пароль пользователей берётся из DEMO_PASSWORD (.env). На проде не запускать.
"""
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Branch, Role, UserProfile
from apps.common.choices import CheckMode
from apps.orgs.models import Organization
from apps.rules import ruleset_templates
from apps.rules.models import Rule
from apps.rules.services import published_version

ORGS = [
    {
        "code": "demo-bank", "name": "Demo Bank", "type": Organization.Type.BANK, "contract_number": "D-001",
        "branches": ["Чиланзар", "Юнусабад"],
        "users": [("demo_admin", Role.ADMIN, None), ("demo_operator", Role.MODERATOR, "Чиланзар"),
                  ("demo_operator2", Role.MODERATOR, "Юнусабад"), ("demo_auditor", Role.AUDITOR, None)],
    },
    {
        "code": "demo-bnpl", "name": "Demo BNPL", "type": Organization.Type.BNPL, "contract_number": "D-002",
        "check_modes": [CheckMode.KATM_UPLOAD, CheckMode.MIB_ONLY],
        "branches": ["Центральный"],
        "users": [("demo_bnpl_admin", Role.ADMIN, None), ("demo_bnpl_operator", Role.MODERATOR, "Центральный")],
    },
]


class Command(BaseCommand):
    help = "Создать демо-организации, филиалы и пользователей для локальной разработки"

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Только при DEBUG=1")
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise CommandError("Задайте DEMO_PASSWORD в .env")
        User = get_user_model()

        def user(username, role, organization=None, branch=None):
            account, created = User.objects.get_or_create(username=username)
            if created:
                account.set_password(password)
            # su — это мы: ему открыта и служебная админка /admin/
            account.is_staff = account.is_superuser = role == Role.SU
            account.save()
            UserProfile.objects.update_or_create(
                user=account, defaults={"role": role, "organization": organization, "branch": branch})

        user("demo_su", Role.SU)
        for spec in ORGS:
            organization, _ = Organization.objects.get_or_create(code=spec["code"], defaults={
                "name": spec["name"], "type": spec["type"], "contract_number": spec["contract_number"],
                **({"check_modes": spec["check_modes"]} if "check_modes" in spec else {}),
            })
            branches = {title: Branch.objects.get_or_create(organization=organization, title=title)[0]
                        for title in spec["branches"]}
            version = published_version(organization)
            if version is None or not Rule.objects.filter(version=version).exists():
                ruleset_templates.install(organization)
            for username, role, branch in spec["users"]:
                user(username, role, organization, branches.get(branch))
        self.stdout.write(self.style.SUCCESS(
            "Готово: demo_su (платформа); Demo Bank — demo_admin, demo_operator, demo_operator2, demo_auditor; "
            "Demo BNPL — demo_bnpl_admin, demo_bnpl_operator"))
