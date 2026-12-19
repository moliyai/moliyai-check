"""Метрики отчёта КАТМ."""
from .. import katm_data as k
from ..registry import Missing, metric
from .common import CONTRACT_FILTER, KIND, PERIOD, n

KATM = ("katm",)


@metric("katm.in_ban_registry", source="katm", value_type="bool", requires=KATM,
        name=n("Клиент в реестре запрета на кредит", "Mijoz kredit taqiqi reestrida"))
def in_ban_registry(ctx):
    return (ctx.require_katm().get("credit_ban_registry") or {}).get("in_registry", "No") == "Yes"


@metric("katm.ban_registry_known", source="katm", value_type="bool", requires=KATM,
        name=n("Раздел реестра запрета прочитан", "Kredit taqiqi reestri bo'limi o'qildi"))
def ban_registry_known(ctx):
    return ctx.completeness()[0]


@metric("katm.contracts_complete", source="katm", value_type="bool", requires=KATM,
        name=n("Все договоры в отчёте прочитаны", "Hisobotdagi barcha shartnomalar o'qildi"))
def contracts_complete(ctx):
    return ctx.completeness()[1]


@metric("katm.monthly_payment_known", source="katm", value_type="bool", requires=KATM,
        name=n("Ежемесячный платёж в отчёте есть", "Hisobotda oylik to'lov bor"))
def monthly_payment_known(ctx):
    return ctx.completeness()[2]


@metric("katm.applications_complete", source="katm", value_type="bool", requires=KATM,
        name=n("Раздел заявок прочитан", "Arizalar bo'limi o'qildi"))
def applications_complete(ctx):
    return ctx.completeness()[3]


@metric("katm.current_overdue_days", source="katm", value_type="days", requires=KATM,
        name=n("Текущая просрочка", "Joriy muddati o'tgan qarz"),
        params={"contract_filter": CONTRACT_FILTER, "tolerance_days": {"type": "integer", "title": "Допуск, дней"}})
def current_overdue_days(ctx, contract_filter="open_non_retail", tolerance_days=3):
    return k.current_overdue_days(ctx.contracts(contract_filter), ctx.ref_date, tolerance_days)


@metric("katm.court_notary_debt_sum", source="katm", value_type="money", requires=KATM,
        name=n("Долг по суду и нотариусу", "Sud va notarius orqali qarz"), params={"period_days": PERIOD})
def court_notary_debt_sum(ctx, period_days=730):
    return sum(k.court_or_notary(c) for c in ctx.contracts("all", period_days))


@metric("katm.off_balance_debt_sum", source="katm", value_type="money", requires=KATM,
        name=n("Списанный (внебалансовый) долг", "Hisobdan chiqarilgan (balansdan tashqari) qarz"), params={"period_days": PERIOD})
def off_balance_debt_sum(ctx, period_days=730):
    return k.off_balance(ctx.contracts("all"), ctx.ref_date, period_days)[0]


@metric("katm.off_balance_has_court", source="katm", value_type="bool", requires=KATM,
        name=n("Списанный долг связан с судом или нотариусом", "Hisobdan chiqarilgan qarz sud yoki notarius bilan bog'liq"),
        params={"period_days": PERIOD})
def off_balance_has_court(ctx, period_days=730):
    return k.off_balance(ctx.contracts("all"), ctx.ref_date, period_days)[1]


@metric("katm.open_contracts_count", source="katm", value_type="number", requires=KATM,
        name=n("Количество кредитов", "Kreditlar soni"), params={"contract_filter": CONTRACT_FILTER})
def open_contracts_count(ctx, contract_filter="open_non_retail"):
    return len(ctx.contracts(contract_filter))


@metric("katm.score_class", source="katm", value_type="string", requires=KATM,
        name=n("Скоринговый класс КАТМ", "KATM skoring sinfi"))
def score_class(ctx):
    value = str((ctx.require_katm().get("scoring_ciac") or {}).get("score_rating_class") or "")
    if not value:
        raise Missing("no_data")
    return value


@metric("katm.credit_score", source="katm", value_type="number", requires=KATM,
        name=n("Скоринговый балл КАТМ", "KATM skoring bali"))
def credit_score(ctx):
    value = (ctx.require_katm().get("scoring_ciac") or {}).get("credit_score")
    if value is None:
        raise Missing("no_data")
    return value


@metric("katm.has_overdue", source="katm", value_type="bool", requires=KATM,
        name=n("Были просрочки", "Muddati o'tgan to'lovlar bo'lgan"), params={"contract_filter": CONTRACT_FILTER, "kind": KIND})
