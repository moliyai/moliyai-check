"""Правила, исключения и вердикты обычными словами — для людей, которые не знают устройства системы.

Пример: S-8 → «Отказ, если ежемесячный платёж по всем кредитам больше порога. Порог: 3 000 000 сум;
5 000 000 сум, если есть открытый кредит вида из списка «Авто и ипотека»».
"""
from apps.common.i18n import localized
from apps.common.ui import current_lang, tr, tr_lazy

OPS = {
    "eq": tr_lazy("равно"), "ne": tr_lazy("не равно"), "gt": tr_lazy("больше"), "gte": tr_lazy("не меньше"),
    "lt": tr_lazy("меньше"), "lte": tr_lazy("не больше"), "in": tr_lazy("одно из"), "not_in": tr_lazy("не из"),
    "contains": tr_lazy("содержит"), "starts_with": tr_lazy("начинается с"), "between": tr_lazy("между"),
    "is_null": tr_lazy("нет данных"), "is_not_null": tr_lazy("есть данные"), "is_empty": tr_lazy("пусто"),
    "not_empty": tr_lazy("не пусто"), "intersects": tr_lazy("есть среди"), "not_intersects": tr_lazy("нет среди"),
    "subset_of": tr_lazy("только из"), "not_subset_of": tr_lazy("есть кроме"),
}
# Фраза сравнения целиком: в узбекском число стоит перед словом сравнения («250 dan kam»)
OP_PHRASES = {
    "eq": "{what} равно {value}", "ne": "{what} не равно {value}", "gt": "{what} больше {value}",
    "gte": "{what} не меньше {value}", "lt": "{what} меньше {value}", "lte": "{what} не больше {value}",
    "in": "{what} — одно из: {value}", "not_in": "{what} — не из: {value}", "contains": "{what} содержит {value}",
    "starts_with": "{what} начинается с {value}", "between": "{what} между {value}",
    "intersects": "{what} — есть среди: {value}", "not_intersects": "{what} — нет среди: {value}",
    "subset_of": "{what} — только из: {value}", "not_subset_of": "{what} — есть кроме: {value}",
}
# Операции, понятные неспециалисту, — в этом порядке в простом редакторе
SIMPLE_OPS = ["gt", "gte", "lt", "lte", "eq", "ne"]

RESULTS = {"reject": tr_lazy("Отказ"), "manual": tr_lazy("Ручная проверка"), "pass": tr_lazy("Пройдено"),
           "exception": tr_lazy("Исключение"), "skipped": tr_lazy("Пропустить"), "skip": tr_lazy("Пропустить")}
RESULTS_LOWER = {"reject": tr_lazy("отказ"), "manual": tr_lazy("ручная проверка"), "pass": tr_lazy("пройдено"),
                 "exception": tr_lazy("исключение"), "skipped": tr_lazy("пропустить"), "skip": tr_lazy("пропустить")}
# «Заменяет отказ на ручную проверку»
RESULTS_ACC = {"reject": tr_lazy("отказ"), "manual": tr_lazy("ручную проверку"), "pass": tr_lazy("«пройдено»"),
               "exception": tr_lazy("исключение"), "skipped": tr_lazy("пропуск")}


def lcfirst(text):
    """Первая буква строчная, кроме аббревиатур (МИБ, КАТМ)"""
    text = str(text or "")
    if not text or (len(text) > 1 and text[1].isupper()):
        return text
    return text[0].lower() + text[1:]

UNITS = {"money": tr_lazy("сум"), "days": tr_lazy("дн.")}

