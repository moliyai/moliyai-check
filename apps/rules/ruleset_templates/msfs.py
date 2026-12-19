"""Правила tuyona-msfs (S-1 … S-12, MIB-1, I-5 … I-8b, C-1) в виде конфигурации.

Повторяет API v1 msfs (core/lead_checks.py): факторы, исключения, ручная проверка при неполном отчёте и вердикты.
Сверка с кодом msfs — apps/engine/tests/test_msfs_parity.py.
"""
import re

from apps.common.i18n import LANGS, TRANSLATIONS

BRV = 440_000
BRV3 = f"{3 * BRV:,}".replace(",", " ")
PREVIOUS_RULES = ["S-1", "S-2", "S-3", "S-4", "S-10", "S-11", "S-5", "S-6", "S-7"]


def tr(key, strip_code=True):
    """Текст из переводов msfs на трёх языках, без префикса «S-1: »"""
    texts = {}
    for lang in LANGS:
        value = TRANSLATIONS[lang][key]
        texts[lang] = re.sub(r"^[A-Z]+-\d+: ", "", value) if strip_code else value
    return texts


def i18n(ru, uz_lat, uz_cyr):
    return {"ru": ru, "uz_lat": uz_lat, "uz_cyr": uz_cyr}


def m(code, op, value=None, **params):
    leaf = {"metric": code, "op": op}
    if value is not None:
        leaf["value"] = value
    if params:
        leaf["params"] = params
    return leaf


def v(op, value):
    """Сравнение основного значения правила"""
    return {"op": op, "value": value}


def incomplete(metric_code, keep_reject=True):
    return {"when": m(metric_code, "eq", False), "result": "manual", "keep_reject": keep_reject,
            "reason": "manual_review"}


CONTRACTS_GUARD = incomplete("katm.contracts_complete")
NO_DEBT = {"zero": "no_debt"}


