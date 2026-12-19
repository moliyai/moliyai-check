import os
import datetime
import json
import logging
import re
import time
from decimal import Decimal
import requests
from dotenv import load_dotenv
from .log import PERSONAL_DATA
from .translations import TRANSLATIONS

load_dotenv()


class MibFailure:
    """Stands for a MIB answer that was not received, `reason` is a key in TRANSLATIONS"""
    def __init__(self, reason="no_data"):
        self.reason = reason


_MISSING = MibFailure()
MIB_URL = os.getenv('MIB_URL')
KATM_URL = os.getenv('KATM_URL')
KATM_LOAD_URL = os.getenv('KATM_LOAD_URL')
API_KEY = os.getenv('API_KEY')
BRV_AMOUNT = int(os.getenv('BRV_AMOUNT', 440_000))
KATM_TIMEOUT = 60
# Загрузчик отвечает 400 «...подключена услуга Freeze... (05555)», отдельного кода у него нет. Остальные слова на случай другого языка
FREEZE_WORDS = re.compile("freeze|frozen|muzlat|музлат|заморо", re.IGNORECASE)

logger = logging.getLogger(__name__)

MIB_TIMEOUT = 10
MIB_LOG_LIMIT = 2000
AMOUNT_KEYS = re.compile("amount|sum|debt|balance|total", re.IGNORECASE)


def readable_amounts(data, key=""):
    """Write the amounts of a MIB answer as 2_400_000: the log mask hides any 7 digits in a row, the amounts too"""
    if isinstance(data, dict):
        return {k: readable_amounts(v, str(k)) for k, v in data.items()}
    if isinstance(data, list):
        return [readable_amounts(v, key) for v in data]
    # Только поля с суммами: ПИНФЛ, телефон или номер документа числом маска должна скрыть
    if isinstance(data, (int, float)) and not isinstance(data, bool) and AMOUNT_KEYS.search(key):
        return f"{data:_}"
    return data


def mib_body(response):
    """The MIB answer for the log, cut to MIB_LOG_LIMIT characters"""
    try:
        text = json.dumps(readable_amounts(response.json()), ensure_ascii=False)
    except ValueError:
        text = response.text
    return text[:MIB_LOG_LIMIT] + ("…" if len(text) > MIB_LOG_LIMIT else "")


def send_request(url):
    # ПИНФЛ в URL и ответе скрывает маска логов (core/log.py)
    logger.info("MIB request: GET %s timeout=%ss", url, MIB_TIMEOUT)
    started = time.monotonic()
    try:
        r = requests.get(url, timeout=MIB_TIMEOUT)
        ms = round((time.monotonic() - started) * 1000)
        logger.info("MIB response: %s %s in %s ms: %s", r.status_code, url, ms, mib_body(r))
        r.raise_for_status()
        return r.json()
    except requests.exceptions.RequestException as e:
        # Timeout первым: ConnectTimeout наследует и его, и ConnectionError
        if isinstance(e, requests.exceptions.Timeout):
            reason = "mib_skipped_timeout"
        elif isinstance(e, requests.exceptions.ConnectionError):
            reason = "mib_skipped_offline"
        else:
            reason = "mib_skipped_failed"
        ms = round((time.monotonic() - started) * 1000)
        error = type(e).__name__ + (f" {e.response.status_code}" if e.response is not None else "")
        logger.error("MIB request failed: %s %s in %s ms: %s", error, url, ms, e)
        return MibFailure(reason)


def check_fly_status(pinfl):
    return send_request(f"{MIB_URL}/check_fly_limit/{pinfl}")


def check_bad_history(pinfl):
    return send_request(f"{MIB_URL}/check_loan_history/{pinfl}")


def check_debt(pinfl):
    return send_request(f"{MIB_URL}/check_debt/{pinfl}")


def get_katm_data(katm_file):
    katm_file.seek(0)
    files = {"file": (katm_file.name, katm_file.read(), getattr(katm_file, "content_type", "application/pdf"))}
    katm_file.seek(0)
    r = requests.post(f"{KATM_URL}/extract-universal", files=files, timeout=15)
    r.raise_for_status()
    return r.json()


class KatmFrozen(requests.exceptions.HTTPError):
    """The client has closed the credit history with the Freeze service"""


