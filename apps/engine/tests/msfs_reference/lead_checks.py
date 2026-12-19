"""Фрагмент tuyona-msfs core/lead_checks.py (API v1): факторы и вердикт. Скопировано без изменений для сверки.

Не редактировать: это эталон, с которым сравнивается движок (test_msfs_parity.py).
"""
import re

from django.utils import timezone

from .stop_factors import (
    BRV_AMOUNT,
    MibFailure,
    evaluate_debt,
    evaluate_history,
    evaluate_stop_factors,
)
from .translations import TRANSLATIONS

LANGS = {"ru": TRANSLATIONS["ru"], "uz": TRANSLATIONS["uz_lat"]}

CODES = [f"S-{n}" for n in range(1, 13)] + ["MIB-1"]

CONTRACT_CODES = {"S-2", "S-3", "S-4", "S-6", "S-7", "S-10"}

RESULTS = {"pass": "pass", "fail": "reject"}

def spaced(number):
    return f"{number:,}".replace(",", " ")

THRESHOLDS = {
    "S-2": "> 45",
    "S-3": "> 0",
    "S-4": "> 1 000 000",
    "S-5": "D, E",
    "S-6": "> 120",
    "S-7": "> 90",
    "S-9": "> 5 за 1 день, > 10 за 30 дней",
    "S-10": "≥ 5",
    "S-11": f"суд > 0, налог > 1 000 000, штраф или прочее > {spaced(3 * BRV_AMOUNT)}",
    "S-12": "0 за 12 мес",
}

LABELS = {
    "ru": {"Boshqa:": "Прочее:"},
    "uz": {
        "Суд:": "Sud:", "Налог:": "Soliq:", "Штраф:": "Jarima:",
        "За 1 день:": "1 kunda:", "За 30 дней:": "30 kunda:", "(макс ": "(maks ",
    },
}

def make_factor(by_lang):
    """Translate one stop_factors.py result, given in every language, to an API factor"""
    ru = by_lang["ru"]
    code, exception = ru["code"], ru.get("exception")
    result = RESULTS.get(ru["status"], "manual")
    if result == "pass" and exception and ru.get("triggered", True):
        result = "exception"

    value = {}
    for lang, res in by_lang.items():
        # Пояснение об исключении уходит в поле exception, тысячи отделяются пробелом
        text = re.sub(r"(?<=\d),(?=\d{3})", " ", str(res["value"]).split(" [")[0])
        if code in ("S-9", "S-11"):
            for old, new in LABELS[lang].items():
                text = text.replace(old, new)
        value[lang] = text

    return {
        "code": code,
        "level": ru.get("level"),
        "result": result,
        "exception": exception if result == "exception" else None,
        "title": {lang: res["key"].removeprefix(f"{code}: ") for lang, res in by_lang.items()},
        "value": value,
        "threshold": f"> {spaced(ru['threshold'])}" if "threshold" in ru else THRESHOLDS.get(code),
    }

def set_manual(factor):
    factor.update(
        result="manual", exception=None, value={lang: t["no_data"] for lang, t in LANGS.items()}
    )

def mib_inputs(raw_mib):
    """Return (debt, history, fly limit) in the form stop_factors.py expects"""
    failures = raw_mib.get("failures", {})
    return tuple(
        MibFailure(failures[name]) if name in failures else raw_mib[name] for name in ("debt", "history", "fly_limit")
    )

def mib_factors(raw_mib):
    debt, history, fly_limit = mib_inputs(raw_mib)
    categories = debt.get("amounts_by_category") if isinstance(debt, dict) else None
    debt_complete = all(i.get("amount") is not None for i in categories or [])
    has_limit = fly_limit.get("has_limit") if isinstance(fly_limit, dict) else None
    if isinstance(has_limit, bool):
        fly_status, fly_value = ("fail", "rule_mib_fly_has") if has_limit else ("pass", "rule_mib_fly_none")
    else:
        fly_status = "skipped"
        fly_value = fly_limit.reason if isinstance(fly_limit, MibFailure) else "mib_skipped_failed"

    factors = {
        "S-11": make_factor({lang: evaluate_debt(debt, t) for lang, t in LANGS.items()}),
        "S-12": make_factor({lang: evaluate_history(history, t, timezone.localdate()) for lang, t in LANGS.items()}),
        "MIB-1": make_factor({
            lang: {"code": "MIB-1", "key": t["rule_mib_fly"], "value": t[fly_value], "status": fly_status}
            for lang, t in LANGS.items()
        }),
    }
    if not debt_complete and factors["S-11"]["result"] == "pass":
        set_manual(factors["S-11"])
    return factors

