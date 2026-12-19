"""Вычисление правил, исключений, проверок данных и вердикта.

Порядок (docs/ARCHITECTURE.md, §4):
1. Правила по eval_order. Сразу после правила — его исключения этапа «rule» (первое подходящее).
2. Исключения этапа «post» по приоритету: видят результаты всех правил (C-1).
3. Проверки данных (guards) правил: неполные данные → ручная проверка.
4. Исключения этапа «final» по приоритету (возврат I-8b при любом отказе).
5. Вердикт: первая подходящая политика по приоритету.
"""
from dataclasses import dataclass, field

from apps.common.choices import FactorResult
from apps.common.i18n import LANGS

from . import formatting
from .conditions import NO_VALUE, Scope, check, check_or_false, metrics_in
from .registry import Missing, get

ON_MISSING = {"pass": "pass", "reject": "reject", "manual": "manual", "skip": "skipped"}
ON_FAILURE = {"manual": "manual", "skip": "skipped", "reject": "reject", "error": "manual"}


@dataclass
class FactorState:
    rule: object
    code: str
    level: int | None
    tags: list
    eval_order: int
    display: dict
    value: object = NO_VALUE
    threshold: object = None
    original_result: str = "pass"
    result: str = "pass"
    exception_code: str = ""
    matched_outcome: int | None = None
    note: object = None
    reason: object = None
    source_failed: bool = False
    extras: list = field(default_factory=list)


@dataclass
class Evaluation:
    factors: list = field(default_factory=list)  # словари полей FactorResultRow
    verdict: dict | None = None
    metrics: list = field(default_factory=list)  # для check_metrics


def rule_metrics(rule):
    codes = set()
    if rule.metric_id:
        codes.add(rule.metric_id)
    for outcome in rule.outcomes or []:
        codes |= metrics_in(outcome.get("when"))
    for case in rule.threshold_cases or []:
        codes |= metrics_in(case.get("when"))
    return codes


def rule_sources(rule):
    sources = set()
    for code in rule_metrics(rule):
        sources |= set(get(code).required_sources)
    return sources


def applies(rule, ctx):
    scope = rule.applies_to or {}
    app = ctx.application
    for key, field_name in (("client_types", "client_type"), ("check_modes", "check_mode"), ("channels", "channel")):
        if scope.get(key) and app.get(field_name) not in scope[key]:
            return False
    # Источник не входит в проверку (МИБ выключен, режим «Только МИБ» без КАТМ) — правило не показывается
    return rule_sources(rule) <= ctx.sources


def source_failure(rule, ctx, config):
    """Причина, если запрос МИБ, нужный правилу, не дал данных"""
    for source in sorted(rule_sources(rule)):
        if source.startswith("mib_") and source not in ctx.mib:
            policy = config.policies.get(source)
            return ON_FAILURE[policy.on_failure if policy else "manual"], ctx.mib_reason.get(source, "mib_skipped_failed")
    return None


def evaluate_rule(rule, ctx, config):
    state = FactorState(rule=rule, code=rule.code, level=rule.level, tags=list(rule.tags or []),
                        eval_order=rule.eval_order, display=rule.display or {})
    failure = source_failure(rule, ctx, config)
    if failure:
        state.result, state.reason = failure
        state.original_result, state.source_failed = state.result, True
        return state
    try:
        if rule.metric_id:
            state.value = ctx.metric(rule.metric_id, **(rule.metric_params or {}))
        scope = Scope(ctx, value=state.value, rule_code=rule.code)
        state.threshold = rule.threshold_default
        for case in rule.threshold_cases or []:
            if check(case.get("when"), scope):
                state.threshold = case.get("value")
                break
        state.threshold = scope.resolve(state.threshold)
        scope.threshold = state.threshold
        state.result = rule.default_result
        for index, outcome in enumerate(rule.outcomes or []):
            if check(outcome.get("when"), scope):
                state.result, state.matched_outcome, state.note = outcome["result"], index, outcome.get("note")
                break
    except Missing as e:
        state.result = ON_MISSING[rule.on_missing]
        state.reason = e.reason
    state.original_result = state.result
    for extra in state.display.get("extra", []):
        try:
            value = ctx.metric(extra["metric"], **extra.get("params", {}))
        except Missing:
            value = None
        state.extras.append((extra.get("label", ""), value, extra.get("format") or get(extra["metric"]).value_type))
    return state


