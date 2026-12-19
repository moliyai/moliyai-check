"""Результаты уже посчитанных правил: для исключений вроде I-8b, C-1 и для вердиктов."""
from ..registry import metric
from .common import n

FILTERS = {
    "codes": {"type": "array", "title": "Только эти правила"},
    "levels": {"type": "array", "title": "Только эти уровни"},
    "tags": {"type": "array", "title": "Только правила с тегом"},
    "exclude": {"type": "array", "title": "Кроме правил"},
    "exclude_self": {"type": "boolean", "title": "Кроме текущего правила"},
}


def matching(ctx, codes=None, levels=None, tags=None, exclude=None):
    for code, state in ctx.results.items():
        if codes and code not in codes:
            continue
        if levels and state.level not in levels:
            continue
        if tags and not set(tags) & set(state.tags):
            continue
        if exclude and code in exclude:
            continue
        yield state


@metric("results.has_reject", source="results", value_type="bool", name=n("Есть отказ по факторам", "Omillar bo'yicha rad etish bor"),
        params=FILTERS)
def has_reject(ctx, **filters):
    return any(s.result == "reject" for s in matching(ctx, **filters))


@metric("results.has_result", source="results", value_type="bool", name=n("Есть факторы с результатом", "Shu natijali omillar bor"),
        params={"result": {"type": "string"}, **FILTERS})
def has_result(ctx, result, **filters):
    return any(s.result == result for s in matching(ctx, **filters))


@metric("results.rejected_codes", source="results", value_type="list", name=n("Факторы с отказом", "Rad etilgan omillar"),
        params=FILTERS)
def rejected_codes(ctx, **filters):
    return [s.code for s in matching(ctx, **filters) if s.result == "reject"]


@metric("results.exception_codes", source="results", value_type="list",
        name=n("Применённые исключения", "Qo'llangan istisnolar"), params=FILTERS)
def exception_codes(ctx, **filters):
    return sorted({s.exception_code for s in matching(ctx, **filters) if s.result == "exception" and s.exception_code})
