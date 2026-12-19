"""Клиент mib-checker: долги, запрет на выезд, исполнительные производства."""
import time

from apps.common.choices import Source

from .http import CallResult, send

PATHS = {
    Source.MIB_DEBT: "check_debt",
    Source.MIB_FLY_LIMIT: "check_fly_limit",
    Source.MIB_LOAN_HISTORY: "check_loan_history",
}
# Повторяем только то, что может пройти со второй попытки
RETRYABLE = {"timeout", "offline"}
RETRYABLE_HTTP = {429, 502, 503, 504}
RETRY_PAUSE_S = 1


def valid(source, data):
    """Ответ можно использовать в правилах (проверки из tuyona-msfs)"""
    if not isinstance(data, dict):
        return False
    if source == Source.MIB_DEBT:
        return bool(data.get("amounts_by_category")) or data.get("total_amount") is not None
    if source == Source.MIB_FLY_LIMIT:
        return isinstance(data.get("has_limit"), bool)
    if source == Source.MIB_LOAN_HISTORY:
        return isinstance(data.get("data"), list) or isinstance(data.get("has_history"), bool)
    return False


def fetch_once(source, pinfl, target, timeout_ms):
    if target is None:
        return CallResult("skipped", error="mib_not_configured")
    response, result = send("MIB", "GET", f"{target.url}/{PATHS[source]}/{pinfl}", timeout_ms or target.timeout_ms)
    if response is None or not result.ok:
        if response is not None:
            result.error = f"HTTP {response.status_code}"
        return result
    try:
        result.data = response.json()
    except ValueError:
        result.status, result.error = "invalid", "not JSON"
        return result
    if not valid(source, result.data):
        result.status, result.error = "invalid", "unexpected answer"
    return result


def fetch(source, pinfl, target, timeout_ms=None, retries=0):
    """Вызвать один запрос МИБ с повторами. Возвращает список CallResult, по одному на попытку.

    target — http.endpoint("mib"), его получают заранее: fetch идёт в потоках, без доступа к БД.
    """
    attempts = []
    for attempt in range(retries + 1):
        result = fetch_once(source, pinfl, target, timeout_ms)
        attempts.append(result)
        transient = result.status in RETRYABLE or (result.status == "http_error" and result.http_status in RETRYABLE_HTTP)
        if result.ok or not transient or attempt == retries:
            break
        time.sleep(RETRY_PAUSE_S)
    return attempts