def has_overdue(ctx, contract_filter="non_retail", kind="principal"):
    key = k.overdue_key(kind)
    return any(any(k.days_of(r) > 0 for r in (c.get(key) or [])) for c in ctx.contracts(contract_filter))


@metric("katm.max_overdue_days", source="katm", value_type="days", requires=KATM,
        name=n("Самая длинная просрочка", "Eng uzoq muddati o'tgan qarz"),
        params={"kind": KIND, "period_days": PERIOD, "contract_filter": CONTRACT_FILTER})
def max_overdue_days(ctx, kind="principal", period_days=730, contract_filter="non_retail"):
    key = k.overdue_key(kind)
    values = [
        int(r.get("days", 0))
        for c in ctx.contracts(contract_filter, period_days)
        for r in k.filter_by_days(c.get(key) or [], period_days, ctx.ref_date)
    ]
    return max(values) if values else 0


@metric("katm.overdue_repaid_before", source="katm", value_type="bool", requires=KATM,
        name=n("Просрочка давно погашена", "Muddati o'tgan qarz ancha oldin to'langan"),
        params={"kind": KIND, "threshold_days": {"type": "integer", "title": "Просрочка больше, дней"},
                "recent_days": {"type": "integer", "title": "Без обновлений, дней"}, "period_days": PERIOD,
                "contract_filter": CONTRACT_FILTER})
def overdue_repaid_before(ctx, kind="principal", threshold_days=120, recent_days=180, period_days=730,
                          contract_filter="non_retail"):
    return k.is_repaid(ctx.contracts(contract_filter, period_days), kind, threshold_days, ctx.ref_date, period_days,
                       recent_days)


@metric("katm.avg_monthly_payment", source="katm", value_type="money", requires=KATM,
        name=n("Ежемесячный платёж по всем кредитам", "Barcha kreditlar bo'yicha oylik to'lov"))
def avg_monthly_payment(ctx):
    katm = ctx.require_katm()
    overview = katm.get("general_overview_open_and_closed") or {}
    total = ((katm.get("active_contracts") or {}).get("total") or {}).get("monthly_payment")
    return float(overview.get("average_monthly_payment") or total or 0)


@metric("katm.open_has_credit_type", source="katm", value_type="bool", requires=KATM,
        name=n("Есть открытый кредит вида из списка", "Ro'yxatdagi turdagi ochiq kredit bor"),
        params={"dictionary": {"type": "string", "title": "Справочник"}})
def open_has_credit_type(ctx, dictionary="secured_credit_types"):
    words = [w.lower() for w in ctx.dictionary(dictionary).values]
    types = [str(c.get("credit_type") or c.get("contract_type") or "").lower() for c in ctx.contracts("open")]
    return any(word in t for t in types for word in words)


@metric("katm.all_open_retail", source="katm", value_type="bool", requires=KATM,
        name=n("Все открытые кредиты — рассрочки", "Barcha ochiq kreditlar — muddatli to'lov"))
def all_open_retail(ctx):
    opened = ctx.contracts("open")
    is_retail = ctx.retail_rule()
    return bool(opened) and all(is_retail(c) for c in opened)


@metric("katm.app_creditors_count", source="katm", value_type="number", requires=KATM,
        name=n("Кредиторов, куда подавались заявки без договора", "Shartnomasiz arizalar berilgan kreditorlar soni"),
        params={"days": PERIOD})
def app_creditors_count(ctx, days=30):
    apps = ctx.require_katm().get("applications_without_contracts")
    if apps is None:
        raise Missing("no_data")
    recent = k.filter_by_days(apps, days, ctx.ref_date, ("application_date", "date"))
    return len({item["creditor"] for item in recent if item.get("creditor")})


@metric("katm.report_age_days", source="katm", value_type="days", requires=KATM,
        name=n("Возраст отчёта КАТМ", "KATM hisobotining yoshi"))
def report_age_days(ctx):
    date = k.parse_date((ctx.require_katm().get("report_metadata") or {}).get("report_date"))
    if date is None:
        raise Missing("no_data")
    return (ctx.today - date).days


@metric("katm.field", source="katm", value_type="string", requires=KATM,
        name=n("Поле отчёта КАТМ", "KATM hisoboti maydoni"), params={"path": {"type": "string", "title": "Путь, через точку"}})
def field(ctx, path):
    value = ctx.require_katm()
    for part in str(path).split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise Missing("no_data")
    if value is None:
        raise Missing("no_data")
    return value