def loader_detail(response):
    try:
        return response.json()["detail"]
    except (ValueError, TypeError, KeyError):
        return None


def is_katm_frozen(detail):
    if isinstance(detail, dict):
        # Только поля с текстом ошибки: в input и других бывают данные клиента, слово может быть в адресе
        keys = ("code", "type", "msg", "message", "error", "detail", "reason")
        return any(is_katm_frozen(detail.get(key)) for key in keys)
    return isinstance(detail, str) and bool(FREEZE_WORDS.search(detail))


def loader_error_fields(detail):
    """Return loc, type and msg of the loader validation errors, or the start of any other detail, as masked text"""
    if detail is None:
        return ""
    # input не берём: в нём персональные данные
    if not isinstance(detail, list):
        if isinstance(detail, dict):
            detail = {key: value for key, value in detail.items() if key != "input"}
        # Маска не скрывает ФИО и адрес, поэтому только начало. Режем после маски, иначе обрезанный номер она не узнает
        return PERSONAL_DATA.sub("***", repr(detail))[:200]
    fields = [{key: item.get(key) for key in ("loc", "type", "msg")} for item in detail if isinstance(item, dict)]
    return PERSONAL_DATA.sub("***", str(fields))


def load_katm_report(pinfl, doc_series, doc_number, mrz, phone, address, amount, credit_end_date):
    """Request the report PDF from the KATM loader, raise KatmFrozen if it names Freeze. `amount` is a string in UZS"""
    r = requests.post(
        KATM_LOAD_URL,
        headers={"x-api-key": API_KEY},
        json={
            "pinfl": pinfl,
            "doc_series": doc_series,
            "doc_number": doc_number,
            # Поле загрузчика до 90 символов: ID-карта с переносами (92) получает 422
            "mrz": mrz.replace("\n", ""),
            "phone": phone,
            "address": address,
            "credit_amount_tiyins": int(Decimal(amount) * 100),
            "credit_end_date_iso": credit_end_date,
            # InfoScore. По умолчанию загрузчик берёт 188 (Universal): в нём нет реестра запрета (S-1), экстрактор отвечает 422
            "report_id": 177,
        },
        timeout=KATM_TIMEOUT,
    )
    if not r.ok:
        detail = loader_detail(r)
        logger.error("KATM loader answered %s %s", r.status_code, loader_error_fields(detail))
        if is_katm_frozen(detail):
            raise KatmFrozen("KATM Freeze", response=r)
    r.raise_for_status()
    return r.content


RETAILERS = [
    "\"KORONA\" МАСЪУЛИЯТИ ЧЕКЛАНГАН ЖАМИЯТИ КУШМА КОРХОНА МИКРОМОЛИЯ ТАШКИЛОТИ (06073)",
    "ISHONCH KREDIT SAVDO(20203)",
    "Alif Moliya(20038)",
    "\"SHAFFOF-MOLIYA\" МАСЪУЛИЯТИ ЧЕКЛАНГАН ЖАМИЯТИ МИКРОМОЛИЯ ТАШКИЛОТИ (06098)",
    "\"TEZCOIN\" МАСЪУЛИЯТИ ЧЕКЛАНГАН ЖАМИЯТ КУШМА КОРХОНА МИКРОМОЛИЯ ТАШКИЛОТИ (06096)",
    "\"UNA MOLIYA\" МАСЪУЛИЯТИ ЧЕКЛАНГАН ЖАМИЯТИ КУШМА КОРХОНАСИ МИКРОМОЛИЯ ТАШКИЛОТИ (06120)",
    "\"SHUKRAN SALES\" MCHJ (20331)",
    "\"TBC BNPL\" МЧЖ (20643)",
    "TBC FIN SERVICE МЧЖ (20002)",
]

def is_repaid_6m(contracts, overdue_key, off_balance_key, threshold, ref_date):
    bad = [c for c in contracts if any(int(r.get("days", 0)) > threshold for r in filter_by_24_months(c.get(overdue_key) or [], ref_date))]
    return bool(bad and all(float(c.get(off_balance_key) or 0) == 0 and not is_recently_updated(c, days=180, ref_date=ref_date) for c in bad))