RULES = [
    {
        "code": "S-1", "level": 1, "tags": ["hard"], "eval_order": 10, "title": tr("rule_s1_ban"),
        "metric": "katm.in_ban_registry",
        "outcomes": [{"when": v("eq", True), "result": "reject"}],
        "guards": [incomplete("katm.ban_registry_known")],
        "display": {"true": tr("rule_s1_registered"), "false": tr("rule_s1_not_registered")},
    },
    {
        "code": "S-2", "level": 1, "eval_order": 20, "title": tr("rule_s2_active_overdue"),
        "metric": "katm.current_overdue_days", "params": {"contract_filter": "open_non_retail", "tolerance_days": 3},
        "outcomes": [{"when": v("gt", 45), "result": "reject"}],
        "guards": [CONTRACTS_GUARD],
        "display": {**NO_DEBT, "threshold": "> 45"},
    },
    {
        "code": "S-3", "level": 1, "tags": ["hard"], "eval_order": 30, "title": tr("rule_s3_court_notary"),
        "metric": "katm.court_notary_debt_sum", "params": {"period_days": 730},
        "outcomes": [{"when": v("gt", 0), "result": "reject"}],
        "guards": [CONTRACTS_GUARD],
        "display": {**NO_DEBT, "threshold": "> 0"},
    },
    {
        "code": "S-4", "level": 1, "tags": ["hard"], "eval_order": 40, "title": tr("rule_s4_off_balance"),
        "metric": "katm.off_balance_debt_sum", "params": {"period_days": 730},
        "outcomes": [
            {"when": m("katm.off_balance_has_court", "eq", True, period_days=730), "result": "reject",
             "note": tr("sud_and_notarius")},
            {"when": v("gt", 1_000_000), "result": "reject"},
            {"when": v("gt", 0), "result": "manual"},
        ],
        "guards": [CONTRACTS_GUARD],
        "display": {"threshold": "> 1 000 000"},
    },
    {
        "code": "S-10", "level": 1, "eval_order": 50, "title": tr("rule_s10_active_contracts"),
        "metric": "katm.open_contracts_count", "params": {"contract_filter": "open_non_retail"},
        "outcomes": [{"when": v("gte", 5), "result": "reject"}],
        "guards": [CONTRACTS_GUARD],
        "display": {"threshold": "≥ 5"},
    },
    {
        "code": "S-11", "level": 1, "tags": ["hard"], "eval_order": 60, "title": tr("rule_s11_mib"),
        "short_circuit": True,
        "metric": "mib.debt_total",
        "outcomes": [{
            "when": {"any": [
                {"all": [
                    m("mib.debt_has_categories", "eq", True),
                    {"any": [
                        m("mib.debt_by_group", "gt", 0, group="court"),
                        m("mib.debt_by_group", "gt", 1_000_000, group="tax"),
                        m("mib.debt_by_group", "gt", {"param": "BRV_AMOUNT", "mul": 3}, group="admin"),
                        m("mib.debt_by_group", "gt", {"param": "BRV_AMOUNT", "mul": 3}, group="other"),
                    ]},
                ]},
                {"all": [m("mib.debt_has_categories", "eq", False), v("gt", {"param": "BRV_AMOUNT", "mul": 3})]},
            ]},
            "result": "reject",
        }],
        "guards": [incomplete("mib.debt_complete")],
        "display": {"threshold": i18n(
            f"суд > 0, налог > 1 000 000, штраф или прочее > {BRV3}",
            f"sud > 0, soliq > 1 000 000, jarima yoki boshqa > {BRV3}",
            f"суд > 0, солиқ > 1 000 000, жарима ёки бошқа > {BRV3}",
        )},
    },
    {
        "code": "S-5", "level": 2, "eval_order": 70, "title": tr("rule_s5_scoring_class"),
        "metric": "katm.score_class",
        "outcomes": [{"when": {"any": [v("starts_with", ["D", "E"]), v("contains", "ПЛОХОЙ")]}, "result": "reject"}],
        "display": {"threshold": "D, E"},
    },
    {
        "code": "S-6", "level": 2, "eval_order": 80, "title": tr("rule_s6_prin_overdue_days"),
        "metric": "katm.max_overdue_days",
        "params": {"kind": "principal", "period_days": 730, "contract_filter": "non_retail"},
        "outcomes": [{"when": v("gt", 120), "result": "reject"}],
        "guards": [CONTRACTS_GUARD],
        "display": {"threshold": "> 120"},
    },
    {
        "code": "S-7", "level": 2, "eval_order": 90, "title": tr("rule_s7_pct_overdue_days"),
        "metric": "katm.max_overdue_days",
        "params": {"kind": "interest", "period_days": 730, "contract_filter": "non_retail"},
        "outcomes": [{"when": v("gt", 90), "result": "reject"}],
        "guards": [CONTRACTS_GUARD],
        "display": {"threshold": "> 90"},
    },
    {
        "code": "S-8", "level": 2, "eval_order": 100, "title": tr("rule_s8_monthly_payment"),
        "metric": "katm.avg_monthly_payment",
        "threshold_cases": [
            {"when": m("katm.open_has_credit_type", "eq", True, dictionary="secured_credit_types"), "value": 5_000_000},
            {"when": m("katm.all_open_retail", "eq", True), "value": 1_000_000},
        ],
        "threshold_default": 3_000_000,
        "outcomes": [{"when": v("gt", {"ref": "threshold"}), "result": "reject"}],
        # Без общего обзора платёж всегда смотрит человек, даже при отказе
        "guards": [incomplete("katm.monthly_payment_known", keep_reject=False)],
    },
    {
        "code": "S-9", "level": 2, "eval_order": 110, "title": tr("rule_s9_applications"),
        "metric": "katm.app_creditors_count", "params": {"days": 30},
        "outcomes": [{
            "when": {"any": [m("katm.app_creditors_count", "gt", 5, days=1), v("gt", 10)]},
            "result": "reject",
        }],
        "guards": [incomplete("katm.applications_complete")],
        "display": {
            "label": i18n("30 дней", "30 kun", "30 кун"),
            "extra": [{"metric": "katm.app_creditors_count", "params": {"days": 1},
                       "label": i18n("1 день", "1 kun", "1 кун")}],
            "threshold": i18n("> 5 за 1 день, > 10 за 30 дней", "1 kunda > 5, 30 kunda > 10",
                              "1 кунда > 5, 30 кунда > 10"),
        },
    },
    {
        "code": "S-12", "level": 2, "eval_order": 120, "title": tr("rule_mib_history"),
        "metric": "mib.enforcement_count", "params": {"period_days": 365},
        "outcomes": [{"when": v("gt", 0), "result": "reject"}],
        "display": {"format": "bool", "true": tr("rule_mib_history_has"), "false": tr("rule_mib_history_none"),
                    "threshold": i18n("0 за 12 мес", "12 oyda 0", "12 ойда 0")},
    },
    {
        "code": "MIB-1", "level": None, "eval_order": 130, "title": tr("rule_mib_fly"),
        "metric": "mib.has_fly_limit",
        "outcomes": [{"when": v("eq", True), "result": "reject"}],
        "display": {"true": tr("rule_mib_fly_has"), "false": tr("rule_mib_fly_none")},
    },
]