def targets(exception, state):
    target = exception.target or {}
    if target.get("rule_codes") and state.code not in target["rule_codes"]:
        return False
    if target.get("levels") and state.level not in target["levels"]:
        return False
    if target.get("exception_codes") and state.exception_code not in target["exception_codes"]:
        return False
    return not state.source_failed and state.result in (exception.from_results or [FactorResult.REJECT])


def scope_for(ctx, state):
    return Scope(ctx, value=state.value, threshold=state.threshold, rule_code=state.code)


def apply_exception(exception, state):
    state.result = exception.to_result
    if exception.to_result == FactorResult.EXCEPTION:
        state.exception_code = exception.code
        state.reason = exception.annotation or None
    else:
        state.exception_code = ""


def run_phase(phase, ctx, config, states):
    """Исключения этапа: условие проверяется сразу для всех целей, потом применяется"""
    for exception in config.exceptions:
        if exception.phase != phase:
            continue
        chosen = [s for s in states.values() if targets(exception, s) and check_or_false(exception.condition, scope_for(ctx, s))]
        for state in chosen:
            apply_exception(exception, state)


def apply_guards(ctx, state):
    if state.source_failed:
        return
    for guard in state.rule.guards or []:
        if not check_or_false(guard.get("when"), scope_for(ctx, state)):
            continue
        if guard.get("keep_reject", True) and state.result == FactorResult.REJECT:
            return
        state.result = guard.get("result", FactorResult.MANUAL)
        state.exception_code = ""
        state.reason = guard.get("reason") or "manual_review"
        return


def choose_verdict(ctx, config, states):
    scope = Scope(ctx)
    for policy in config.verdicts:
        if check_or_false(policy.condition, scope):
            rejected = [s.code for s in states.values() if s.result == "reject"]
            manual = [s.code for s in states.values() if s.result in ("manual", "skipped")]
            exceptions = sorted({s.exception_code for s in states.values() if s.result == "exception"})
            return {
                "code": policy.api_code,
                "title": policy.title,
                "badge": policy.badge,
                "reasons": rejected or manual or exceptions,
            }
    return None


def own_history(ctx):
    """Сводка по своим договорам (как own_history в API msfs), если договоры распознаны полностью"""
    if ctx.katm is None or not ctx.dictionary("own_creditors").items:
        return None
    try:
        if not ctx.metric("katm.contracts_complete"):
            return None
        return {
            "closed_clean": ctx.metric("own.closed_clean_count"),
            "open_debt": ctx.metric("own.open_debt"),
            "overdue_30d_12m": ctx.metric("own.had_overdue", days=30, period_days=365),
        }
    except Missing:
        return None


def to_row(state):
    kind = get(state.rule.metric_id).value_type if state.rule.metric_id else "string"
    reason = {lang: formatting.text(state.reason, lang) for lang in LANGS} if state.reason else None
    return {
        "rule": state.rule if state.rule.pk else None,
        "rule_code": state.code,
        "level": state.level,
        "eval_order": state.eval_order,
        "original_result": state.original_result,
        "result": state.result,
        "exception_code": state.exception_code,
        "value": None if state.value is NO_VALUE else state.value,
        "threshold": state.threshold,
        "title": state.rule.title,
        "value_display": formatting.value_display(state, kind, state.extras),
        "threshold_display": formatting.threshold_display(state, kind),
        "matched_outcome": state.matched_outcome,
        "reason": reason,
    }


def evaluate(ctx, config):
    states = {}
    ctx.results = states
    for rule in config.rules:
        if not applies(rule, ctx):
            continue
        state = evaluate_rule(rule, ctx, config)
        if not state.source_failed:
            for exception in config.exceptions:
                if exception.phase == "rule" and targets(exception, state) and check_or_false(
                        exception.condition, scope_for(ctx, state)):
                    apply_exception(exception, state)
                    break
        states[rule.code] = state
    run_phase("post", ctx, config, states)
    for state in states.values():
        apply_guards(ctx, state)
    run_phase("final", ctx, config, states)

    verdict = choose_verdict(ctx, config, states) if states else None
    if verdict is not None and (history := own_history(ctx)) is not None:
        verdict["own_history"] = history
    return Evaluation(
        factors=[to_row(s) for s in states.values()],
        verdict=verdict,
        metrics=ctx.computed_metrics(),
    )


def has_short_circuit_reject(ctx, config):
    """Есть отказ правила с досрочным завершением (на данных, которые уже есть)"""
    ctx.results = {}
    for rule in config.rules:
        if rule.short_circuit and applies(rule, ctx):
            state = evaluate_rule(rule, ctx, config)
            if state.result == FactorResult.REJECT:
                return True
    return False
