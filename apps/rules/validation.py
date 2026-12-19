"""Проверка версии правил перед публикацией и проверка отдельных условий из редактора."""
from apps.common.choices import MIB_SOURCES, CheckMode, FactorResult

from .models import MetricDefinition, Rule, RuleException, SourcePolicy, VerdictPolicy
from apps.common.ui import tr

LEAF_KEYS = {"metric", "fact", "params", "op", "value"}


def ops():
    from apps.engine.conditions import OPS

    return set(OPS)


def condition_errors(node, catalog, path=None):
    """Ошибки в дереве условия. catalog — {код метрики: MetricDefinition}"""
    path = path or tr("условие")
    if node in (None, {}):
        return []
    if not isinstance(node, dict):
        return [tr("{path}: должно быть объектом", path=path)]
    errors = []
    groups = [key for key in ("all", "any", "not") if key in node]
    if groups:
        if len(groups) > 1 or len(node) > 1:
            return [tr("{path}: узел должен содержать только одно из all / any / not", path=path)]
        key = groups[0]
        if key == "not":
            return condition_errors(node["not"], catalog, tr("{path} → НЕ", path=path))
        if not isinstance(node[key], list):
            return [tr("{path}: {key} должен быть списком", path=path, key=key)]
        for i, child in enumerate(node[key], start=1):
            errors += condition_errors(child, catalog, f"{path} → {tr('И') if key == 'all' else tr('ИЛИ')} #{i}")
        return errors
    unknown = set(node) - LEAF_KEYS
    if unknown:
        errors.append(tr("{path}: неизвестные поля {items}", path=path, items=', '.join(sorted(unknown))))
    if node.get("op", "eq") not in ops():
        errors.append(tr("{path}: неизвестная операция {value}", path=path, value=node.get('op')))
    code = node.get("metric") or node.get("fact")
    if code:
        errors += metric_errors(code, node.get("params") or {}, catalog, path)
    elif node.get("params"):
        errors.append(tr("{path}: параметры без метрики", path=path))
    return errors


def metric_errors(code, params, catalog, path):
    metric = catalog.get(code)
    if metric is None:
        return [tr("{path}: нет метрики {code}", path=path, code=code)]
    errors = []
    if metric.is_deprecated:
        errors.append(tr("{path}: метрика {code} устарела", path=path, code=code))
    if not isinstance(params, dict):
        return errors + [tr("{path}: параметры метрики должны быть объектом", path=path)]
    allowed = set(metric.params_schema or {})
    extra = set(params) - allowed
    if extra:
        errors.append(tr("{path}: у метрики {code} нет параметров {items}", path=path, code=code, items=', '.join(sorted(extra))))
    for name, schema in (metric.params_schema or {}).items():
        if name in params and "enum" in schema and params[name] not in schema["enum"]:
            errors.append(tr("{path}: {code}.{name} = {value} не из {items}", path=path, code=code, name=name, value=params[name], items=', '.join(schema['enum'])))
    return errors


def metrics_of(rule):
    from apps.engine.conditions import metrics_in

    codes = {rule.metric_id} if rule.metric_id else set()
    for outcome in rule.outcomes or []:
        codes |= metrics_in(outcome.get("when"))
    for case in rule.threshold_cases or []:
        codes |= metrics_in(case.get("when"))
    return codes


def rule_errors(rule, catalog):
    errors = []
    name = tr("Правило {code}", code=rule.code)
    if rule.metric_id:
        errors += metric_errors(rule.metric_id, rule.metric_params or {}, catalog, name)
    results = {FactorResult.PASS, FactorResult.REJECT, FactorResult.MANUAL}
    for i, outcome in enumerate(rule.outcomes or [], start=1):
        if outcome.get("result") not in results:
            errors.append(tr("{name}, исход #{i}: результат должен быть pass, reject или manual", name=name, i=i))
        errors += condition_errors(outcome.get("when"), catalog, tr("{name}, исход #{i}", name=name, i=i))
    for i, case in enumerate(rule.threshold_cases or [], start=1):
        errors += condition_errors(case.get("when"), catalog, tr("{name}, порог #{i}", name=name, i=i))
    for i, guard in enumerate(rule.guards or [], start=1):
        errors += condition_errors(guard.get("when"), catalog, tr("{name}, проверка данных #{i}", name=name, i=i))
    if not rule.metric_id and not rule.outcomes:
        errors.append(tr("{name}: нужна метрика или хотя бы один исход", name=name))
    for code in metrics_of(rule):
        if code.startswith("results."):
            errors.append(tr("{name}: метрики results.* доступны только в исключениях и вердиктах", name=name))
    return errors


def version_errors(version):
    """Всё, что мешает опубликовать версию. Пустой список — можно публиковать"""
    catalog = {m.code: m for m in MetricDefinition.objects.all()}
    errors = []
    rules = list(Rule.objects.filter(version=version))
    enabled_rules = [r for r in rules if r.is_enabled]
    policies = {p.source: p for p in SourcePolicy.objects.filter(version=version)}
    enabled_mib = {s for s in MIB_SOURCES if s in policies and policies[s].is_enabled}

    for rule in enabled_rules:
        errors += rule_errors(rule, catalog)
        for code in metrics_of(rule):
            metric = catalog.get(code)
            for source in (metric.required_sources if metric else []):
                if source in MIB_SOURCES and source not in enabled_mib:
                    errors.append(tr("Правило {code} использует {source}, а этот запрос МИБ выключен", code=rule.code, source=source))

    codes = {r.code for r in rules}
    for exception in RuleException.objects.filter(version=version, is_enabled=True):
        name = tr("Исключение {code}", code=exception.code)
        errors += condition_errors(exception.condition, catalog, name)
        missing = set((exception.target or {}).get("rule_codes") or []) - codes
        if missing:
            errors.append(tr("{name}: нет правил {items}", name=name, items=', '.join(sorted(missing))))
        if not (exception.target or {}).get("rule_codes") and not (exception.target or {}).get("levels"):
            errors.append(tr("{name}: укажите правила или уровни, к которым оно применяется", name=name))

    verdicts = list(VerdictPolicy.objects.filter(version=version, is_enabled=True))
    for verdict in verdicts:
        errors += condition_errors(verdict.condition, catalog, tr("Вердикт {api_code}", api_code=verdict.api_code))
    if enabled_rules and not verdicts:
        errors.append(tr("Есть правила, но нет ни одного вердикта"))
    if enabled_rules and verdicts and verdicts[-1].condition not in ({}, None):
        errors.append(tr("Последний вердикт должен быть без условия, иначе часть проверок останется без вердикта"))

    if CheckMode.MIB_ONLY in version.organization.check_modes and not enabled_mib:
        errors.append(tr("У организации включён режим «Только МИБ», но все запросы МИБ выключены"))
    return errors