# Подписи параметров метрик и их значений
PARAMS = {
    "contract_filter": {"label": tr_lazy("Какие кредиты"), "values": {
        "all": tr_lazy("все кредиты"), "open": tr_lazy("открытые кредиты"), "retail": tr_lazy("рассрочки (розница)"),
        "non_retail": tr_lazy("кредиты без рассрочек"), "open_non_retail": tr_lazy("открытые кредиты без рассрочек"),
        "own": tr_lazy("наши кредиты (Ecofin)")}},
    "kind": {"label": tr_lazy("Долг"), "values": {"principal": tr_lazy("по основному долгу"), "interest": tr_lazy("по процентам")}},
    "period_days": {"label": tr_lazy("За период, дней")},
    "days": {"label": tr_lazy("За период, дней")},
    "tolerance_days": {"label": tr_lazy("Допуск по дате, дней")},
    "threshold_days": {"label": tr_lazy("Просрочка больше, дней"), "phrase": tr_lazy("просрочка больше {} дн.")},
    "recent_days": {"label": tr_lazy("Без новых записей, дней"), "phrase": tr_lazy("без новых записей {} дн.")},
    "min_closed_clean": {"label": tr_lazy("Закрытых без просрочек, не меньше"), "phrase": tr_lazy("закрытых без просрочек не меньше {}")},
    "overdue_days": {"label": tr_lazy("Просрочка больше, дней"), "phrase": tr_lazy("просрочка больше {} дн.")},
    "group": {"label": tr_lazy("Вид долга"), "values": {"court": tr_lazy("суд"), "tax": tr_lazy("налоги"), "admin": tr_lazy("штрафы"), "other": tr_lazy("прочее")}},
    "dictionary": {"label": tr_lazy("Список")},
    "path": {"label": tr_lazy("Путь в отчёте")},
    "codes": {"label": tr_lazy("Только факторы")},
    "levels": {"label": tr_lazy("Только важность"), "values": {1: tr_lazy("ключевые"), 2: tr_lazy("второстепенные")}},
    "tags": {"label": tr_lazy("Только с пометкой"), "values": {"hard": tr_lazy("жёсткий отказ")}},
    "exclude": {"label": tr_lazy("Кроме факторов")},
    "exclude_self": {"label": tr_lazy("Кроме этого фактора")},
    "result": {"label": tr_lazy("Результат"), "values": RESULTS_LOWER},
}

# Значения метрик-строк
VALUES = {
    "application.client_type": {"new": tr_lazy("новый"), "old": tr_lazy("старый")},
    "application.check_mode": {"katm_upload": tr_lazy("КАТМ PDF"), "katm_loader": tr_lazy("КАТМ по API"), "mib_only": tr_lazy("только МИБ")},
    "application.channel": {"portal": tr_lazy("портал"), "api": "API"},
}

LEVELS = {1: tr_lazy("Ключевой"), 2: tr_lazy("Второстепенный"), None: tr_lazy("Без уровня")}
LEVEL_HINTS = {1: tr_lazy("отказ без исключений"), 2: tr_lazy("возможны исключения"), None: tr_lazy("отдельная проверка")}
PHASES = {"rule": tr_lazy("сразу при проверке фактора"), "post": tr_lazy("после проверки всех факторов"),
          "final": tr_lazy("в самом конце, после проверок данных")}


