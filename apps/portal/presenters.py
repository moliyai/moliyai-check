"""Подготовка проверки к показу в шаблоне: тексты на нужном языке и классы бейджей."""
from apps.common.choices import FactorResult
from apps.common.i18n import localized

BADGE_CLASSES = {
    "rose": "bg-rose-50 text-rose-700 border-rose-200",
    "amber": "bg-amber-50 text-amber-700 border-amber-200",
    "blue": "bg-blue-50 text-blue-700 border-blue-200",
    "emerald": "bg-emerald-50 text-emerald-700 border-emerald-200",
    "zinc": "bg-zinc-100 text-zinc-700 border-zinc-200",
}

# результат: (иконка, цвет, ключ перевода)
RESULT_STYLE = {
    FactorResult.PASS: ("✅", "emerald", "pass"),
    FactorResult.EXCEPTION: ("✅", "blue", "exception_label"),
    FactorResult.REJECT: ("❌", "rose", "fail"),
    FactorResult.MANUAL: ("⚠️", "amber", "manual_review"),
    FactorResult.SKIPPED: ("➖", "zinc", "skipped"),
    FactorResult.NOT_APPLICABLE: ("➖", "zinc", "not_applicable"),
}

STATUS_STYLE = {
    "queued": "zinc",
    "mib": "blue",
    "katm": "blue",
    "evaluating": "blue",
    "done": "emerald",
    "error": "rose",
}


def factor_view(row, t, lang):
    icon, color, label_key = RESULT_STYLE.get(row.result, ("➖", "zinc", "no_data"))
    value = localized(row.value_display, lang)
    reason = localized(row.reason, lang) if row.reason else ""
    if reason == value:
        reason = ""
    label = t.get(label_key, row.result)
    if row.result == FactorResult.EXCEPTION and row.exception_code:
        label = f"{label} {row.exception_code}"
    return {
        "code": row.rule_code,
        "level": row.level,
        "title": localized(row.title, lang),
        "value": value,
        "threshold": localized(row.threshold_display, lang) if row.threshold_display else "",
        "reason": reason,
        "result": row.result,
        "icon": icon,
        "label": label,
        "classes": BADGE_CLASSES[color],
    }


CALL_COLORS = {"ok": "emerald", "skipped": "zinc", "frozen": "amber"}
MIB_FAILURE_KEYS = {"timeout": "mib_skipped_timeout", "offline": "mib_skipped_offline"}
SOURCE_ORDER = ("katm_loader", "katm_extractor", "mib_debt", "mib_fly_limit", "mib_loan_history")


def money(value):
    try:
        return f"{float(value):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(value)


def call_summary(call, t):
    """Короткое описание полученных данных"""
    data = call.response if isinstance(call.response, dict) else {}
    if call.status != "ok":
        if call.source.startswith("mib_") and call.status in MIB_FAILURE_KEYS:
            return t[MIB_FAILURE_KEYS[call.status]]
        return ""
    if call.source == "mib_debt":
        total = data.get("total_amount") or 0
        return f"{t['debt_total']}: {money(total)} {t['sum']}" if total else t["debt_none"]
    if call.source == "mib_fly_limit":
        return t["rule_mib_fly_has"] if data.get("has_limit") else t["rule_mib_fly_none"]
    if call.source == "mib_loan_history":
        items = data.get("data") if isinstance(data.get("data"), list) else None
        has = bool(items) if items is not None else bool(data.get("has_history"))
        text = t["rule_mib_history_has"] if has else t["rule_mib_history_none"]
        return f"{text} ({len(items)} {t['history_count']})" if items else text
    if call.source == "katm_extractor":
        meta = data.get("report_metadata") or {}
        score = (data.get("scoring_ciac") or {}).get("score_rating_class")
        parts = [f"{t['report_from']} {meta.get('report_date')}"] if meta.get("report_date") else []
        if score:
            parts.append(f"{t['score_label']} {score}")
        return ", ".join(parts)
    return ""


def sources_view(verification, t):
    """Последняя попытка по каждому источнику"""
    latest = {}
    for call in verification.source_calls.all():
        latest[call.source] = call
    rows = []
    for source in sorted(latest, key=lambda s: SOURCE_ORDER.index(s) if s in SOURCE_ORDER else 99):
        call = latest[source]
        rows.append({
            "label": t.get(f"source_{source}", source),
            "status": t.get(f"call_{call.status}", call.status),
            "classes": BADGE_CLASSES[CALL_COLORS.get(call.status, "rose")],
            "summary": call_summary(call, t),
        })
    return rows


def verdict_view(verification, t, lang):
    if not verification.verdict:
        return None
    verdict = verification.verdict
    return {
        "title": localized(verdict.get("title"), lang) or verification.verdict_code,
        "classes": BADGE_CLASSES.get(verdict.get("badge"), BADGE_CLASSES["zinc"]),
        "reasons": ", ".join(verdict.get("reasons") or []),
    }


def verification_view(verification, t, lang, with_sources=False):
    factors = [factor_view(row, t, lang) for row in verification.factors.all()]
    error = verification.error or {}
    return {
        "obj": verification,
        "status_label": t.get(f"status_{verification.status}", verification.status),
        "status_classes": BADGE_CLASSES[STATUS_STYLE.get(verification.status, "zinc")],
        "mode_label": t.get(f"mode_{verification.check_mode}", verification.check_mode),
        "org_name": verification.organization.name,
        "verdict": verdict_view(verification, t, lang),
        "error": localized(error.get("message"), lang),
        "retryable": bool(error.get("retryable")),
        "sources": sources_view(verification, t) if with_sources else [],
        "is_active": verification.is_active,
        "level1": [f for f in factors if f["level"] == 1],
        "level2": [f for f in factors if f["level"] == 2],
        "other": [f for f in factors if f["level"] not in (1, 2)],
        "has_factors": bool(factors),
    }