def is_retail_contract(c):
    contract_type = str(c.get("contract_type") or "").lower()
    is_retailer = contract_type == "ретейлер"
    is_zero_rate = float(c.get("interest_rate") or 0) == 0
    contract_amount = float(c.get("contract_amount") or 0)
    is_famous_retailer = str(c.get("creditor")) in RETAILERS

    return (
        (is_retailer or is_zero_rate or is_famous_retailer)
        and 0 < contract_amount <= 1_000_000
    )


def is_contract_open(c):
    status = str(c.get("status") or "").lower()
    if "закрыт" in status:
        return False
    if "открыт" in status:
        return True
    return float(c.get("total_debt_balance", 0) or 0) > 0


def is_recently_updated(c, days=90, ref_date=None):
    if not ref_date:
        ref_date = datetime.date.today()
    if "application_as_of" in c and c["application_as_of"]:
        dt = parse_date(c["application_as_of"])
        if dt:
            return (ref_date - dt).days <= days
    return True


def parse_date(val):
    if not val:
        return None
    val_str = str(val)[:10].strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(val_str, fmt).date()
        except ValueError:
            pass
    return None


def filter_by_days(items, days=730, ref_date=None, date_keys=("contract_date", "date", "application_date")):
    """Filters items whose date is within the last `days` days."""
    if not ref_date:
        ref_date = datetime.date.today()
    cutoff_date = ref_date - datetime.timedelta(days=days)

    filtered = []
    for item in items:
        item_date = None
        for key in date_keys:
            if key in item and item[key]:
                item_date = parse_date(item[key])
                if item_date:
                    break
        if not item_date or item_date >= cutoff_date:
            filtered.append(item)
    return filtered


def filter_by_24_months(items, ref_date=None, date_keys=("contract_date", "date", "application_date")):
    """Filters contracts, payments, or applications within the last 24 months (730 days)."""
    return filter_by_days(items, days=730, ref_date=ref_date, date_keys=date_keys)


def checked_debt(debt):
    """Return the MIB debt answer, or MibFailure if the debt cannot be read from it"""
    if isinstance(debt, MibFailure):
        return debt
    if isinstance(debt, dict):
        valid = debt.get("amounts_by_category") or debt.get("total_amount") is not None
    else:
        valid = isinstance(debt, (int, float)) and not isinstance(debt, bool)
    return debt if valid else MibFailure("mib_skipped_failed")


def checked_history(history):
    """Return the MIB history answer, or MibFailure if it has neither a list of proceedings nor has_history"""
    if isinstance(history, MibFailure):
        return history
    # МИБ отвечает {"has_history": false}, список data с датами есть не всегда
    valid = isinstance(history, dict) and (
        isinstance(history.get("data"), list) or isinstance(history.get("has_history"), bool)
    )
    return history if valid else MibFailure("mib_skipped_failed")


def evaluate_debt(debt, t):
    """S-11 by the MIB debt response"""
    debt = checked_debt(debt)
    if isinstance(debt, MibFailure):
        return {"code": "S-11", "level": 1, "key": t["rule_s11_mib"], "value": t[debt.reason], "status": "skipped"}

    categories = debt.get("amounts_by_category") if isinstance(debt, dict) else None
    if categories:
        court = tax = admin = other = 0
        for i in categories:
            name = i.get("name", "")
            amount = float(i.get("amount") or 0)
            if name in ("Қарз ундириш", "Давлат божи"):
                court += amount
            elif name == "Солиқ ва бошқа мажбурий тўловларни ундириш":
                tax += amount
            elif name == "Маъмурий жарима":
                admin += amount
            else:
                other += amount
        reasons = []
        if court > 0:
            reasons.append(f"Суд: {court:,.0f} {t['sum']}")
        if tax > 1_000_000:
            reasons.append(f"Налог: {tax:,.0f} {t['sum']}")
        if admin > 3 * BRV_AMOUNT:
            reasons.append(f"Штраф: {admin:,.0f} {t['sum']}")
        if other > 3 * BRV_AMOUNT:
            reasons.append(f"Boshqa: {other:,.0f} {t['sum']}")
        total = court + tax + admin + other or float(debt.get("total_amount", 0) or 0)
        return {"code": "S-11", "level": 1, "key": t["rule_s11_mib"], "value": f"{total:,.0f} {t['sum']}" + (f" ({', '.join(reasons)})" if reasons else ""), "status": "fail" if reasons else "pass"}
    else:
        total = float(debt.get("total_amount", 0) if isinstance(debt, dict) else (debt or 0))
        return {"code": "S-11", "level": 1, "key": t["rule_s11_mib"], "value": f"{total:,.0f} {t['sum']}", "status": "fail" if total > 3 * BRV_AMOUNT else "pass"}


