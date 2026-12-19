"""Клиенты КАТМ: загрузчик отчёта по реквизитам и KATM-Extractor-X."""
import logging
import re
from decimal import Decimal

from django.conf import settings

from .http import CallResult, detail_for_log, detail_of, endpoint, send

logger = logging.getLogger("apps.integrations")

# Загрузчик отвечает 400 «...подключена услуга Freeze... (05555)», отдельного кода нет. Остальные слова — на случай другого языка
FREEZE_WORDS = re.compile("freeze|frozen|muzlat|музлат|заморо", re.IGNORECASE)
DEFAULT_REPORT_ID = 177  # InfoScore: в Universal (188) нет реестра запрета


def is_frozen(detail):
    if isinstance(detail, dict):
        # Только поля с текстом ошибки: в input бывают данные клиента, слово может быть в адресе
        keys = ("code", "type", "msg", "message", "error", "detail", "reason")
        return any(is_frozen(detail.get(k)) for k in keys)
    if isinstance(detail, list):
        return any(is_frozen(item) for item in detail)
    return isinstance(detail, str) and bool(FREEZE_WORDS.search(detail))


def load_report(pinfl, applicant, report_id=None, timeout_ms=None):
    """Запросить PDF отчёта. result.content — PDF при status ok"""
    target = endpoint("katm_loader")
    if target is None:
        return CallResult("skipped", error="katm_loader_not_configured")
    response, result = send(
        "KATM loader", "POST", target.url, timeout_ms or target.timeout_ms,
        headers={"x-api-key": settings.KATM_LOADER_API_KEY},
        json={
            "pinfl": pinfl,
            "doc_series": applicant["doc_series"],
            "doc_number": applicant["doc_number"],
            # Поле загрузчика до 90 символов: ID-карта с переносами (92) получает 422
            "mrz": applicant["mrz"].replace("\n", ""),
            "phone": applicant["phone"],
            "address": applicant["address"],
            "credit_amount_tiyins": int(Decimal(applicant["amount"]) * 100),
            "credit_end_date_iso": applicant["credit_end_date"],
            "report_id": report_id or DEFAULT_REPORT_ID,
        },
    )
    if response is None:
        return result
    if not result.ok:
        detail = detail_of(response)
        logger.error("KATM loader answered %s %s", response.status_code, detail_for_log(detail))
        result.error = f"HTTP {response.status_code} {detail_for_log(detail)}"[:500]
        if is_frozen(detail):
            result.status = "frozen"
        return result
    # Не PDF сохранять нельзя: повтор разбирал бы тот же файл
    if not response.content.startswith(b"%PDF-"):
        result.status, result.error = "invalid", "not a PDF"
        return result
    result.content = response.content
    return result


def extract(content, timeout_ms=None):
    """Разобрать PDF через /extract-universal. result.data — JSON отчёта"""
    target = endpoint("katm_extractor")
    if target is None:
        return CallResult("skipped", error="katm_extractor_not_configured")
    response, result = send(
        "KATM extractor", "POST", f"{target.url}/extract-universal", timeout_ms or target.timeout_ms,
        files={"file": ("katm.pdf", content, "application/pdf")},
    )
    if response is None:
        return result
    if not result.ok:
        result.error = f"HTTP {response.status_code} {detail_for_log(detail_of(response))}"[:500]
        return result
    try:
        result.data = response.json()
    except ValueError:
        result.status, result.error = "invalid", "not JSON"
        return result
    if not isinstance(result.data, dict):
        result.status, result.error = "invalid", "unexpected answer"
    return result
