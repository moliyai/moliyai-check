"""Своя кредитная история: договоры с кредиторами из справочника own_creditors (Ecofin)."""
from .. import katm_data as k
from ..registry import metric
from .common import PERIOD, n

KATM = ("katm",)


def own(ctx):
    return ctx.contracts("own")


def clean_closed(ctx):
    return [
        c for c in own(ctx)
        if not k.is_open(c) and not any(k.days_of(r) > 0 for r in (c.get("overdue_principal_payments") or []))
    ]


@metric("own.closed_clean_count", source="own_history", value_type="number", requires=KATM,
        name=n("Наших кредитов закрыто без просрочек", "Muddatini o'tkazmay yopilgan bizning kreditlar"))
def closed_clean_count(ctx):
    return len(clean_closed(ctx))


@metric("own.open_debt", source="own_history", value_type="money", requires=KATM,
        name=n("Долг по нашим открытым кредитам", "Bizning ochiq kreditlar bo'yicha qarz"))
def open_debt(ctx):
    return sum(k.num(c.get("total_debt_balance")) for c in own(ctx) if k.is_open(c))


@metric("own.had_overdue", source="own_history", value_type="bool", requires=KATM,
        name=n("Были просрочки по нашим кредитам", "Bizning kreditlar bo'yicha muddati o'tgan to'lovlar bo'lgan"),
        params={"days": {"type": "integer", "title": "Просрочка больше, дней"}, "period_days": PERIOD})
def had_overdue(ctx, days=30, period_days=365):
    return any(
        any(int(r.get("days", 0)) > days
            for r in k.filter_by_days(c.get("overdue_principal_payments") or [], period_days, ctx.ref_date))
        for c in own(ctx)
    )


@metric("own.is_exemplary", source="own_history", value_type="bool", requires=KATM,
        name=n("Образцовый постоянный клиент", "Namunali doimiy mijoz"),
        params={"min_closed_clean": {"type": "integer"}, "overdue_days": {"type": "integer"}, "period_days": PERIOD})
def is_exemplary(ctx, min_closed_clean=2, overdue_days=30, period_days=365):
    return (
        ctx.metric("own.closed_clean_count") >= min_closed_clean
        and ctx.metric("own.open_debt") <= 0
        and not ctx.metric("own.had_overdue", days=overdue_days, period_days=period_days)
    )