def incomplete_codes(katm):
    """Codes of the factors whose data is missing in the report, plus whether contracts are complete"""
    # Экстрактор отдаёт [] и когда записей нет, и когда раздел не распознан: пустой список подтверждает общий обзор
    failed = {str(w).split(":")[0] for w in katm.get("warnings") or []}
    overview = katm.get("general_overview_open_and_closed") or {}
    total_contracts = overview.get("total_contracts")
    total_applications = overview.get("total_applications")
    missing = set()

    if (katm.get("credit_ban_registry") or {}).get("in_registry") not in ("Yes", "No"):
        missing.add("S-1")

    sections = [katm.get("active_contracts"), katm.get("loan_agreements")]
    parsed = [(section or {}).get("contracts") for section in sections]
    contracts_complete = (
        None not in parsed
        and not failed & {"active_contracts", "loan_agreements"}
        and (len(parsed[1]) >= total_contracts if total_contracts is not None else any(parsed))
    )
    if not contracts_complete:
        missing |= CONTRACT_CODES

    pay = overview.get("average_monthly_payment")
    if pay is None:
        pay = ((katm.get("active_contracts") or {}).get("total") or {}).get("monthly_payment")
    if not overview or pay is None:
        missing.add("S-8")

    applications = katm.get("applications_without_contracts")
    if (
        applications is None
        or "applications_without_contracts" in failed
        or (not applications and (total_applications is None or total_applications > (total_contracts or 0)))
    ):
        missing.add("S-9")

    return missing, contracts_complete

def katm_factors(katm, raw_mib, client_type):
    """Return ({code: factor} for all 13 factors, own_history)"""
    debt, history, _ = mib_inputs(raw_mib)
    missing, contracts_complete = incomplete_codes(katm)
    # stop_factors.py падает на разделах со значением null
    safe = {
        **katm,
        "credit_ban_registry": katm.get("credit_ban_registry") or {},
        "report_metadata": katm.get("report_metadata") or {},
    }
    for section in ("active_contracts", "loan_agreements"):
        safe[section] = {**(katm.get(section) or {}), "contracts": (katm.get(section) or {}).get("contracts") or []}

    by_lang = {lang: evaluate_stop_factors(safe, debt, history, t, client_type) for lang, t in LANGS.items()}
    own = by_lang["ru"][1]["own_history"]
    results = {lang: {r["code"]: r for r in res} for lang, (res, _) in by_lang.items()}
    from_mib = mib_factors(raw_mib)
    factors = {
        code: make_factor({lang: res[code] for lang, res in results.items()}) for code in CODES if code != "MIB-1"
    }
    factors["MIB-1"] = from_mib["MIB-1"]

    if from_mib["S-11"]["result"] == "manual":
        factors["S-11"] = from_mib["S-11"]
    if "S-9" not in missing and results["ru"]["S-9"]["status"] == "no_data":
        # Раздел есть, заявок за 30 дней нет
        factors["S-9"].update(result="pass", value={lang: "0" for lang in LANGS})
    for code in missing:
        # Найденное нарушение остаётся; S-8 без общего обзора всегда смотрит человек
        if factors[code]["result"] != "reject" or code == "S-8":
            set_manual(factors[code])
    if not contracts_complete and factors["S-5"]["exception"] == "I-5":
        # I-5 требует знать все договоры
        factors["S-5"].update(result="manual", exception=None)

    s8 = factors["S-8"]
    if s8["exception"] == "I-8b" and any(f["result"] == "reject" for f in factors.values()):
        s8.update(result="reject", exception=None)

    own_history = {
        "closed_clean": own["closed_clean"],
        "open_debt": f"{own['open_debt']:.2f}".rstrip("0").rstrip("."),
        "overdue_30d_12m": own["overdue_30d_12m"],
    } if contracts_complete else None
    return factors, own_history

def get_verdict(factors):
    rejected = {f["code"] for f in factors.values() if f["result"] == "reject"}
    exceptions = {f["exception"] for f in factors.values() if f["result"] == "exception"}
    if rejected & {"S-11", "S-1", "S-3", "S-4"}:
        return "hard_reject"
    if rejected:
        return "underwriter"
    if any(f["result"] == "manual" for f in factors.values()):
        return "manual_review"
    if exceptions - {"I-5", "I-8b"}:
        return "possible_old_client"
    return "approved_by_exception" if exceptions else "clean"
