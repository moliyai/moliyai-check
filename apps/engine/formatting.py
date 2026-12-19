"""Отображение значений и порогов на трёх языках."""
from apps.common.i18n import LANGS, TRANSLATIONS

from .conditions import NO_VALUE


def text(key_or_texts, lang):
    """Ключ перевода, словарь {lang: текст} или просто текст"""
    if isinstance(key_or_texts, dict):
        return key_or_texts.get(lang) or key_or_texts.get("ru") or ""
    if key_or_texts in TRANSLATIONS[lang]:
        return TRANSLATIONS[lang][key_or_texts]
    return str(key_or_texts or "")


def spaced(number):
    return f"{number:,.0f}".replace(",", " ")


def format_value(value, kind, lang, display=None):
    display = display or {}
    t = TRANSLATIONS[lang]
    if value is NO_VALUE or value is None:
        return t["no_data"]
    if kind == "bool":
        texts = display.get("true") if value else display.get("false")
        return text(texts, lang) if texts else ("✓" if value else "—")
    if kind in ("money", "days", "number") and isinstance(value, (int, float)) and not isinstance(value, bool):
        if value == 0 and display.get("zero"):
            return text(display["zero"], lang)
        if kind == "money":
            return f"{spaced(value)} {t['sum']}"
        if kind == "days":
            return f"{int(value)} {t['days']}"
        return spaced(value) if float(value).is_integer() else str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def value_display(state, kind, extras=()):
    """{lang: текст} основного значения правила, с дополнительными частями и пояснением исхода"""
    display = state.display
    result = {}
    for lang in LANGS:
        if state.value is NO_VALUE and state.reason:
            result[lang] = text(state.reason, lang)
            continue
        parts = [format_value(state.value, display.get("format") or kind, lang, display)]
        for extra_label, extra_value, extra_kind in extras:
            parts.append(f"{text(extra_label, lang)}: {format_value(extra_value, extra_kind, lang)}")
        line = ", ".join(parts) if not display.get("label") else f"{text(display['label'], lang)}: {', '.join(parts)}"
        if state.note:
            line += f" ({text(state.note, lang)})"
        result[lang] = line
    return result


def threshold_display(state, kind):
    if state.display.get("threshold"):
        return {lang: text(state.display["threshold"], lang) for lang in LANGS}
    if state.threshold is None:
        return None
    return {lang: f"> {format_value(state.threshold, state.display.get('format') or kind, lang)}" for lang in LANGS}
