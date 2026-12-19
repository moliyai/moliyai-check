"""Сравнение двух версий правил: что добавлено, удалено и изменено."""
import json

from apps.common.i18n import localized

from .models import Dictionary, Parameter, Rule, RuleException, SourcePolicy, VerdictPolicy
from apps.common.ui import tr, tr_lazy

FIELD_LABELS = {
    "title": tr_lazy("Название"), "level": tr_lazy("Уровень"), "tags": tr_lazy("Теги"), "is_enabled": tr_lazy("Включено"), "eval_order": tr_lazy("Порядок"),
    "applies_to": tr_lazy("Применяется к"), "metric_id": tr_lazy("Метрика"), "metric_params": tr_lazy("Параметры метрики"),
    "threshold_default": tr_lazy("Порог"), "threshold_cases": tr_lazy("Условные пороги"), "outcomes": tr_lazy("Исходы"), "guards": tr_lazy("Проверки данных"),
    "default_result": tr_lazy("По умолчанию"), "on_missing": tr_lazy("Нет данных"), "short_circuit": tr_lazy("Досрочный отказ"),
    "display": tr_lazy("Отображение"), "phase": tr_lazy("Этап"), "priority": tr_lazy("Приоритет"), "target": tr_lazy("Цель"),
    "from_results": tr_lazy("Из результатов"), "condition": tr_lazy("Условие"), "to_result": tr_lazy("Итог"), "annotation": tr_lazy("Пояснение"),
    "api_code": tr_lazy("Код в API"), "badge": tr_lazy("Цвет"), "code": tr_lazy("Код"), "on_failure": tr_lazy("При сбое"), "timeout_ms": tr_lazy("Таймаут"),
    "retries": tr_lazy("Повторы"), "settings": tr_lazy("Настройки"), "value": tr_lazy("Значение"), "value_type": tr_lazy("Тип"), "match_mode": tr_lazy("Сравнение"),
    "items": tr_lazy("Значения"),
}

SECTIONS = (
    (tr_lazy("Правила"), Rule, "code", ("title", "level", "tags", "is_enabled", "eval_order", "applies_to", "metric_id",
                               "metric_params", "threshold_default", "threshold_cases", "outcomes", "guards",
                               "default_result", "on_missing", "short_circuit", "display")),
    (tr_lazy("Исключения"), RuleException, "code", ("title", "is_enabled", "phase", "priority", "target", "from_results",
                                           "condition", "to_result", "annotation")),
    (tr_lazy("Вердикты"), VerdictPolicy, "code", ("title", "priority", "api_code", "badge", "is_enabled", "condition")),
    (tr_lazy("Источники"), SourcePolicy, "source", ("is_enabled", "on_failure", "timeout_ms", "retries", "settings")),
    (tr_lazy("Параметры"), Parameter, "key", ("value", "value_type")),
)


def show(value):
    if isinstance(value, dict) and set(value) <= {"ru", "uz_lat", "uz_cyr"} and value:
        return localized(value, "ru")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, bool):
        return tr("да") if value else tr("нет")
    return "—" if value is None else str(value)


def normalize(value):
    """Одиночное условие и группа «И» из одного условия — одно и то же; пустые параметры не важны"""
    if isinstance(value, dict):
        value = {k: normalize(v) for k, v in value.items() if not (k == "params" and v == {})}
        if set(value) == {"all"} and isinstance(value["all"], list) and len(value["all"]) == 1:
            return value["all"][0]
        return value
    if isinstance(value, list):
        return [normalize(v) for v in value]
    return value


def compare_rows(model, key, fields, old_version, new_version):
    old = {getattr(r, key): r for r in model.objects.filter(version=old_version)}
    new = {getattr(r, key): r for r in model.objects.filter(version=new_version)}
    items = []
    for name in sorted(set(old) | set(new), key=str):
        if name not in old:
            items.append({"key": name, "status": "added", "changes": []})
        elif name not in new:
            items.append({"key": name, "status": "removed", "changes": []})
        else:
            changes = [
                {"field": FIELD_LABELS.get(f, f), "old": show(getattr(old[name], f)), "new": show(getattr(new[name], f))}
                for f in fields if normalize(getattr(old[name], f)) != normalize(getattr(new[name], f))
            ]
            if changes:
                items.append({"key": name, "status": "changed", "changes": changes})
    return items


def compare_dictionaries(old_version, new_version):
    def load(version):
        return {
            d.code: (d.match_mode, sorted((i.value, json.dumps(i.attrs, sort_keys=True)) for i in d.items.all()))
            for d in Dictionary.objects.filter(version=version).prefetch_related("items")
        }

    old, new = load(old_version), load(new_version)
    items = []
    for code in sorted(set(old) | set(new)):
        if code not in old:
            items.append({"key": code, "status": "added", "changes": []})
        elif code not in new:
            items.append({"key": code, "status": "removed", "changes": []})
        elif old[code] != new[code]:
            changes = []
            if old[code][0] != new[code][0]:
                changes.append({"field": tr("Сравнение"), "old": old[code][0], "new": new[code][0]})
            removed = [v for v, _ in old[code][1] if (v, _) not in new[code][1]]
            added = [v for v, _ in new[code][1] if (v, _) not in old[code][1]]
            if removed or added:
                changes.append({"field": tr("Значения"), "old": ", ".join(removed) or "—", "new": ", ".join(added) or "—"})
            items.append({"key": code, "status": "changed", "changes": changes})
    return items


def compare(old_version, new_version):
    """[{"title": "Правила", "items": [{"key", "status": added/removed/changed, "changes": [...]}]}]"""
    sections = [
        {"title": title, "items": compare_rows(model, key, fields, old_version, new_version)}
        for title, model, key, fields in SECTIONS
    ]
    sections.append({"title": tr("Справочники"), "items": compare_dictionaries(old_version, new_version)})
    return [s for s in sections if s["items"]]
