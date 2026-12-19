"""Демо-организация для видео о настройке стоп-факторов: правила msfs, администратор, модератор
и ~30 завершённых проверок с выдуманными данными КАТМ и МИБ (для вкладки «Проверка на прошлых заявках»).

Только для локальной разработки. Пароли — из DEMO_PASSWORD (.env). Пересоздаёт организацию rules-demo с нуля.
"""
import datetime
import os
import random

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps import engine
from apps.accounts.models import Branch, Role, UserProfile
from apps.checks import pipeline
from apps.checks.models import KatmReport, SourceCall, Verification
from apps.common.choices import Channel, CheckMode
from apps.orgs.models import Organization
from apps.rules import ruleset_templates
from apps.rules.models import RulesetVersion

CODE = "rules-demo"
USERS = [("rules_admin", Role.ADMIN, None), ("rules_operator", Role.MODERATOR, "Головной офис")]


def day(today, days):
    return (today - datetime.timedelta(days=days)).isoformat()


def report(rnd, today, pinfl):
    """Выдуманный отчёт КАТМ: разные платежи, просрочки, число кредитов и скоринг"""
    open_count = rnd.choice([1, 2, 3, 4, 4, 5, 6])
    overdue = rnd.choice([0, 0, 0, 20, 95, 130])
    contracts = []
    for n in range(open_count):
        contracts.append({
            "contract_number": f"O{n}", "creditor": rnd.choice(["DEMO BANK (00001)", "DEMO MFO (06001)"]),
            "contract_type": "БАНК", "status": "Открыт", "credit_type": "Потребительский кредит", "interest_rate": 28,
            "contract_amount": 8_000_000, "total_debt_balance": 2_000_000, "start_date": day(today, 300),
            "overdue_principal_payments": [], "overdue_interest_payments": [],
        })
    start = today - datetime.timedelta(days=400)
    contracts.append({
        "contract_number": "C1", "creditor": "DEMO BANK (00001)", "contract_type": "БАНК", "status": "Закрыт",
        "credit_type": "Потребительский кредит", "interest_rate": 26, "contract_amount": 12_000_000,
        "start_date": day(today, 900), "application_as_of": day(today, 390),
        "overdue_principal_payments": [{"no": 1, "start_date": start.isoformat(), "days": overdue, "amount": 1_000_000,
                                        "updated": (start + datetime.timedelta(days=overdue)).isoformat()}]
        if overdue else [],
        "overdue_interest_payments": [],
    })
    score = rnd.choice([(410, "A2, ОТЛИЧНЫЙ уровень"), (350, "B1, ХОРОШИЙ уровень"), (290, "C1, СРЕДНИЙ уровень"),
                        (240, "C2, СРЕДНИЙ уровень")])
    pay = rnd.choice([600_000, 1_400_000, 2_600_000, 3_200_000, 3_400_000, 4_300_000])
    return {
        "report_metadata": {"report_type_code": 177, "report_date": today.isoformat()},
        "credit_information_subject": {"personal_id_number": int(pinfl)},
        "scoring_ciac": {"credit_score": score[0], "score_rating_class": score[1]},
        "general_overview_open_and_closed": {"total_contracts": len(contracts), "total_applications": 2,
                                             "average_monthly_payment": pay},
        "active_contracts": {"contracts": contracts[:-1], "total": {"monthly_payment": pay}},
        "loan_agreements": {"contracts": contracts},
        "applications_without_contracts": [{"application_date": day(today, 5), "creditor": "DEMO LEASING"}],
        "credit_ban_registry": {"in_registry": "No"},
        "warnings": [],
    }


class Command(BaseCommand):
    help = "Пересоздать демо-организацию rules-demo для видео о стоп-факторах"

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Только при DEBUG=1")
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise CommandError("Задайте DEMO_PASSWORD в .env")
        User = get_user_model()

        old = Organization.objects.filter(code=CODE).first()
        if old:
            Verification.objects.filter(organization=old).delete()
            RulesetVersion.objects.filter(organization=old).delete()
            old.delete()
        User.objects.filter(username__in=[u for u, _, _ in USERS]).delete()

        org = Organization.objects.create(code=CODE, name="Ipak Yo'li Bank (демо)", type=Organization.Type.BANK,
                                          contract_number="IY-2026-15")
        version = ruleset_templates.install(org)
        branch = Branch.objects.create(organization=org, title="Головной офис")
        people = {}
        for username, role, branch_title in USERS:
            user = User.objects.create_user(username=username, password=password)
            UserProfile.objects.create(user=user, role=role, organization=org,
                                       branch=branch if branch_title else None)
            people[username] = user

        rnd = random.Random(7)
        today = timezone.localdate()
        for n in range(30):
            pinfl = f"3150590{n:07d}"
            verification = Verification.objects.create(
                channel=Channel.PORTAL, organization=org, branch=branch, created_by=people["rules_operator"],
                client_type=rnd.choice(["new", "new", "old"]), pinfl=pinfl, check_mode=CheckMode.KATM_UPLOAD,
                ruleset_version=version, status=Verification.Status.EVALUATING, started_at=timezone.now(),
            )
            KatmReport.objects.create(verification=verification, source=KatmReport.Source.UPLOAD,
                                      extracted=report(rnd, today, pinfl), report_date=today, subject_pinfl=pinfl,
                                      purged_at=timezone.now())
            debt = rnd.choice([0, 0, 0, 0, 500_000, 2_000_000])
            for source, response in (
                ("mib_debt", {"has_liability": bool(debt), "total_amount": float(debt)}),
                ("mib_fly_limit", {"has_limit": rnd.random() < 0.08}),
                ("mib_loan_history", {"has_history": False}),
            ):
                SourceCall.objects.create(verification=verification, source=source, status="ok", response=response)
            pipeline.finish(verification, engine.evaluate(verification))
            verification.save()
            Verification.objects.filter(pk=verification.pk).update(
                created_at=timezone.now() - datetime.timedelta(days=rnd.randint(0, 20), hours=rnd.randint(0, 23)))

        verdicts = Verification.objects.filter(organization=org).values_list("verdict_code", flat=True)
        summary = {v: list(verdicts).count(v) for v in set(verdicts)}
        self.stdout.write(self.style.SUCCESS(f"rules-demo: {len(verdicts)} проверок {summary}; вход rules_admin"))