class Namer:
    """Подписи метрик, справочников и параметров версии"""

    def __init__(self, metrics=None, dictionaries=None, params=None):
        from .models import MetricDefinition

        if metrics is None:
            metrics = {m.code: m for m in MetricDefinition.objects.all()}
        self.metrics = metrics
        self.dictionaries = dictionaries or {}
        self.params = params or {}

    @classmethod
    def for_version(cls, version):
        from .models import Dictionary, Parameter

        return cls(
            dictionaries={d.code: localized(d.name, current_lang()) or d.code
                          for d in Dictionary.objects.filter(version=version)},
            params={p.key: p.value for p in Parameter.objects.filter(version=version)},
        )

    def metric_name(self, code):
        metric = self.metrics.get(code)
        return localized(metric.name, current_lang()) if metric else code

    def value_type(self, code):
        metric = self.metrics.get(code)
        return metric.value_type if metric else "number"

    # --- Значения ---

    def number(self, value, kind):
        if isinstance(value, bool):
            return tr("да") if value else tr("нет")
        if isinstance(value, (int, float)):
            text = f"{value:,.0f}".replace(",", " ") if float(value).is_integer() else str(value)
            unit = UNITS.get(kind)
            return f"{text} {unit}" if unit else text
        return str(value)

    def value(self, value, kind, metric=None):
        if isinstance(value, dict):
            if value.get("ref") == "threshold":
                return tr("порога")
            if "param" in value:
                base = self.params.get(value["param"])
                mul = value.get("mul", 1)
                total = base * mul if isinstance(base, (int, float)) else None
                prefix = f"{self.number(mul, 'number')} × " if mul != 1 else ""
                shown = f" ({self.number(total, kind)})" if total is not None else ""
                return f"{prefix}{value['param']}{shown}"
            return str(value)
        if isinstance(value, list):
            names = VALUES.get(metric, {})
            return ", ".join(str(names.get(v, v)) for v in value)
        if isinstance(value, str):
            return f"«{VALUES.get(metric, {}).get(value, value)}»"
        return self.number(value, kind)

    def params_text(self, params):
        parts = []
        for name, value in (params or {}).items():
            spec = PARAMS.get(name, {})
            if name in ("period_days", "days"):
                parts.append(period(value))
            elif name == "dictionary":
                parts.append(f"«{self.dictionaries.get(value, value)}»")
            elif "phrase" in spec:
                parts.append(str(spec["phrase"]).format(value))
            elif name == "exclude_self":
                if value:
                    parts.append(tr("кроме этого фактора"))
            elif "values" in spec:
                values = value if isinstance(value, list) else [value]
                parts.append(", ".join(str(spec["values"].get(v, v)) for v in values))
            elif name == "codes":
                parts.append(tr("по факторам {codes}", codes=", ".join(value)))
            elif name == "exclude":
                parts.append(tr("кроме {codes}", codes=", ".join(value)))
            elif name == "tolerance_days":
                continue  # техническая деталь
            else:
                parts.append(f"{str(spec.get('label', name)).lower()} {value}")
        return ", ".join(parts)

    # --- Условия ---

    def results_leaf(self, code, params, op, value):
        """Метрики results.* — естественной фразой"""
        params = dict(params or {})
        if code in ("results.has_reject", "results.has_result") and op in ("eq", "ne") and isinstance(value, bool):
            positive = value == (op == "eq")
            if code == "results.has_reject":
                what = tr("отказ")
            else:
                what = f"«{RESULTS_LOWER.get(params.pop('result', ''), '')}»"
            where = []
            if params.get("tags"):
                where.append(tr("по фактору с пометкой «жёсткий отказ»") if params["tags"] == ["hard"]
                             else tr("по факторам с пометкой {tags}", tags=", ".join(params["tags"])))
            if params.get("levels"):
                levels = [{1: tr("ключевым"), 2: tr("второстепенным")}.get(lv, str(lv)) for lv in params["levels"]]
                where.append(tr("по {levels} факторам", levels=tr(" и ").join(levels)))
            if params.get("codes"):
                where.append(tr("по факторам {codes}", codes=", ".join(params["codes"])))
            if params.get("exclude_self"):
                where.append(tr("по другим факторам"))
            if params.get("exclude"):
                where.append(tr("кроме {codes}", codes=", ".join(params["exclude"])))
            where = " ".join(where)
            if positive:
                return tr("есть {what} {where}", what=what, where=where).strip()
            return tr("нет {what} {where}", what=what, where=where).strip()
        if code == "results.exception_codes":
            if op == "not_empty":
                return tr("применено любое исключение")
            if op == "is_empty":
                return tr("исключений нет")
            if op == "not_subset_of":
                return tr("применено исключение, кроме {codes}", codes=", ".join(value or []))
            if op == "intersects":
                return tr("применено одно из исключений {codes}", codes=", ".join(value or []))
        return None

    def leaf(self, node, subject=None, subject_kind="number"):
        """subject — название основной метрики правила (лист без метрики сравнивает её)"""
        code = node.get("metric") or node.get("fact")
        op = node.get("op", "eq")
        value = node.get("value")
        if code and code.startswith("results.") and (text := self.results_leaf(code, node.get("params"), op, value)):
            return text
        if code:
            name = lcfirst(self.metric_name(code))
            params = self.params_text(node.get("params"))
            if params and name.endswith(tr("из списка")) and set(node.get("params") or {}) == {"dictionary"}:
                what = f"{name} {params}"
            else:
                what = f"{name} ({params})" if params else name
            kind = self.value_type(code)
        else:
            what, kind, code = lcfirst(subject or tr("значение")), subject_kind, None
        if kind == "bool" and op in ("eq", "ne") and isinstance(value, bool):
            positive = value == (op == "eq")
            return f"{what} — {tr('да') if positive else tr('нет')}"
        if op in ("eq", "ne") and isinstance(value, str):
            shown = self.value(value, kind, code)
            return f"{what} — {shown}" if op == "eq" else tr("{what} — не {value}", what=what, value=shown)
        if op in ("is_null", "is_not_null", "is_empty", "not_empty"):
            return f"{what}: {OPS[op]}"
        if op in OP_PHRASES:
            return tr(OP_PHRASES[op], what=what, value=self.value(value, kind, code))
        return f"{what} {op} {self.value(value, kind, code)}"

    def condition(self, node, subject=None, subject_kind="number", nested=False):
        if not node:
            return tr("всегда")
        if "not" in node:
            return tr("не ({condition})", condition=self.condition(node['not'], subject, subject_kind, True))
        for key, word in (("all", tr(" и ")), ("any", tr(" или "))):
            if key in node:
                items = [self.condition(child, subject, subject_kind, True) for child in node[key]]
                if not items:
                    return tr("всегда")
                if len(items) == 1:
                    return items[0]
                text = word.join(items)
                return f"({text})" if nested else text
        return self.leaf(node, subject, subject_kind)

    # --- Правило ---

    def rule(self, rule):
        """{"main": главная фраза, "details": [пояснения]}"""
        subject = self.metric_name(rule.metric_id) if rule.metric_id else None
        params = self.params_text(rule.metric_params)
        subject_full = f"{subject} ({params})" if subject and params else subject
        kind = self.value_type(rule.metric_id) if rule.metric_id else "number"

        lines = []
        for outcome in rule.outcomes or []:
            when = self.condition(outcome.get("when"), subject_full, kind)
            note = localized(outcome.get("note"), current_lang()) if isinstance(outcome.get("note"), dict) \
                else outcome.get("note")
            lines.append(tr("{result}, если {when}", result=RESULTS.get(outcome.get("result"), outcome.get("result")),
                            when=when) + (f" ({note})" if note else ""))
        lines = lines or [tr("Всегда: {result}", result=RESULTS_LOWER.get(rule.default_result))]
        main = "; ".join(lines)

        details = []
        if rule.threshold_default is not None or rule.threshold_cases:
            parts = []
            if rule.threshold_default is not None:
                parts.append(self.value(rule.threshold_default, kind))
            for case in rule.threshold_cases or []:
                parts.append(tr("{value}, если {when}", value=self.value(case.get("value"), kind),
                                when=self.condition(case.get("when"))))
            details.append(tr("Порог: {items}", items="; ".join(parts)))
        if rule.outcomes and rule.default_result != "pass":
            details.append(tr("В остальных случаях: {result}", result=RESULTS_LOWER.get(rule.default_result)))
        for guard in rule.guards or []:
            keep = tr(", найденный отказ остаётся") if guard.get("keep_reject", True) else ""
            details.append(tr("Если {when} — {result}", when=self.condition(guard.get("when")),
                              result=RESULTS_LOWER.get(guard.get("result", "manual"))) + keep)
        details.append(tr("Нет данных — {result}", result=RESULTS_LOWER.get(rule.on_missing, rule.on_missing)))
        scope = rule.applies_to or {}
        if scope.get("client_types"):
            details.append(tr("Только для клиентов: {items}", items=", ".join(
                str(VALUES["application.client_type"].get(v, v)) for v in scope["client_types"])))
        if scope.get("check_modes"):
            details.append(tr("Только при проверке: {items}", items=", ".join(
                str(VALUES["application.check_mode"].get(v, v)) for v in scope["check_modes"])))
        if rule.short_circuit:
            details.append(tr("При отказе проверка завершается сразу после МИБ, отчёт КАТМ не запрашивается"))
        return {"main": main, "lines": lines, "details": details}

    def exception(self, exception):
        target = exception.target or {}
        if target.get("rule_codes"):
            codes = ", ".join(target["rule_codes"])
            where = tr("в факторе {codes}", codes=codes) if len(target["rule_codes"]) == 1 \
                else tr("в факторах {codes}", codes=codes)
        elif target.get("levels"):
            levels = [{1: tr("ключевых"), 2: tr("второстепенных")}.get(level, str(level)) for level in target["levels"]]
            where = tr("во всех {levels} факторах", levels=tr(" и ").join(levels))
        else:
            where = tr("в факторах")
        if target.get("exception_codes"):
            where += " " + tr("с исключением {codes}", codes=", ".join(target["exception_codes"]))
        from_results = tr(" или ").join(str(RESULTS_ACC.get(r, r)) for r in exception.from_results or ["reject"])
        return {
            "main": tr("Заменяет {old} на {new} {where}, если {when}", old=from_results,
                       new=RESULTS_ACC.get(exception.to_result), where=where, when=self.condition(exception.condition)),
            "details": [tr("Когда: {phase}", phase=PHASES.get(exception.phase, exception.phase))],
        }

    def verdict(self, verdict):
        title = localized(verdict.title, current_lang())
        if not verdict.condition:
            return {"main": tr("«{title}» — во всех остальных случаях", title=title), "details": []}
        return {"main": tr("«{title}», если {when}", title=title, when=self.condition(verdict.condition)), "details": []}


