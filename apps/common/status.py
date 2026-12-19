"""Единственное место, где статус становится видом на странице.

Тон: ok | err | warn | info | pur | none. Это классы tone-* в static/css/ui.css и иконки status-* в icons.py.
"""

STATUS_MAP = {
    # Результаты факторов
    "pass": "ok",
    "exception": "ok",
    "reject": "err",
    "manual": "warn",
    "skipped": "none",
    "not_applicable": "none",
    # Статусы проверки
    "queued": "none",
    "awaiting_pdf": "none",
    "mib": "info",
    "katm": "info",
    "evaluating": "info",
    "done": "ok",
    "error": "err",
    # Версии стоп-факторов
    "published": "ok",
    "draft": "info",
    "pending_review": "warn",
    "archived": "none",
    # Ответы источников; любой другой статус вызова — ошибка (call_tone)
    "ok": "ok",
    "frozen": "warn",
    # Роли
    "su": "pur",
    "admin": "pur",
    "moderator": "info",
    "auditor": "none",
    # Тип клиента
    "new": "info",
    "old": "pur",
    # Действия журнала
    "create": "ok",
    "publish": "ok",
    "approve": "ok",
    "delete": "err",
    "update": "info",
    "submit": "warn",
    "rollback": "warn",
}

# Цвет вердикта выбирает администратор организации в конструкторе
BADGE_TONES = {"emerald": "ok", "rose": "err", "amber": "warn", "blue": "info", "zinc": "none"}
# Передача андеррайтеру — не отказ. В уже опубликованных версиях шаблона msfs у неё красный цвет,
# а опубликованные версии не меняются, поэтому тон задан по коду
VERDICT_TONES = {"underwriter": "warn"}


def tone(status):
    return STATUS_MAP.get(str(status), "none")


def call_tone(status):
    return STATUS_MAP.get(str(status), "err")


def verdict_tone(code, badge):
    return VERDICT_TONES.get(code) or BADGE_TONES.get(badge, "none")
