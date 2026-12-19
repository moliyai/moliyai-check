"""Шаблоны наборов правил и их установка в организацию."""
from django.db import transaction
from django.utils import timezone

from ..models import (
    Dictionary, DictionaryItem, MetricDefinition, Parameter, Rule, RuleException, RulesetVersion, SourcePolicy,
    VerdictPolicy,
)
from ..services import DEFAULT_SOURCES
from apps.common.ui import tr

TEMPLATES = {}


def get(code):
    if not TEMPLATES:
        from .msfs import TEMPLATE as msfs

        TEMPLATES[msfs["code"]] = msfs
    return TEMPLATES[code]


@transaction.atomic
def install(organization, template_code="msfs", user=None, publish=True, comment=""):
    """Новая версия организации из шаблона. При публикации прежняя опубликованная версия уходит в архив"""
    from apps.engine.registry import sync_definitions

    sync_definitions()
    template = get(template_code)
    number = (RulesetVersion.objects.filter(organization=organization).order_by("-number").values_list("number", flat=True)
              .first() or 0) + 1
    if publish:
        RulesetVersion.objects.filter(organization=organization, status=RulesetVersion.Status.PUBLISHED).update(
            status=RulesetVersion.Status.ARCHIVED)
    now = timezone.now()
    version = RulesetVersion.objects.create(
        organization=organization, number=number,
        status=RulesetVersion.Status.PUBLISHED if publish else RulesetVersion.Status.DRAFT,
        comment=comment or tr("Из шаблона «{name}»", name=template["name"]),
        created_by=user, published_by=user if publish else None, published_at=now if publish else None,
    )
    for key, value, value_type, description in template["parameters"]:
        Parameter.objects.create(version=version, key=key, value=value, value_type=value_type, description=description)
    for order, (source, settings, timeout) in enumerate(DEFAULT_SOURCES):
        SourcePolicy.objects.create(version=version, source=source, settings=settings, timeout_ms=timeout, order_no=order)
    for spec in template["dictionaries"]:
        dictionary = Dictionary.objects.create(version=version, code=spec["code"], name=spec["name"],
                                               match_mode=spec["match_mode"])
        DictionaryItem.objects.bulk_create(
            DictionaryItem(dictionary=dictionary, value=i["value"], attrs=i.get("attrs", {})) for i in spec["items"]
        )
    for spec in template["rules"]:
        Rule.objects.create(
            version=version, code=spec["code"], title=spec["title"], level=spec.get("level"),
            tags=spec.get("tags", []), eval_order=spec["eval_order"], applies_to=spec.get("applies_to", {}),
            metric=MetricDefinition.objects.get(pk=spec["metric"]) if spec.get("metric") else None,
            metric_params=spec.get("params", {}), threshold_cases=spec.get("threshold_cases", []),
            threshold_default=spec.get("threshold_default"), outcomes=spec.get("outcomes", []),
            guards=spec.get("guards", []), default_result=spec.get("default_result", "pass"),
            on_missing=spec.get("on_missing", "manual"), short_circuit=spec.get("short_circuit", False),
            display=spec.get("display", {}), updated_by=user,
        )
    for spec in template["exceptions"]:
        RuleException.objects.create(
            version=version, code=spec["code"], title=spec["title"], phase=spec["phase"], priority=spec["priority"],
            target=spec["target"], from_results=spec.get("from_results", ["reject"]), condition=spec["condition"],
            to_result=spec.get("to_result", "exception"), annotation=spec.get("annotation", {}), updated_by=user,
        )
    for spec in template["verdicts"]:
        VerdictPolicy.objects.create(
            version=version, priority=spec["priority"], code=spec["code"], api_code=spec.get("api_code", spec["code"]),
            title=spec["title"], condition=spec["condition"], badge=spec["badge"],
        )
    return version