OLD_CLIENT = m("application.client_type", "eq", "old")

EXCEPTIONS = [
    {"code": "I-5", "phase": "rule", "priority": 10, "target": {"rule_codes": ["S-5"]},
     "title": tr("retail_exception"), "annotation": tr("retail_exception"),
     "condition": {"all": [
         m("katm.has_overdue", "eq", False, contract_filter="non_retail", kind="principal"),
         m("katm.contracts_complete", "eq", True),
     ]}},
    # I-5 требует знать все договоры: без них — ручная проверка
    {"code": "I-5-M", "phase": "rule", "priority": 11, "target": {"rule_codes": ["S-5"]}, "to_result": "manual",
     "title": i18n("I-5 при неполном отчёте", "To'liq bo'lmagan hisobotda I-5", "Тўлиқ бўлмаган ҳисоботда I-5"),
     "condition": {"all": [
         m("katm.has_overdue", "eq", False, contract_filter="non_retail", kind="principal"),
         m("katm.contracts_complete", "eq", False),
     ]}},
    {"code": "I-6", "phase": "rule", "priority": 10, "target": {"rule_codes": ["S-6"]},
     "title": tr("conditional_approval_repaid"), "annotation": tr("conditional_approval_repaid"),
     "condition": {"all": [OLD_CLIENT, m("katm.overdue_repaid_before", "eq", True, kind="principal",
                                         threshold_days=120, recent_days=180, period_days=730)]}},
    {"code": "I-7", "phase": "rule", "priority": 10, "target": {"rule_codes": ["S-7"]},
     "title": tr("conditional_approval_repaid"), "annotation": tr("conditional_approval_repaid"),
     "condition": {"all": [OLD_CLIENT, m("katm.overdue_repaid_before", "eq", True, kind="interest",
                                         threshold_days=90, recent_days=180, period_days=730)]}},
    {"code": "I-8a", "phase": "rule", "priority": 10, "target": {"rule_codes": ["S-8"]},
     "title": tr("i8a_full_approval"), "annotation": tr("i8a_full_approval"),
     "condition": m("own.closed_clean_count", "gte", 2)},
    {"code": "I-8b", "phase": "rule", "priority": 20, "target": {"rule_codes": ["S-8"]},
     "title": tr("s8_limited_approval"), "annotation": tr("s8_limited_approval"),
     "condition": m("results.has_reject", "eq", False, codes=PREVIOUS_RULES)},
    {"code": "C-1", "phase": "post", "priority": 50, "target": {"levels": [2]},
     "title": tr("c1_conditional_approval"), "annotation": tr("c1_conditional_approval"),
     "condition": {"all": [
         OLD_CLIENT,
         m("own.is_exemplary", "eq", True, min_closed_clean=2, overdue_days=30, period_days=365),
         m("results.has_reject", "eq", False, levels=[1]),
         # По S-6 и S-7 C-1 не применяется, если просрочка не погашена (I-6, I-7)
         m("results.has_reject", "eq", False, codes=["S-6", "S-7"]),
     ]}},
    # I-8b — только если больше нигде нет отказа
    {"code": "I-8b-R", "phase": "final", "priority": 90,
     "target": {"rule_codes": ["S-8"], "exception_codes": ["I-8b"]}, "from_results": ["exception"],
     "to_result": "reject",
     "title": i18n("Отмена I-8b при другом отказе", "Boshqa rad etishda I-8b bekor", "Бошқа рад этишда I-8b бекор"),
     "condition": m("results.has_reject", "eq", True, exclude_self=True)},
]

