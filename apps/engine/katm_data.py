"""Разбор договоров КАТМ. Логика перенесена из tuyona-msfs (core/stop_factors.py, core/lead_checks.py) без изменений,
только константы стали параметрами версии правил."""
import datetime

DATE_KEYS = ("contract_date", "date", "application_date")


def parse_date(val):
    if not val:
        return None
    text = str(val)[:10].strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def filter_by_days(items, days, ref_date, date_keys=DATE_KEYS):
    """Записи за последние days дней. Записи без даты остаются (как в msfs)"""
    cutoff = ref_date - datetime.timedelta(days=days)
    result = []
    for item in items:
        item_date = None
        for key in date_keys:
            if key in item and item[key]:
                item_date = parse_date(item[key])
                if item_date:
                    break
        if not item_date or item_date >= cutoff:
            result.append(item)
    return result


def num(value):
    return float(value or 0)


def days_of(record):
    return int(record.get("days", 0) or 0)


class RetailRule:
    """Что считается розничным договором"""

    def __init__(self, retailers=(), contract_types=("ретейлер",), max_amount=1_000_000, zero_rate=True):
        self.retailers = set(retailers)
        self.contract_types = {t.lower() for t in contract_types}
        self.max_amount = max_amount
        self.zero_rate = zero_rate

    def __call__(self, c):
        is_type = str(c.get("contract_type") or "").lower() in self.contract_types
        is_zero = self.zero_rate and num(c.get("interest_rate")) == 0
        is_known = str(c.get("creditor")) in self.retailers
        amount = num(c.get("contract_amount"))
        return (is_type or is_zero or is_known) and 0 < amount <= self.max_amount


def is_open(c):
    status = str(c.get("status") or "").lower()
    if "закрыт" in status:
        return False
    if "открыт" in status:
        return True
    return num(c.get("total_debt_balance")) > 0


def is_recently_updated(c, days, ref_date):
    if "application_as_of" in c and c["application_as_of"]:
        dt = parse_date(c["application_as_of"])
        if dt:
            return (ref_date - dt).days <= days
    return True


def unified_contracts(katm):
    """Договоры из действующих и раздела 7, по номеру договора"""
    contracts = {str(c.get("contract_number")): c for c in ((katm.get("active_contracts") or {}).get("contracts") or [])}
    for c in (katm.get("loan_agreements") or {}).get("contracts") or []:
        cid = str(c.get("contract_number"))
        contracts[cid] = {**c, **contracts.get(cid, {})}
    return list(contracts.values())


def court_or_notary(c):
    return (
        num(c.get("court_principal_debt")) + num(c.get("closed_court_principal_debt"))
        + num(c.get("notarized_principal_debt")) + num(c.get("closed_notarized_principal_debt"))
    )


def overdue_key(kind):
    return "overdue_interest_payments" if kind == "interest" else "overdue_principal_payments"


def closed_off_balance_key(kind):
    return "closed_off_balance_interest_debt" if kind == "interest" else "closed_off_balance_principal_debt"


def is_repaid(contracts, kind, threshold, ref_date, period_days=730, recent_days=180):
    """Все договоры с просрочкой > threshold погашены и не обновлялись recent_days дней (I-6, I-7)"""
    key = overdue_key(kind)
    bad = [
        c for c in contracts
        if any(int(r.get("days", 0)) > threshold for r in filter_by_days(c.get(key) or [], period_days, ref_date))
    ]
    return bool(bad and all(
        num(c.get(closed_off_balance_key(kind))) == 0 and not is_recently_updated(c, recent_days, ref_date)
        for c in bad
    ))


def current_overdue_days(contracts, ref_date, tolerance_days=3):
    """S-2: текущая непрерывная просрочка, по цепочке последних записей"""
    result = 0
    for c in contracts:
        for payments in (c.get("overdue_principal_payments") or [], c.get("overdue_interest_payments") or []):
            for p in reversed(payments):
                days = int(p.get("days", 0) or 0)
                start = parse_date(p.get("start_date"))
                updated = parse_date(p.get("updated"))
                if (start and updated and ref_date and start + datetime.timedelta(days=days) == updated
                        and abs((ref_date - updated).days) <= tolerance_days):
                    result = max(result, days)
                else:
                    break
    return result


def off_balance(contracts, ref_date, period_days=730):
    """S-4: (сумма внебалансовой задолженности, есть ли суд/нотариус по тем же договорам)"""
    cutoff = ref_date - datetime.timedelta(days=period_days)
    total, has_court = 0, False
    for c in contracts:
        closed_date = parse_date(c.get("actual_closed_date"))
        if closed_date and cutoff <= closed_date <= ref_date:
            closed = num(c.get("closed_off_balance_principal_debt")) + num(c.get("closed_off_balance_interest_debt"))
            total += closed
            if closed > 0 and court_or_notary(c) > 0:
                has_court = True
        for amount_field, date_field in (
            ("off_balance_principal_debt", "off_balance_principal_debt_as_of"),
            ("off_balance_interest_debt", "off_balance_interest_debt_as_of"),
        ):
            amount = num(c.get(amount_field))
            amount_date = parse_date(c.get(date_field))
            if amount > 0 and amount_date and cutoff <= amount_date <= ref_date:
                total += amount
                if court_or_notary(c) > 0:
                    has_court = True
    return total, has_court


def completeness(katm, contract_codes_fail=False):
    """Полнота разделов отчёта (как incomplete_codes в msfs):
    (реестр запрета распознан, договоры полные, платёж известен, заявки полные)"""
    failed = {str(w).split(":")[0] for w in katm.get("warnings") or []}
    overview = katm.get("general_overview_open_and_closed") or {}
    total_contracts = overview.get("total_contracts")
    total_applications = overview.get("total_applications")

    ban_known = (katm.get("credit_ban_registry") or {}).get("in_registry") in ("Yes", "No")

    sections = [katm.get("active_contracts"), katm.get("loan_agreements")]
    parsed = [(section or {}).get("contracts") for section in sections]
    contracts_complete = bool(
        None not in parsed
        and not failed & {"active_contracts", "loan_agreements"}
        and (len(parsed[1]) >= total_contracts if total_contracts is not None else any(parsed))
    )

    pay = overview.get("average_monthly_payment")
    if pay is None:
        pay = ((katm.get("active_contracts") or {}).get("total") or {}).get("monthly_payment")
    payment_known = bool(overview) and pay is not None

    applications = katm.get("applications_without_contracts")
    applications_complete = not (
        applications is None
        or "applications_without_contracts" in failed
        or (not applications and (total_applications is None or total_applications > (total_contracts or 0)))
    )
    return ban_known, contracts_complete, payment_known, applications_complete
