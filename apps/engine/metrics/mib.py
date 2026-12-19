"""Метрики ответов mib-checker."""
from .. import katm_data as k
from ..registry import Missing, metric
from .common import PERIOD, n

DEBT = ("mib_debt",)


def categories(ctx):
    debt = ctx.mib_data("mib_debt")
    return debt.get("amounts_by_category") if isinstance(debt, dict) else None


@metric("mib.debt_total", source="mib", value_type="money", requires=DEBT, name=n("Долг в МИБ", "MIBdagi qarz"))
def debt_total(ctx):
    debt = ctx.mib_data("mib_debt")
    items = categories(ctx)
    if items:
        total = sum(float(i.get("amount") or 0) for i in items)
        return total or float(debt.get("total_amount", 0) or 0)
    return float(debt.get("total_amount", 0) if isinstance(debt, dict) else (debt or 0))


@metric("mib.debt_has_categories", source="mib", value_type="bool", requires=DEBT,
        name=n("Долг в МИБ разбит по видам", "MIBdagi qarz turlarga ajratilgan"))
def debt_has_categories(ctx):
    return bool(categories(ctx))


@metric("mib.debt_complete", source="mib", value_type="bool", requires=DEBT,
        name=n("Суммы долга в МИБ известны", "MIBdagi qarz summalari ma'lum"))
def debt_complete(ctx):
    return all(i.get("amount") is not None for i in categories(ctx) or [])


@metric("mib.debt_by_group", source="mib", value_type="money", requires=DEBT,
        name=n("Долг в МИБ по виду", "MIBdagi qarz turi bo'yicha"),
        params={"group": {"type": "string", "enum": ["court", "tax", "admin", "other"],
                          "title": "Группа из справочника mib_debt_categories"},
                "dictionary": {"type": "string", "title": "Справочник"}})
def debt_by_group(ctx, group, dictionary="mib_debt_categories"):
    mapping = ctx.dictionary(dictionary)
    return sum(
        float(i.get("amount") or 0)
        for i in categories(ctx) or []
        if mapping.attr(i.get("name", ""), "group", "other") == group
    )


@metric("mib.has_fly_limit", source="mib", value_type="bool", requires=("mib_fly_limit",),
        name=n("Запрет на выезд за границу", "Chet elga chiqish taqiqi"))
def has_fly_limit(ctx):
    value = ctx.mib_data("mib_fly_limit").get("has_limit")
    if not isinstance(value, bool):
        raise Missing("mib_skipped_failed")
    return value


@metric("mib.enforcement_count", source="mib", value_type="number", requires=("mib_loan_history",),
        name=n("Исполнительные производства", "Ijro ishlari"), params={"period_days": PERIOD})
def enforcement_count(ctx, period_days=365):
    history = ctx.mib_data("mib_loan_history")
    if isinstance(history.get("data"), list):
        return len(k.filter_by_days(history["data"], period_days, ctx.ref_date, ("date",)))
    # Без дат период не проверить, решение МИБ берётся как есть
    return 1 if history.get("has_history") else 0