def period(days):
    try:
        days = int(days)
    except (TypeError, ValueError):
        return tr("за {n} дн.", n=days)
    if days % 365 == 0:
        return tr("за {n} мес.", n=days // 365 * 12)
    if days >= 60 and days % 30 == 0:
        return tr("за {n} мес.", n=days // 30)
    return tr("за {n} дн.", n=days) if days != 1 else tr("за 1 день")


# --- Быстрая правка чисел --------------------------------------------------------


def numeric_slots(rule, namer):
    """Числа правила, которые можно поменять без конструктора: путь, подпись, значение, единица"""
    kind = namer.value_type(rule.metric_id) if rule.metric_id else "number"
    subject = namer.metric_name(rule.metric_id) if rule.metric_id else tr("значение")
    if main_params := namer.params_text(rule.metric_params):
        subject = f"{subject} ({main_params})"
    unit = UNITS.get(kind, "")
    slots = []

    def is_number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool)

    if is_number(rule.threshold_default):
        slots.append({"path": "threshold_default", "label": tr("Порог"), "value": rule.threshold_default, "unit": unit})
    for i, case in enumerate(rule.threshold_cases or []):
        if is_number(case.get("value")):
            slots.append({"path": f"threshold_cases.{i}.value",
                          "label": tr("Порог, если {when}", when=namer.condition(case.get("when"))),
                          "value": case["value"], "unit": unit})

    def walk(node, path, result):
        if not isinstance(node, dict):
            return
        for key in ("all", "any"):
            for j, child in enumerate(node.get(key, [])):
                walk(child, f"{path}.{key}.{j}", result)
        if "not" in node:
            walk(node["not"], f"{path}.not", result)
        if is_number(node.get("value")) and node.get("op") in ("gt", "gte", "lt", "lte", "eq", "ne"):
            code = node.get("metric") or node.get("fact")
            params = namer.params_text(node.get("params"))
            what = lcfirst(namer.metric_name(code)) + (f" ({params})" if params else "") if code else lcfirst(subject)
            leaf_unit = UNITS.get(namer.value_type(code), "") if code else unit
            label = tr("{result}, если {when}", result=RESULTS.get(result, result),
                       when=f"{what} {OPS[node['op']]}")
            slots.append({"path": f"{path}.value", "label": label, "value": node["value"], "unit": leaf_unit})

    for i, outcome in enumerate(rule.outcomes or []):
        walk(outcome.get("when"), f"outcomes.{i}.when", outcome.get("result"))
    for name, value in (rule.metric_params or {}).items():
        if is_number(value) and name != "tolerance_days":
            slots.append({"path": f"metric_params.{name}", "label": PARAMS.get(name, {}).get("label", name),
                          "value": value, "unit": ""})
    return slots


def set_path(rule, path, value):
    """Записать число по пути из numeric_slots. Неверный путь — KeyError/IndexError"""
    field, *rest = path.split(".")
    if field not in ("threshold_default", "threshold_cases", "outcomes", "metric_params"):
        raise KeyError(field)
    if not rest:
        setattr(rule, field, value)
        return
    container = getattr(rule, field)
    for part in rest[:-1]:
        container = container[int(part)] if isinstance(container, list) else container[part]
    last = rest[-1]
    key = int(last) if isinstance(container, list) else last
    current = container[key]
    if not isinstance(current, (int, float)) or isinstance(current, bool):
        raise KeyError(path)
    container[key] = value


def catalog_labels():
    """Подписи для конструктора условий на странице"""
    return {"ops": OPS, "simple_ops": SIMPLE_OPS, "params": PARAMS, "values": VALUES, "units": UNITS,
            "results": RESULTS}
