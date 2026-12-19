"""Данные одной проверки для движка: отчёт КАТМ, ответы МИБ, заявка, параметры и справочники версии."""
import hashlib
import json
import re

from django.utils import timezone

from apps.common.choices import MIB_SOURCES, CheckMode

from . import katm_data
from .registry import Missing, get

MIB_REASONS = {"timeout": "mib_skipped_timeout", "offline": "mib_skipped_offline"}


class Dictionary:
    def __init__(self, match_mode="exact", items=()):
        self.match_mode = match_mode
        self.items = list(items)  # [(value, attrs)]

    @property
    def values(self):
        return [value for value, _ in self.items]

    def matches(self, text):
        text = str(text or "")
        for value, _ in self.items:
            if self.match_mode == "exact" and text == value:
                return True
            if self.match_mode == "contains" and value in text:
                return True
            if self.match_mode == "icontains" and value.lower() in text.lower():
                return True
            if self.match_mode == "regex" and re.search(value, text):
                return True
        return False

    def attr(self, text, name, default=None):
        for value, attrs in self.items:
            if value == text:
                return attrs.get(name, default)
        return default


def params_hash(params):
    return hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


class Context:
    def __init__(self, *, katm=None, mib=None, mib_status=None, mib_reason=None, application=None, params=None,
                 dictionaries=None, sources=None, today=None):
        self.katm = katm
        self.mib = mib or {}  # {источник: ответ} — только успешные
        self.mib_status = mib_status or {}  # {источник: ok / timeout / ...} — все, что вызывались
        self.mib_reason = mib_reason or {}  # {источник: ключ перевода причины сбоя}
        self.application = application or {}
        self.params = params or {}
        self.dictionaries = dictionaries or {}
        # Источники, которые входят в проверку: katm и включённые запросы МИБ
        self.sources = set(sources if sources is not None else ({"katm"} if katm is not None else set()) | set(self.mib_status))
        self.today = today or timezone.localdate()
        report_date = katm_data.parse_date(((katm or {}).get("report_metadata") or {}).get("report_date"))
        self.ref_date = report_date or self.today
        self.results = {}  # {код правила: FactorState} — для метрик results.*
        self.memo = {}
        self._derived = {}

    # --- Доступ ---

    def param(self, key, default=None):
        return self.params.get(key, default)

    def dictionary(self, code):
        return self.dictionaries.get(code) or Dictionary()

    def metric(self, code, **params):
        spec = get(code)
        key = (code, params_hash(params))
        # Метрики results.* зависят от уже посчитанных правил, их не запоминаем
        if spec.source != "results" and key in self.memo:
            value, status = self.memo[key][1:]
            if status == "missing":
                raise Missing(value)
            return value
        try:
            value = spec.fn(self, **params)
        except Missing as e:
            if spec.source != "results":
                self.memo[key] = (params, e.reason, "missing")
            raise
        if spec.source != "results":
            self.memo[key] = (params, value, "ok")
        return value

    def computed_metrics(self):
        """Для таблицы check_metrics"""
        return [
            {"metric_id": code, "params_hash": h, "params": params, "value": value if status == "ok" else None,
             "status": status}
            for (code, h), (params, value, status) in self.memo.items()
        ]

    # --- Отчёт КАТМ ---

    def require_katm(self):
        if self.katm is None:
            raise Missing("no_data")
        return self.katm

    def derived(self, name, build):
        if name not in self._derived:
            self._derived[name] = build()
        return self._derived[name]

    def retail_rule(self):
        return self.derived("retail_rule", lambda: katm_data.RetailRule(
            retailers=self.dictionary("retailers").values,
            contract_types=self.dictionary("retail_contract_types").values or ["ретейлер"],
            max_amount=self.param("RETAIL_MAX_AMOUNT", 1_000_000),
            zero_rate=self.param("RETAIL_ZERO_RATE_IS_RETAIL", True),
        ))

    def contracts(self, contract_filter="all", period_days=None):
        katm = self.require_katm()
        all_contracts = self.derived("contracts", lambda: katm_data.unified_contracts(katm))
        is_retail = self.retail_rule()
        filters = {
            "all": lambda c: True,
            "open": katm_data.is_open,
            "retail": is_retail,
            "non_retail": lambda c: not is_retail(c),
            "open_non_retail": lambda c: not is_retail(c) and katm_data.is_open(c),
            "own": lambda c: self.dictionary("own_creditors").matches(c.get("creditor", "")),
        }
        found = [c for c in all_contracts if filters[contract_filter](c)]
        if period_days:
            found = katm_data.filter_by_days(found, period_days, self.ref_date)
        return found

    def completeness(self):
        return self.derived("completeness", lambda: katm_data.completeness(self.require_katm()))

    # --- МИБ ---

    def mib_data(self, source):
        if source not in self.mib:
            raise Missing(self.mib_reason.get(source, "mib_skipped_failed"))
        return self.mib[source]


def build(verification, config):
    """Context из проверки и загруженной конфигурации версии"""
    from apps.checks.models import SourceCall

    report = verification.katm_reports.exclude(extracted__isnull=True).first()
    katm = report.extracted if report and verification.check_mode != CheckMode.MIB_ONLY else None

    latest = {}
    for call in SourceCall.objects.filter(verification=verification, source__in=MIB_SOURCES).order_by("requested_at", "id"):
        latest[call.source] = call
    mib, status, reason = {}, {}, {}
    for source, call in latest.items():
        status[source] = call.status
        if call.status == "ok":
            mib[source] = call.response
        elif call.error == "mib_not_configured":
            reason[source] = "mib_not_configured"
        else:
            reason[source] = MIB_REASONS.get(call.status, "mib_skipped_failed")
    # Зависимый запрос не делался из-за сбоя родителя: причина та же
    for source, policy in config.policies.items():
        parent = policy.settings.get("depends_on")
        if status.get(source) == "skipped" and parent in reason:
            reason[source] = reason[parent]

    sources = {s for s in MIB_SOURCES if s in config.policies and config.policies[s].is_enabled}
    if verification.check_mode != CheckMode.MIB_ONLY:
        sources.add("katm")
    return Context(
        katm=katm,
        mib=mib,
        mib_status=status,
        mib_reason=reason,
        application={
            "client_type": verification.client_type,
            "check_mode": verification.check_mode,
            "channel": verification.channel,
        },
        params=config.params,
        dictionaries=config.dictionaries,
        sources=sources,
    )
