"""Дерево условий: общее для исходов правил, порогов, проверок данных, исключений и вердиктов.

Узлы: {"all": [...]}, {"any": [...]}, {"not": {...}}.
Лист: {"metric": "katm.max_overdue_days", "params": {...}, "op": "gt", "value": 120}
      "fact" — синоним "metric"; лист без metric сравнивает основное значение правила.
value: число/строка/список, {"param": "BRV_AMOUNT", "mul": 3} или {"ref": "threshold"}.
"""
import operator

from .registry import Missing

NO_VALUE = object()  # у правила нет основного значения (метрика не посчиталась)


def _in(a, b):
    return a in (b or [])


def _contains(a, b):
    return b in a if a is not None else False


def _starts_with(a, b):
    if a is None:
        return False
    prefixes = b if isinstance(b, (list, tuple)) else [b]
    return str(a).upper().startswith(tuple(str(p).upper() for p in prefixes))


def _between(a, b):
    return a is not None and b[0] <= a <= b[1]


OPS = {
    "eq": operator.eq,
    "ne": operator.ne,
    "gt": lambda a, b: a is not None and a > b,
    "gte": lambda a, b: a is not None and a >= b,
    "lt": lambda a, b: a is not None and a < b,
    "lte": lambda a, b: a is not None and a <= b,
    "in": _in,
    "not_in": lambda a, b: not _in(a, b),
    "contains": _contains,
    "starts_with": _starts_with,
    "between": _between,
    "is_null": lambda a, b: a is None,
    "is_not_null": lambda a, b: a is not None,
    "is_empty": lambda a, b: not a,
    "not_empty": lambda a, b: bool(a),
    # Для списков
    "intersects": lambda a, b: bool(set(a or []) & set(b or [])),
    "not_intersects": lambda a, b: not set(a or []) & set(b or []),
    "subset_of": lambda a, b: set(a or []) <= set(b or []),
    "not_subset_of": lambda a, b: not set(a or []) <= set(b or []),
}


class Scope:
    """Что нужно условию: доступ к метрикам и параметрам, основное значение и порог правила"""

    def __init__(self, ctx, value=NO_VALUE, threshold=None, rule_code=None):
        self.ctx, self.value, self.threshold, self.rule_code = ctx, value, threshold, rule_code

    def resolve(self, value):
        if isinstance(value, dict):
            if "ref" in value:
                base = self.threshold if value["ref"] == "threshold" else self.value
            elif "param" in value:
                base = self.ctx.param(value["param"])
            else:
                return value
            if "mul" in value:
                base = base * value["mul"]
            return base
        return value


def leaf_value(node, scope):
    code = node.get("metric") or node.get("fact")
    if code is None:
        if scope.value is NO_VALUE:
            raise Missing()
        return scope.value
    params = dict(node.get("params") or {})
    if params.pop("exclude_self", False) and scope.rule_code:
        params["exclude"] = [*params.get("exclude", []), scope.rule_code]
    return scope.ctx.metric(code, **params)


def check(node, scope):
    """True/False. Бросает Missing, если для листа нет данных"""
    if not node:
        return True
    if "all" in node:
        return all(check(child, scope) for child in node["all"])
    if "any" in node:
        return any(check(child, scope) for child in node["any"])
    if "not" in node:
        return not check(node["not"], scope)
    op = OPS[node.get("op", "eq")]
    return bool(op(leaf_value(node, scope), scope.resolve(node.get("value"))))


def check_or_false(node, scope):
    """Для исключений, проверок данных и вердиктов: нет данных — условие не выполнено"""
    try:
        return check(node, scope)
    except Missing:
        return False


def metrics_in(node):
    """Коды метрик, на которые ссылается условие"""
    if not node:
        return set()
    if isinstance(node, list):
        return set().union(*(metrics_in(n) for n in node)) if node else set()
    found = set()
    for key in ("all", "any"):
        if key in node:
            found |= metrics_in(node[key])
    if "not" in node:
        found |= metrics_in(node["not"])
    code = node.get("metric") or node.get("fact")
    if code:
        found.add(code)
    return found