VERDICTS = [
    {"priority": 10, "code": "hard_reject", "badge": "rose",
     "title": i18n("Отказ", "Rad etildi", "Рад этилди"),
     "condition": m("results.has_reject", "eq", True, tags=["hard"])},
    {"priority": 20, "code": "underwriter", "badge": "amber",
     "title": i18n("К андеррайтеру", "Anderrayterga", "Андеррайтерга"),
     "condition": m("results.has_reject", "eq", True)},
    {"priority": 30, "code": "manual_review", "badge": "amber",
     "title": i18n("Ручная проверка", "Qo'lda tekshirish", "Қўлда текшириш"),
     "condition": {"any": [m("results.has_result", "eq", True, result="manual"),
                           m("results.has_result", "eq", True, result="skipped")]}},
    {"priority": 40, "code": "possible_old_client", "badge": "blue",
     "title": i18n("Возможно, постоянный клиент", "Ehtimol, doimiy mijoz", "Эҳтимол, доимий мижоз"),
     "condition": m("results.exception_codes", "not_subset_of", ["I-5", "I-8b"])},
    {"priority": 50, "code": "approved_by_exception", "badge": "emerald",
     "title": i18n("Одобрено по исключению", "Istisno bo'yicha ma'qullandi", "Истисно бўйича маъқулланди"),
     "condition": m("results.exception_codes", "not_empty")},
    {"priority": 999, "code": "clean", "badge": "emerald",
     "title": i18n("Одобрено", "Ma'qullandi", "Маъқулланди"), "condition": {}},
]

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

DICTIONARIES = [
    {"code": "retailers", "name": i18n("Розничные кредиторы", "Chakana kreditorlar", "Чакана кредиторлар"),
     "match_mode": "exact", "items": [{"value": r} for r in RETAILERS]},
    {"code": "retail_contract_types", "name": i18n("Розничные виды договора", "Chakana shartnoma turlari",
                                                    "Чакана шартнома турлари"),
     "match_mode": "exact", "items": [{"value": "ретейлер"}]},
    {"code": "own_creditors", "name": i18n("Свои кредиторы (Ecofin)", "O'z kreditorlari (Ecofin)",
                                            "Ўз кредиторлари (Ecofin)"),
     "match_mode": "icontains", "items": [{"value": "ECOFIN"}, {"value": "20425"}]},
    {"code": "secured_credit_types", "name": i18n("Авто и ипотека", "Avto va ipoteka", "Авто ва ипотека"),
     "match_mode": "icontains", "items": [{"value": "авто"}, {"value": "ипотека"}]},
    {"code": "mib_debt_categories", "name": i18n("Категории долга МИБ", "MIB qarz toifalari", "МИБ қарз тоифалари"),
     "match_mode": "exact", "items": [
         {"value": "Қарз ундириш", "attrs": {"group": "court"}},
         {"value": "Давлат божи", "attrs": {"group": "court"}},
         {"value": "Солиқ ва бошқа мажбурий тўловларни ундириш", "attrs": {"group": "tax"}},
         {"value": "Маъмурий жарима", "attrs": {"group": "admin"}},
     ]},
]

PARAMETERS = [
    ("BRV_AMOUNT", BRV, "money", "Базовая расчётная величина"),
    ("KATM_REPORT_VALID_DAYS", 30, "days", "Срок годности отчёта КАТМ"),
    ("RETAIL_MAX_AMOUNT", 1_000_000, "money", "Розничный договор: сумма не больше"),
    ("RETAIL_ZERO_RATE_IS_RETAIL", True, "bool", "Договор с нулевой ставкой считается розничным"),
]

TEMPLATE = {
    "code": "msfs",
    "name": "Правила tuyona-msfs",
    "rules": RULES,
    "exceptions": EXCEPTIONS,
    "verdicts": VERDICTS,
    "dictionaries": DICTIONARIES,
    "parameters": PARAMETERS,
}
