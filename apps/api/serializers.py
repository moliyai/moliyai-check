"""Ответы API v1."""
from apps.common.choices import MIB_SOURCES

LANGS = ("ru", "uz_lat", "uz_cyr")


def iso(value):
    return value.isoformat() if value else None


def texts(value):
    if not value:
        return None
    if isinstance(value, dict):
        return {lang: value.get(lang) or value.get("ru") or "" for lang in LANGS}
    return {lang: str(value) for lang in LANGS}


def factor(row):
    return {
        "code": row.rule_code,
        "level": row.level,
        "result": row.result,
        "original_result": row.original_result,
        "exception": row.exception_code or None,
        "title": texts(row.title),
        "value": texts(row.value_display),
        "threshold": texts(row.threshold_display),
        "reason": texts(row.reason),
    }


def katm(verification):
    report = verification.katm_reports.first()
    if report is None:
        return None
    return {
        "source": report.source,
        "report_date": iso(report.report_date),
        "report_type": report.report_type_code,
        "uploaded_at": iso(report.created_at),
        "has_pdf": bool(report.file) and report.purged_at is None,
    }


def check(verification):
    verdict = verification.verdict or None
    return {
        "request_id": verification.request_id,
        "id": str(verification.pk),
        "application_id": verification.application_id,
        "organization": verification.organization.code,
        "check_mode": verification.check_mode,
        "client_type": verification.client_type,
        "status": verification.status,
        "created_at": iso(verification.created_at),
        "finished_at": iso(verification.finished_at),
        "ruleset_version": verification.ruleset_version.number if verification.ruleset_version_id else None,
        "verdict": {"code": verdict.get("code"), "title": texts(verdict.get("title")), "reasons": verdict.get("reasons", [])}
        if verdict else None,
        "factors": [factor(row) for row in verification.factors.all()],
        "own_history": verdict.get("own_history") if verdict else None,
        "katm": katm(verification),
        "error": {
            "code": verification.error.get("code"),
            "message": texts(verification.error.get("message")),
            "retryable": bool(verification.error.get("retryable")),
        } if verification.error else None,
    }


def raw(verification):
    latest = {}
    for call in verification.source_calls.filter(source__in=MIB_SOURCES):
        latest[call.source] = call
    report = verification.katm_reports.exclude(extracted__isnull=True).first()
    return {
        "mib": {
            source: {"status": call.status, "response": call.response} for source, call in latest.items()
        },
        "katm": report.extracted if report else None,
    }
