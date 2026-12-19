"""Конфигурация версии правил в памяти. Опубликованные версии не меняются, поэтому кэшируются."""
from dataclasses import dataclass, field

from apps.rules.models import (
    Dictionary as DictionaryModel, Parameter, Rule, RuleException, RulesetVersion, SourcePolicy, VerdictPolicy,
)

from .context import Dictionary

_cache = {}


@dataclass
class Config:
    version_id: int | None
    rules: list = field(default_factory=list)
    exceptions: list = field(default_factory=list)
    verdicts: list = field(default_factory=list)
    params: dict = field(default_factory=dict)
    dictionaries: dict = field(default_factory=dict)
    policies: dict = field(default_factory=dict)


def load(version):
    if version.status == RulesetVersion.Status.PUBLISHED and version.pk in _cache:
        return _cache[version.pk]
    config = Config(
        version_id=version.pk,
        rules=list(Rule.objects.filter(version=version, is_enabled=True).select_related("metric").order_by("eval_order", "code")),
        exceptions=list(RuleException.objects.filter(version=version, is_enabled=True).order_by("priority", "code")),
        verdicts=list(VerdictPolicy.objects.filter(version=version, is_enabled=True).order_by("priority")),
        params={p.key: p.value for p in Parameter.objects.filter(version=version)},
        dictionaries={
            d.code: Dictionary(d.match_mode, [(i.value, i.attrs) for i in d.items.all()])
            for d in DictionaryModel.objects.filter(version=version).prefetch_related("items")
        },
        policies={p.source: p for p in SourcePolicy.objects.filter(version=version)},
    )
    if version.status == RulesetVersion.Status.PUBLISHED:
        _cache[version.pk] = config
    return config


def clear_cache():
    _cache.clear()
