import re

from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from apps.common import status as statuses
from apps.common.i18n import localized
from apps.common.icons import ICONS

register = template.Library()


@register.filter
def i18n(texts, lang):
    """{{ organization.name|i18n:lang }}"""
    return localized(texts, lang)


@register.filter
def get(mapping, key):
    """{{ t|get:"status_done" }}"""
    if isinstance(mapping, dict):
        return mapping.get(key, "")
    return ""


@register.filter
def pairs(mapping):
    """Пары ключ-значение словаря. В шаблоне dict.items берёт ключ «items», если он есть"""
    return list(mapping.items()) if isinstance(mapping, dict) else []


@register.simple_tag(name="tr")
def tr_tag(text, **values):
    """{% tr "Сохранить" %} или {% tr "Версия {n}" n=version.number %}"""
    from apps.common.ui import tr

    return tr(text, **values)


@register.filter(name="tr")
def tr_filter(text):
    """{{ label|tr }} — перевод текста из переменной"""
    from apps.common.ui import tr

    return tr(str(text)) if text not in (None, "") else text


# Комментарии версий, которые система пишет сама (хранятся на языке того, кто создал версию)
_COMMENTS = [
    (re.compile(r"^Копия v(?P<number>\d+) \((?P<code>[^)]+)\)$"), "Копия v{number} ({code})"),
    (re.compile(r"^Откат к v(?P<number>\d+)$"), "Откат к v{number}"),
    (re.compile(r"^Из шаблона «(?P<name>.+)»$"), "Из шаблона «{name}»"),
]


@register.filter
def version_comment(text):
    """{{ version.comment|version_comment }} — системный комментарий на текущем языке"""
    from apps.common.ui import tr

    for pattern, key in _COMMENTS:
        if match := pattern.match(text or ""):
            return tr(key, **{name: tr(value) for name, value in match.groupdict().items()})
    return tr(text) if text else ""


# --- Компоненты (стили в static/css/ui.css) ------------------------------------


@register.simple_tag
def icon(name, size=16, css=""):
    """{% icon "users" %} — встроенный SVG, цвет берёт от текста. Названия в apps/common/icons.py"""
    return format_html(
        '<svg class="icon {}" width="{}" height="{}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="{}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>',
        css, size, size, "2.5" if name.startswith("status-") else "2", mark_safe(ICONS[name]),
    )


@register.simple_tag
def badge(text, tone="none", icon_name="", css="", title=""):
    """{% badge organization.name icon_name="building-2" %} — метка. title — подсказка, если текст может обрезаться"""
    return format_html('<span class="badge tone-{} {}"{}>{}<span class="badge__text">{}</span></span>',
                       tone, css, format_html(' title="{}"', title) if title else "",
                       icon(icon_name, 12) if icon_name else "", text)


@register.simple_tag
def status_badge(text, tone="none"):
    """{% status_badge "Одобрено" "ok" %} — статус: метка с иконкой тона"""
    icon_name = f"status-{tone}" if f"status-{tone}" in ICONS else ""
    return badge(text, tone, icon_name, "badge--status")


@register.simple_tag
def status_icon(tone, label):
    """{% status_icon "ok" "Пройдено" %} — квадратик без текста, label читает скринридер"""
    return format_html('<span class="status-square tone-{}" role="img" aria-label="{}" title="{}">{}</span>',
                       tone, label, label, icon(f"status-{tone}", 13))


@register.filter
def tone(status):
    """{{ version.status|tone }} — тон статуса, см. apps/common/status.py"""
    return statuses.tone(status)
