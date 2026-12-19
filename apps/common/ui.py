"""Перевод интерфейса администрирования: русский текст — ключ, переводы — в ui_texts.TEXTS.

    tr("Сохранить")                       → «Saqlash» / «Сақлаш» на текущем языке запроса
    tr("Версия {n}", n=3)                 → подстановка после перевода
    tr_lazy("Название")                   → для подписей форм, вычисляется при выводе
    {% tr "Сохранить" %}                  → в шаблонах (тег встроен, load не нужен)
    {{ value|tr }}                        → перевод значения переменной

Язык запроса ставит LanguageMiddleware. Узбекская кириллица по умолчанию получается транслитерацией
латиницы (to_cyrillic), но в словаре её можно задать вручную: "ru": ("латиница", "кириллица").
"""
import re
from contextvars import ContextVar

from django.utils.functional import lazy

from .i18n import LANGS, get_lang

_lang = ContextVar("ui_lang", default="ru")


def current_lang():
    return _lang.get()


def set_lang(lang):
    return _lang.set(lang if lang in LANGS else "ru")


class LanguageMiddleware:
    """Язык интерфейса на время запроса: ?lang=, сессия, профиль (см. i18n.get_lang)"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.lang = get_lang(request)
        token = set_lang(request.lang)
        try:
            return self.get_response(request)
        finally:
            _lang.reset(token)


def _table():
    from .ui_texts import TEXTS

    return TEXTS


_cache = {}


def translate(text, lang):
    if lang == "ru" or not text:
        return text
    key = (text, lang)
    if key not in _cache:
        entry = _table().get(text)
        if entry is None:
            _cache[key] = text
        else:
            lat, cyr = (entry, None) if isinstance(entry, str) else entry
            _cache[key] = lat if lang == "uz_lat" else (cyr or to_cyrillic(lat))
    return _cache[key]


def tr(text, **values):
    result = translate(text, current_lang())
    return result.format(**values) if values else result


tr_lazy = lazy(tr, str)


_JS_KEYS = None


def js_texts():
    """Переводы строк T('...') из static/js/rule-editor.js на текущий язык"""
    global _JS_KEYS
    if _JS_KEYS is None:
        from django.conf import settings

        source = (settings.BASE_DIR / "static" / "js" / "rule-editor.js").read_text()
        _JS_KEYS = sorted(set(re.findall(r"T\('([^'\\]+)'\)", source)) | set(
            re.findall(r"^\s+\w+: '([^']*[А-Яа-яЁё][^']*)'", source, re.M)) | set(
            re.findall(r"(?<=[,{] )\w+: '([^']*[А-Яа-яЁё][^']*)'", source)))
    lang = current_lang()
    return {key: translate(key, lang) for key in _JS_KEYS if translate(key, lang) != key}


# --- Узбекская латиница → кириллица ------------------------------------------------

_KEEP = {"PDF", "API", "JSON", "HTTP", "HTTPS", "URL", "ID", "OpenAPI", "Freeze", "MoliyAI", "Automated",
         "Onboarding", "Ecofin", "Swagger", "Editor", "Postman", "Insomnia", "Lucide", "UUID", "OK", "Bearer", "CSV",
         "POST", "GET", "PUT", "ICAO", "CRM", "BNPL", "MB", "ms", "tuyona-msfs", "msfs", "curl",
         # коды API и результатов, которые пользователь видит как есть
         "pass", "reject", "manual", "done", "error", "queued", "evaluating", "mib", "katm", "true", "false",
         "new", "old", "hard", "retryable", "status", "all", "any", "not", "results"}
_APOS = "'ʻ‘’`ʼ"
_DIGRAPHS = [("yo" + a, "йў") for a in _APOS] + [
    ("o" + a, "ў") for a in _APOS] + [("g" + a, "ғ") for a in _APOS] + [
    ("tsiya", "ция"), ("sh", "ш"), ("ch", "ч"), ("yo", "ё"), ("yu", "ю"), ("ya", "я"), ("ye", "е"),
]
_SINGLE = dict(zip("abdfghijklmnopqrstuvxyz", "абдфгҳижклмнопқрстувхйз"))
_VOWELS = set("aeiouаеиоуэўёюя")
# Не переводим: {подстановки}, коды факторов и версий (S-13, MIB-1, v2), латинские служебные слова
_TOKEN = re.compile(r"\\[a-z]|\{[^}]*\}|%\([^)]*\)[sd]|\b[A-Z]{1,4}-\d+\b|\bv\d+\b|[A-Za-z](?:[A-Za-z0-9_" + _APOS +
                    r"\-]|\.(?=[A-Za-z]))*")


def _word(word):
    # Латинские коды и имена полей (katm_upload, results.has_reject, X-API-Key) не переводим
    if word in _KEEP or word.startswith("http") or "_" in word or "." in word or re.search(r"\d", word) \
            or re.search(r"-[A-Z]", word):
        return word
    out, i, low = [], 0, word.lower()
    while i < len(word):
        chunk = None
        for lat, cyr in _DIGRAPHS:
            if low.startswith(lat, i):
                chunk, size = cyr, len(lat)
                break
        if chunk is None:
            ch = low[i]
            size = 1
            if ch == "e":
                prev = low[i - 1] if i else ""
                chunk = "э" if not prev or prev in _VOWELS else "е"
            elif ch in _APOS:
                chunk = "ъ"
            else:
                chunk = _SINGLE.get(ch, word[i])
        original = word[i:i + size]
        if original[:1].isupper():
            chunk = chunk.upper() if (original.isupper() and (size > 1 or word.isupper())) or len(word) == 1 \
                else chunk[:1].upper() + chunk[1:]
            if word.isupper() and len(word) > 1:
                chunk = chunk.upper()
        out.append(chunk)
        i += size
    return "".join(out)


def to_cyrillic(text):
    def replace(match):
        token = match.group(0)
        if token.startswith(("{", "%", "\\")) or re.fullmatch(r"[A-Z]{1,4}-\d+|v\d+", token):
            return token
        return _word(token)

    return _TOKEN.sub(replace, text)
