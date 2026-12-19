"""Чтение конфигурации версии и создание версии по умолчанию."""
from django.db import transaction
from django.utils import timezone

from apps.common.choices import MIB_SOURCES, Source

from .models import Parameter, RulesetVersion, SourcePolicy

DEFAULT_PARAMETERS = (
    ("KATM_REPORT_VALID_DAYS", 30, Parameter.ValueType.DAYS, "Срок годности отчёта КАТМ"),
    ("BRV_AMOUNT", 440_000, Parameter.ValueType.MONEY, "Базовая расчётная величина"),
)

# (источник, настройки, таймаут мс)
DEFAULT_SOURCES = (
    (Source.MIB_DEBT, {}, 10_000),
    (Source.MIB_FLY_LIMIT, {}, 10_000),
    # Как в msfs: если долг не получен, историю не запрашиваем
    (Source.MIB_LOAN_HISTORY, {"depends_on": Source.MIB_DEBT}, 10_000),
    (Source.KATM_LOADER, {"report_id": 177}, 60_000),
    (Source.KATM_UPLOAD, {}, 30_000),
)


def published_version(organization):
    return RulesetVersion.objects.filter(organization=organization, status=RulesetVersion.Status.PUBLISHED).first()


def parameter(version, key, default=None):
    row = Parameter.objects.filter(version=version, key=key).first()
    return row.value if row else default


def source_policies(version):
    """{источник: SourcePolicy} версии"""
    return {p.source: p for p in SourcePolicy.objects.filter(version=version)}


def enabled_mib_policies(version):
    return [p for p in SourcePolicy.objects.filter(version=version, source__in=MIB_SOURCES, is_enabled=True)]


@transaction.atomic
def create_default_version(organization, user=None, publish=True):
    """Первая версия организации: параметры и источники по умолчанию, без правил"""
    number = (RulesetVersion.objects.filter(organization=organization).order_by("-number").values_list("number", flat=True)
              .first() or 0) + 1
    now = timezone.now()
    version = RulesetVersion.objects.create(
        organization=organization,
        number=number,
        status=RulesetVersion.Status.PUBLISHED if publish else RulesetVersion.Status.DRAFT,
        comment="Версия по умолчанию: источники и параметры, без правил",
        created_by=user,
        published_by=user if publish else None,
        published_at=now if publish else None,
    )
    for key, value, value_type, description in DEFAULT_PARAMETERS:
        Parameter.objects.create(version=version, key=key, value=value, value_type=value_type, description=description)
    for order, (source, settings, timeout) in enumerate(DEFAULT_SOURCES):
        SourcePolicy.objects.create(version=version, source=source, settings=settings, timeout_ms=timeout, order_no=order)
    return version
