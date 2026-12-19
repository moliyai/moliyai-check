"""Реестр метрик: функции, которые считают значение из данных проверки.

Метрика регистрируется декоратором @metric и попадает в таблицу metric_definitions (каталог для админки).
Функция получает Context и параметры, возвращает значение или бросает Missing, если данных нет.
"""
from dataclasses import dataclass, field


class Missing(Exception):
    """Данных для метрики нет. reason — ключ перевода или текст"""

    def __init__(self, reason="no_data"):
        super().__init__(reason)
        self.reason = reason


@dataclass
class MetricSpec:
    code: str
    fn: object
    source: str  # katm / mib / application / own_history / results
    value_type: str  # number / money / days / bool / string / list
    name: dict
    required_sources: tuple = ()  # katm, mib_debt, mib_fly_limit, mib_loan_history
    params_schema: dict = field(default_factory=dict)
    description: dict = field(default_factory=dict)


REGISTRY: dict[str, MetricSpec] = {}


def metric(code, *, source, value_type, name, requires=(), params=None, description=None):
    def register(fn):
        REGISTRY[code] = MetricSpec(
            code=code, fn=fn, source=source, value_type=value_type, name=name,
            required_sources=tuple(requires), params_schema=params or {}, description=description or {},
        )
        return fn

    return register


def get(code):
    load()
    try:
        return REGISTRY[code]
    except KeyError:
        raise KeyError(f"Unknown metric {code}") from None


def load():
    """Импорт модулей метрик регистрирует их"""
    from . import metrics  # noqa: F401


def sync_definitions():
    """Записать реестр в metric_definitions. Метрики, которых нет в коде, помечаются устаревшими"""
    from apps.rules.models import MetricDefinition

    load()
    for spec in REGISTRY.values():
        MetricDefinition.objects.update_or_create(
            code=spec.code,
            defaults={
                "source": spec.source,
                "required_sources": [s for s in spec.required_sources if s != "katm"],
                "name": spec.name,
                "description": {**spec.description, "requires_katm": "katm" in spec.required_sources},
                "value_type": spec.value_type,
                "params_schema": spec.params_schema,
                "is_deprecated": False,
            },
        )
    MetricDefinition.objects.exclude(code__in=REGISTRY).update(is_deprecated=True)
