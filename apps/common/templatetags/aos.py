import re

from django import template

from apps.common.i18n import localized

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
