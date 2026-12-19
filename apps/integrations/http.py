"""Общий HTTP-слой интеграций: адреса, таймауты, результат вызова и маскирование."""
import json
import logging
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

import httpx
from django.conf import settings

from apps.common.log import PERSONAL_DATA

logger = logging.getLogger("apps.integrations")

LOG_LIMIT = 2000
AMOUNT_KEYS = re.compile("amount|sum|debt|balance|total", re.IGNORECASE)

# Подменяется в тестах (use_transport), в работе None — настоящая сеть
_transport = None


@contextmanager
def use_transport(transport):
    global _transport
    previous, _transport = _transport, transport
    try:
        yield
    finally:
        _transport = previous


def client(timeout_s):
    return httpx.Client(timeout=timeout_s, transport=_transport)


ENV_URLS = {
    "mib": "MIB_URL",
    "katm_extractor": "KATM_EXTRACTOR_URL",
    "katm_loader": "KATM_LOADER_URL",
}
DEFAULT_TIMEOUTS_MS = {"mib": 10_000, "katm_extractor": 30_000, "katm_loader": 60_000}


@dataclass
class Endpoint:
    url: str
    timeout_ms: int


def endpoint(code):
    """Адрес сервиса: строка в integrations, иначе переменная окружения. None — не настроен или выключен"""
    from apps.orgs.models import Integration

    row = Integration.objects.filter(code=code).first()
    if row:
        return Endpoint(row.base_url.rstrip("/"), row.timeout_ms) if row.is_enabled else None
    url = getattr(settings, ENV_URLS[code], "")
    return Endpoint(url.rstrip("/"), DEFAULT_TIMEOUTS_MS[code]) if url else None


@dataclass
class CallResult:
    """Итог одного обращения к внешнему сервису, как он пишется в check_source_calls"""

    status: str  # ok / timeout / offline / http_error / invalid / frozen / skipped
    http_status: int | None = None
    duration_ms: int | None = None
    data: object = None  # разобранный JSON
    content: bytes | None = field(default=None, repr=False)  # PDF загрузчика
    error: str = ""

    @property
    def ok(self):
        return self.status == "ok"


def mask(text):
    return PERSONAL_DATA.sub("***", str(text))


def readable_amounts(data, key=""):
    """Суммы как 2_400_000: маска логов скрывает любые 7 цифр подряд, суммы тоже"""
    if isinstance(data, dict):
        return {k: readable_amounts(v, str(k)) for k, v in data.items()}
    if isinstance(data, list):
        return [readable_amounts(v, key) for v in data]
    if isinstance(data, (int, float)) and not isinstance(data, bool) and AMOUNT_KEYS.search(key):
        return f"{data:_}"
    return data


def body_for_log(response):
    try:
        text = json.dumps(readable_amounts(response.json()), ensure_ascii=False)
    except ValueError:
        text = response.text
    return text[:LOG_LIMIT] + ("…" if len(text) > LOG_LIMIT else "")


def send(name, method, url, timeout_ms, **kwargs):
    """Выполнить запрос. Возвращает (response или None, CallResult без data)"""
    # ПИНФЛ в URL и ответе скрывает маска логов
    logger.info("%s request: %s %s timeout=%ss", name, method, url, timeout_ms / 1000)
    started = time.monotonic()
    try:
        with client(timeout_ms / 1000) as http:
            response = http.request(method, url, **kwargs)
    except httpx.TimeoutException as e:
        status, error = "timeout", e
    except httpx.TransportError as e:
        status, error = "offline", e
    else:
        ms = round((time.monotonic() - started) * 1000)
        logger.info("%s response: %s %s in %s ms: %s", name, response.status_code, url, ms,
                    body_for_log(response) if "json" in response.headers.get("content-type", "") else "<binary>")
        status = "ok" if response.is_success else "http_error"
        return response, CallResult(status, response.status_code, ms)
    ms = round((time.monotonic() - started) * 1000)
    logger.error("%s request failed: %s %s in %s ms", name, type(error).__name__, url, ms)
    return None, CallResult(status, None, ms, error=mask(f"{type(error).__name__}: {error}")[:500])


def detail_of(response):
    try:
        return response.json().get("detail")
    except (ValueError, AttributeError):
        return None


def detail_for_log(detail):
    """loc, type, msg ошибок валидации или начало другого detail, замаскировано. input не берём: там данные клиента"""
    if detail is None:
        return ""
    if isinstance(detail, list):
        fields = [{k: item.get(k) for k in ("loc", "type", "msg")} for item in detail if isinstance(item, dict)]
        return mask(fields)
    if isinstance(detail, dict):
        detail = {k: v for k, v in detail.items() if k != "input"}
    return mask(repr(detail))[:200]