def evaluate_history(history_res, t, ref_date):
    """S-12 by the MIB enforcement history response"""
    history_res = checked_history(history_res)
    if isinstance(history_res, MibFailure):
        return {"code": "S-12", "level": 2, "key": t["rule_mib_history"], "value": t[history_res.reason], "status": "skipped"}
    if isinstance(history_res.get("data"), list):
        history = filter_by_days(history_res["data"], days=365, ref_date=ref_date, date_keys=("date",))
    else:
        # Без дат срок 12 месяцев не проверить, решение МИБ берётся как есть
        history = history_res["has_history"]
    val = t["rule_mib_history_has"] if history else t["rule_mib_history_none"]
    return {"code": "S-12", "level": 2, "key": t["rule_mib_history"], "value": val, "status": "fail" if history else "pass"}


def evaluate_all_languages(katm, pinfl, client_type):
    """Query MIB once and return {lang: {"results", "verdict"}} for every language"""
    debt = checked_debt(check_debt(pinfl))
    # МИБ не отдал долг: второй запрос не делаем, S-11 и S-12 пропускаем с одной причиной
    history_res = debt if isinstance(debt, MibFailure) else check_bad_history(pinfl)
    by_lang = {}
    for lang, t in TRANSLATIONS.items():
        results, verdict = evaluate_stop_factors(katm, debt, history_res, t, client_type=client_type)
        by_lang[lang] = {"results": results, "verdict": verdict}
    return by_lang


