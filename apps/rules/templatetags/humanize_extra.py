import re

from django import template
from django.utils.html import conditional_escape
from django.utils.safestring import mark_safe

from apps.common.ui import tr
from apps.portal.presenters import BADGE_CLASSES

register = template.Library()

RESULT_COLORS = {
    "Отказ": "text-rose-700", "Ручная проверка": "text-amber-700", "Пройдено": "text-emerald-700",
    "Исключение": "text-blue-700",
}


def colors():
    """Слова результата на текущем языке → цвет"""
    return {tr(word): css for word, css in RESULT_COLORS.items()}


@register.filter
def result_words(text):
    """Выделить цветом результат в начале каждой части фразы («Отказ, если …»)"""
    escaped = conditional_escape(text)
    words = colors()
    pattern = r"(^|; )(" + "|".join(re.escape(conditional_escape(w)) for w in words) + r")(,)"
    words = {conditional_escape(w): css for w, css in words.items()}
    return mark_safe(re.sub(pattern, lambda m: f'{m[1]}<b class="{words[m[2]]}">{m[2]}</b>{m[3]}', escaped))


@register.filter
def spaced(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    return f"{value:,.0f}".replace(",", " ") if float(value).is_integer() else str(value)


@register.filter
def badge_classes(color):
    return BADGE_CLASSES.get(color, BADGE_CLASSES["zinc"])


@register.filter
def factor_state(text):
    """Результат фактора в симуляции: «reject», «exception I-8b», «—» → слова на текущем языке"""
    from apps.rules.humanize import RESULTS_LOWER

    result, _, exception = str(text or "").partition(" ")
    if result in ("—", "нет", ""):
        return tr("не проверялся")
    word = str(RESULTS_LOWER.get(result, result))
    return f"{word} {exception}" if exception else word