def evaluate_stop_factors(katm, debt, history_res, t, client_type="old"):
    results = []

    # Check required sections in KATM report
    for field_key, field_name in (
        ("credit_ban_registry", "Раздел 9 (Реестр запрета)"),
        ("scoring_ciac", "Раздел 2 (SCORING CIAC)"),
        ("general_overview_open_and_closed", "Раздел 4 (Общий обзор)"),
    ):
        if field_key not in katm or katm[field_key] is None:
            results.append({
                "code": "MISSING_FIELD",
                "level": 1,
                "key": t["missing_required_field"].format(field_name),
                "value": t["manual_review"],
                "status": "manual",
            })

    # Check KATM report validity (within 30 calendar days)
    report_date = parse_date(katm.get("report_metadata", {}).get("report_date"))
    if report_date and (datetime.date.today() - report_date).days > 30:
        results.append({
            "code": "REPORT_EXPIRED",
            "key": t.get("katm_report_expired", "Срок действия отчета КАТМ (> 30 дней)"),
            "value": f"{report_date.strftime('%d.%m.%Y')}",
            "status": "fail",
        })

    # 1. Unify contracts
    contracts = {str(c.get("contract_number")): c for c in (katm.get("active_contracts") or {}).get("contracts", [])}
    for c in (katm.get("loan_agreements") or {}).get("contracts", []):
        cid = str(c.get("contract_number"))
        contracts[cid] = {**c, **contracts.get(cid, {})}
    all_contracts = list(contracts.values())

    overview = katm.get("general_overview_open_and_closed") or {}
    ref_date = report_date or datetime.date.today()

    contracts_24m = filter_by_24_months(all_contracts, ref_date)
    non_retail = [c for c in all_contracts if not is_retail_contract(c)]
    non_retail_24m = filter_by_24_months(non_retail, ref_date)
    open_non_retail = [c for c in non_retail if is_contract_open(c)]

    # Ecofin internal history check (for I-8a and C-1)
    ecofin = [c for c in all_contracts if "ECOFIN" in str(c.get("creditor", "")).upper() or "20425" in str(c.get("creditor", ""))]
    ecofin_closed_clean = [c for c in ecofin if not is_contract_open(c) and not any(int(r.get("days", 0)) > 0 for r in (c.get("overdue_principal_payments") or []))]
    has_ecofin_2_closed_clean = len(ecofin_closed_clean) >= 2
    ecofin_open_debts = sum(float(c.get("total_debt_balance", 0) or 0) for c in ecofin if is_contract_open(c))
    ecofin_12m_bad = any(any(int(r.get("days", 0)) > 30 for r in filter_by_days(c.get("overdue_principal_payments") or [], days=365, ref_date=ref_date)) for c in ecofin)
    is_exemplary_client = has_ecofin_2_closed_clean and ecofin_open_debts <= 0 and not ecofin_12m_bad

    # S-1: Реестр запрета на заключение договора (Раздел 9)
    is_banned = katm.get("credit_ban_registry", {}).get("in_registry", "No") == "Yes"
    results.append({"code": "S-1", "level": 1, "key": t["rule_s1_ban"], "value": t["rule_s1_registered"] if is_banned else t["rule_s1_not_registered"], "status": "fail" if is_banned else "pass"})

    # S-2: Текущая просрочка > 45 дней по открытым нерозничным договорам
    s2_days = 0
    for c in open_non_retail:
        for payments in (c.get("overdue_principal_payments") or [], c.get("overdue_interest_payments") or []):
            for p in reversed(payments):
                days = int(p.get("days", 0) or 0)
                start_date = parse_date(p.get("start_date"))
                updated_date = parse_date(p.get("updated"))
                if start_date and updated_date and ref_date and start_date + datetime.timedelta(days=days) == updated_date and abs((ref_date - updated_date).days) <= 3:
                    s2_days = max(s2_days, days)
                else:
                    break
    results.append({"code": "S-2", "level": 1, "key": t["rule_s2_active_overdue"], "value": f"{s2_days} {t['days']}" if s2_days else t["no_debt"], "status": "fail" if s2_days > 45 else "pass"})

    # S-3: Судебная задолженность (за 24 месяца)
    s3 = sum(
        float(c.get("court_principal_debt") or 0)
        + float(c.get("closed_court_principal_debt") or 0)
        + float(c.get("notarized_principal_debt") or 0)
        + float(c.get("closed_notarized_principal_debt") or 0)
        for c in contracts_24m
    )
    results.append({"code": "S-3", "level": 1, "key": t["rule_s3_court_notary"], "value": f"{s3:,.0f} {t['sum']}" if s3 else t["no_debt"], "status": "fail" if s3 else "pass"})

        # S-4: Внебалансовая задолженность (за последние 24 месяца)
    cutoff_date = ref_date - datetime.timedelta(days=730)

    off_balance_sum = 0
    off_balance_has_court = False

    for c in all_contracts:
        # Проверяем дату закрытия договора.
        # Для закрытой внебалансовой задолженности используем actual_closed_date.
        closed_date = parse_date(c.get("actual_closed_date"))

        # Если дата закрытия отсутствует или некорректна,
        # не включаем закрытую задолженность в расчёт.
        if closed_date and cutoff_date <= closed_date <= ref_date:
            closed_off_balance = (
                float(c.get("closed_off_balance_principal_debt") or 0)
                + float(c.get("closed_off_balance_interest_debt") or 0)
            )
            off_balance_sum += closed_off_balance

            if closed_off_balance > 0:
                court_or_notary = (
                    float(c.get("court_principal_debt") or 0)
                    + float(c.get("closed_court_principal_debt") or 0)
                    + float(c.get("notarized_principal_debt") or 0)
                    + float(c.get("closed_notarized_principal_debt") or 0)
                )

                if court_or_notary > 0:
                    off_balance_has_court = True

        # Текущая внебалансовая задолженность.
        # Для неё используем даты актуальности соответствующих сумм.
        current_off_balance_fields = (
            ("off_balance_principal_debt", "off_balance_principal_debt_as_of"),
            ("off_balance_interest_debt", "off_balance_interest_debt_as_of"),
        )

        for amount_field, date_field in current_off_balance_fields:
            amount = float(c.get(amount_field) or 0)
            amount_date = parse_date(c.get(date_field))

            if (
                amount > 0
                and amount_date
                and cutoff_date <= amount_date <= ref_date
            ):
                off_balance_sum += amount

                court_or_notary = (
                    float(c.get("court_principal_debt") or 0)
                    + float(c.get("closed_court_principal_debt") or 0)
                    + float(c.get("notarized_principal_debt") or 0)
                    + float(c.get("closed_notarized_principal_debt") or 0)
                )

                if court_or_notary > 0:
                    off_balance_has_court = True

    if off_balance_has_court:
        results.append({
            "code": "S-4",
            "level": 1,
            "key": t["rule_s4_off_balance"],
            "value": f"{off_balance_sum:,.0f} {t['sum']} ({t['sud_and_notarius']})",
            "status": "fail"
        })
    elif off_balance_sum > 1_000_000:
        results.append({
            "code": "S-4",
            "level": 1,
            "key": t["rule_s4_off_balance"],
            "value": f"{off_balance_sum:,.0f} {t['sum']}",
            "status": "fail"
        })
    elif off_balance_sum > 0:
        results.append({
            "code": "S-4",
            "level": 1,
            "key": t["rule_s4_off_balance"],
            "value": f"{off_balance_sum:,.0f} {t['sum']}",
            "status": "manual"
        })
    else:
        results.append({
            "code": "S-4",
            "level": 1,
            "key": t["rule_s4_off_balance"],
            "value": f"{off_balance_sum:,.0f} {t['sum']}",
            "status": "pass"
        })

    # S-10: Количество действующих нерозничных договоров (>= 5 -> отказ)
    active_count = len(open_non_retail)
    results.append({"code": "S-10", "level": 1, "key": t["rule_s10_active_contracts"], "value": f"{active_count} (≥ 5)" if active_count >= 5 else str(active_count), "status": "fail" if active_count >= 5 else "pass"})

    # S-11: Данные БПИ
    results.append(evaluate_debt(debt, t))

    # S-5: Скоринговый класс КАТМ
    score_cls = str((katm.get("scoring_ciac") or {}).get("score_rating_class") or "")
    if not score_cls:
        results.append({"code": "S-5", "level": 2, "key": t["rule_s5_scoring_class"], "value": t["no_data"], "status": "no_data"})
    elif score_cls.startswith(("D", "E")) or "ПЛОХОЙ" in score_cls:
        # Исключение I-5: негатив только в розничных договорах
        has_bad_non_retail = any(any(int(r.get("days", 0)) > 0 for r in (c.get("overdue_principal_payments") or [])) for c in non_retail)
        if not has_bad_non_retail:
            results.append({"code": "S-5", "level": 2, "key": t["rule_s5_scoring_class"], "value": f"{score_cls} [I-5: {t['retail_exception']}]", "status": "pass", "exception": "I-5"})
        else:
            results.append({"code": "S-5", "level": 2, "key": t["rule_s5_scoring_class"], "value": score_cls, "status": "fail"})
    else:
        results.append({"code": "S-5", "level": 2, "key": t["rule_s5_scoring_class"], "value": score_cls, "status": "pass"})

    # S-6: Наибольшая просрочка ОД (> 120 дней за 24 месяца) по нерозничным договорам
    s6_overdues = [int(r.get("days", 0)) for c in non_retail_24m for r in filter_by_24_months(c.get("overdue_principal_payments") or [], ref_date)]
    s6_days = max(s6_overdues) if s6_overdues else 0
    is_old_client = (client_type == "old")
    # Дополнительное правило I-6 (условное одобрение при погашении > 6 месяцев) применяется только для старых клиентов
    s6_repaid_6m = is_old_client and s6_days > 120 and is_repaid_6m(non_retail_24m, "overdue_principal_payments", "closed_off_balance_principal_debt", 120, ref_date)
    results.append({
        "code": "S-6", "level": 2, "key": t["rule_s6_prin_overdue_days"],
        "value": f"{s6_days} {t['days']}" + (f" [I-6: {t['conditional_approval_repaid']}]" if s6_repaid_6m else ""),
        "status": "pass" if (s6_days <= 120 or s6_repaid_6m) else "fail",
        "exception": "I-6" if s6_repaid_6m else None
    })

    # S-7: Наибольшая просрочка % (> 90 дней за 24 месяца) по нерозничным договорам
    s7_overdues = [int(r.get("days", 0)) for c in non_retail_24m for r in filter_by_24_months(c.get("overdue_interest_payments") or [], ref_date)]
    s7_days = max(s7_overdues) if s7_overdues else 0
    # Дополнительное правило I-7 (условное одобрение при погашении > 6 месяцев) применяется только для старых клиентов
    s7_repaid_6m = is_old_client and s7_days > 90 and is_repaid_6m(non_retail_24m, "overdue_interest_payments", "closed_off_balance_interest_debt", 90, ref_date)
    results.append({
        "code": "S-7", "level": 2, "key": t["rule_s7_pct_overdue_days"],
        "value": f"{s7_days} {t['days']}" + (f" [I-7: {t['conditional_approval_repaid']}]" if s7_repaid_6m else ""),
        "status": "pass" if (s7_days <= 90 or s7_repaid_6m) else "fail",
        "exception": "I-7" if s7_repaid_6m else None
    })

    # S-8: Нагрузка по ежемесячному платежу
    pay = float(overview.get("average_monthly_payment") or ((katm.get("active_contracts") or {}).get("total") or {}).get("monthly_payment") or 0)

    open_contracts = [
        c for c in all_contracts if is_contract_open(c)
    ]

    types = [
        str(c.get("credit_type") or c.get("contract_type") or "").lower()
        for c in open_contracts
    ]

    if any("авто" in x.lower() or "ипотека" in x.lower() for x in types):
        thresh = 5_000_000
    elif open_contracts and all(
        is_retail_contract(c) for c in open_contracts
    ):
        thresh = 1_000_000
    else:
        thresh = 3_000_000

    if has_ecofin_2_closed_clean:
        # Исключение I-8a: полный лимит, фактор S-8 не применяется вообще
        results.append({
            "code": "S-8",
            "level": 2,
            "key": t["rule_s8_monthly_payment"],
            "value": f"{pay:,.0f} {t['sum']} [I-8a: {t['i8a_full_approval']}]",
            "status": "pass",
            "exception": "I-8a"
        })
    elif pay <= thresh:
        results.append({"code": "S-8", "level": 2, "key": t["rule_s8_monthly_payment"], "value": f"{pay:,.0f} {t['sum']}", "status": "pass"})
    else:
        other_fail = any(r["status"] == "fail" for r in results)
        if not other_fail:
            val = f"{pay:,.0f} {t['sum']} [I-8b: {t['s8_limited_approval']}]"
            results.append({"code": "S-8", "level": 2, "key": t["rule_s8_monthly_payment"], "value": val, "status": "pass", "exception": "I-8b"})
        else:
            val = f"{pay:,.0f} {t['sum']}"
            results.append({"code": "S-8", "level": 2, "key": t["rule_s8_monthly_payment"], "value": val, "status": "fail"})

    results[-1].update(triggered=pay > thresh, threshold=thresh)

    # S-9: Заявки без договоров (> 10 за последний месяц)
    apps = katm.get("applications_without_contracts")
    if apps is not None:
        today_apps = filter_by_days(
            apps, days=1, ref_date=ref_date, date_keys=("application_date", "date")
        )
        month_apps = filter_by_days(
            apps, days=30, ref_date=ref_date, date_keys=("application_date", "date")
        )

        today_creditors = {
            item["creditor"] for item in today_apps if item.get("creditor")
        }
        month_creditors = {
            item["creditor"] for item in month_apps if item.get("creditor")
        }

        count_today = len(today_creditors)
        count_month = len(month_creditors)

        if not today_apps and not month_apps:
            results.append(
                {
                    "code": "S-9",
                    "level": 2,
                    "key": t["rule_s9_applications"],
                    "value": t["no_data"],
                    "status": "no_data",
                }
            )
        else:
            is_failed = count_today > 5 or count_month > 10
            results.append(
                {
                    "code": "S-9",
                    "level": 2,
                    "key": t["rule_s9_applications"],
                    "value": f"За 1 день: {count_today} (макс 5), За 30 дней: {count_month} (макс 10)",
                    "status": "fail" if is_failed else "pass",
                }
            )
    else:
        results.append({"code": "S-9", "level": 2, "key": t["rule_s9_applications"], "value": f"{t['no_data']}", "status": "no_data"})

    # S-12: Исполнительные производства
    results.append(evaluate_history(history_res, t, ref_date))

    # Overall Verdict Calculation
    level1_failed = [r for r in results if r.get("level") == 1 and r["status"] == "fail"]
    level2_failed = [r for r in results if r.get("level") == 2 and r["status"] == "fail"]
    manual_items = [r for r in results if r["status"] == "manual"]
    skipped_items = [r for r in results if r["status"] == "skipped"]
    exceptions = [r.get("exception") for r in results if r.get("exception")]

    # C-1: Условное одобрение (образцовый постоянный клиент)
    # Если ключевые факторы (Level 1) чисты, а сработали только факторы 2-го уровня,
    # и клиент является образцовым постоянным клиентом (Ecofin)
    is_c1_approved = False
    if not level1_failed and level2_failed and is_exemplary_client and is_old_client:
        # Для S-6 / S-7 просрочки должны быть полностью погашены (s6_repaid_6m / s7_repaid_6m)
        # либо не быть причиной отказа
        s6_blocks_c1 = any(r.get("code") == "S-6" for r in level2_failed) and not s6_repaid_6m
        s7_blocks_c1 = any(r.get("code") == "S-7" for r in level2_failed) and not s7_repaid_6m
        if not s6_blocks_c1 and not s7_blocks_c1:
            is_c1_approved = True

    if is_c1_approved:
        # Снимаем fail с факторов 2-го уровня для образцового клиента
        for r in results:
            if r.get("level") == 2 and r["status"] == "fail":
                r["status"] = "pass"
                r["exception"] = "C-1"
                r["value"] = f"{r['value']} [C-1: {t['c1_conditional_approval']}]"
        exceptions.append("C-1")

    # Одобрить без данных МИБ нельзя, даже по исключению C-1
    if skipped_items and (is_c1_approved or not (level1_failed or level2_failed)):
        manual_codes = [r["code"] for r in manual_items]
        skipped_codes = ", ".join(r["code"] for r in skipped_items)
        # Причина одна: без долга второй запрос в МИБ не делается
        manual_codes.append(f"{skipped_codes} ({skipped_items[0]['value']})")
        verdict = {
            "status": "manual",
            "title": t["verdict_manual"],
            "code": "; ".join(manual_codes),
            "badge_class": "bg-amber-50 text-amber-700 border-amber-200",
        }
    elif is_c1_approved:
        verdict = {
            "status": "approved",
            "title": t["verdict_approved"],
            "code": "C-1",
            "badge_class": "bg-emerald-50 text-emerald-700 border-emerald-200",
        }
    elif level1_failed or level2_failed:
        all_failed = level1_failed + level2_failed
        fail_codes = ", ".join(r.get("code") for r in all_failed if r.get("code")) or t["fail"]
        verdict = {
            "status": "refused",
            "title": t["verdict_refused"],
            "code": fail_codes,
            "badge_class": "bg-rose-50 text-rose-700 border-rose-200",
        }
    elif manual_items:
        manual_codes = ", ".join(r.get("code") for r in manual_items if r.get("code"))
        verdict = {
            "status": "manual",
            "title": t["verdict_manual"],
            "code": manual_codes,
            "badge_class": "bg-amber-50 text-amber-700 border-amber-200",
        }
    elif "I-8b" in exceptions:
        verdict = {
            "status": "limited",
            "title": t["verdict_limited_approved"],
            "code": "I-8b (≤ 500 000 сум/мес)",
            "badge_class": "bg-blue-50 text-blue-700 border-blue-200",
        }
    else:
        applied = f" [{', '.join(exceptions)}]" if exceptions else ""
        verdict = {
            "status": "approved",
            "title": t["verdict_approved"],
            "code": applied.strip(),
            "badge_class": "bg-emerald-50 text-emerald-700 border-emerald-200",
        }

    verdict["own_history"] = {
        "closed_clean": len(ecofin_closed_clean),
        "open_debt": ecofin_open_debts,
        "overdue_30d_12m": ecofin_12m_bad,
    }
    return results, verdict
