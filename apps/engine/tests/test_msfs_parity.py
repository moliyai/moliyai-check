"""Сверка движка с шаблоном правил msfs и кодом tuyona-msfs (msfs_reference — копия его логики).

На сотнях случайных отчётов КАТМ и ответов МИБ движок обязан дать те же результаты факторов, исключения
и вердикт, что API v1 msfs (core/lead_checks.py).
"""
import datetime
import random

from django.test import TestCase
from django.utils import timezone

from apps.engine import config as engine_config
from apps.engine.context import Context
from apps.engine.evaluator import evaluate, has_short_circuit_reject
from apps.common.testing import make_org
from apps.rules import ruleset_templates
from apps.rules.ruleset_templates.msfs import RETAILERS

from .msfs_reference import lead_checks as ref
from .msfs_reference.stop_factors import MibFailure

CASES = 2000
MIB_SOURCE = {"debt": "mib_debt", "history": "mib_loan_history", "fly_limit": "mib_fly_limit"}
FAILURE_REASON = {"timeout": "mib_skipped_timeout", "offline": "mib_skipped_offline", "http_error": "mib_skipped_failed"}
MIB_CATEGORIES = ["Қарз ундириш", "Давлат божи", "Солиқ ва бошқа мажбурий тўловларни ундириш", "Маъмурий жарима",
                  "Бошқа"]


class Generator:
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.today = timezone.localdate()
        # Половина случаев — «чистые» клиенты: плохие значения выпадают редко, иначе почти всё — отказ
        self.clean = self.r.random() < 0.5

    def risky(self, good, *bad):
        """good — для чистого клиента почти всегда, иначе любое из всех"""
        if self.clean and self.r.random() < 0.9:
            return good
        return self.r.choice((good, *bad))

    def pick(self, *options):
        return self.r.choice(options)

    def day(self, low, high):
        return (self.today - datetime.timedelta(days=self.r.randint(low, high))).isoformat()

    def overdue(self, ref_date, chain):
        records = []
        for _ in range(self.r.randint(0, 3)):
            start = ref_date - datetime.timedelta(days=self.r.randint(10, 900))
            days = self.risky(0, 5, 31, 46, 95, 125, 200)
            records.append({"start_date": start.isoformat(), "days": days,
                            "updated": (start + datetime.timedelta(days=self.r.randint(0, days + 3))).isoformat()})
        if chain and not self.clean:
            # Текущая непрерывная просрочка: начало + дни = дата обновления около даты отчёта
            days = self.pick(10, 46, 60)
            updated = ref_date - datetime.timedelta(days=self.r.randint(0, 4))
            records.append({"start_date": (updated - datetime.timedelta(days=days)).isoformat(), "days": days,
                            "updated": updated.isoformat()})
        return records

    def contract(self, number, ref_date):
        r = self.r
        amount = self.pick(500_000, 900_000, 1_000_000, 5_000_000, 20_000_000)
        contract = {
            "contract_number": str(number),
            "creditor": self.pick("BANK (00973)", RETAILERS[2], RETAILERS[0], "ECOFIN MIKROMOLIYA (20425)",
                                  "MFO (06057)"),
            "contract_type": self.pick("БАНК", "МФО", "ретейлер", "Ретейлер"),
            "status": self.pick("Закрыт (2024-01-01)", "Открыт", "", "Закрыт"),
            "credit_type": self.pick("Микрозаем", "Автокредит", "Ипотека", "Потребительский кредит", None),
            "interest_rate": self.pick(0, 24, 63.6),
            "contract_amount": amount,
            "total_debt_balance": self.pick(0, 0, 150_000, 2_000_000),
            "start_date": self.day(30, 1500),
            "application_as_of": self.pick(None, self.day(0, 100), self.day(200, 900)),
            "overdue_principal_payments": self.overdue(ref_date, r.random() < 0.1),
            "overdue_interest_payments": self.overdue(ref_date, r.random() < 0.05),
        }
        if r.random() < 0.15 and not self.clean:
            contract[self.pick("court_principal_debt", "closed_court_principal_debt", "notarized_principal_debt",
                               "closed_notarized_principal_debt")] = self.pick(0, 300_000)
        if r.random() < 0.2 and not self.clean:
            contract["actual_closed_date"] = self.day(0, 1000)
            contract["closed_off_balance_principal_debt"] = self.pick(0, 400_000, 1_500_000)
            contract["closed_off_balance_interest_debt"] = self.pick(0, 100_000)
        if r.random() < 0.15 and not self.clean:
            contract["off_balance_principal_debt"] = self.pick(0, 600_000, 1_200_000)
            contract["off_balance_principal_debt_as_of"] = self.day(0, 900)
        return contract

    def katm(self):
        r = self.r
        report_date = self.today - datetime.timedelta(days=r.randint(0, 29))
        contracts = [self.contract(n, report_date) for n in range(r.randint(0, 7))]
        own_clean = r.random() < 0.25
        if own_clean:
            for n in range(r.randint(2, 3)):
                contracts.append({"contract_number": f"E{n}", "creditor": "ECOFIN (20425)", "status": "Закрыт",
                                  "contract_amount": 3_000_000, "interest_rate": 30, "overdue_principal_payments": []})
        active = [c for c in contracts if r.random() < 0.3]
        total_contracts = len(contracts) if r.random() < 0.85 or self.clean else len(contracts) + 2
        applications = None if r.random() < 0.1 and not self.clean else [
            {"application_date": self.day(0, 60), "creditor": f"C{self.r.randint(1, 14)}"}
            for _ in range(self.risky(0, 3, 8, 14, 25))
        ]
        report = {
            "report_metadata": {"report_date": report_date.isoformat(), "report_type_code": 177},
            "credit_information_subject": {"personal_id_number": 12345678901234},
            "scoring_ciac": {"score_rating_class": self.risky("A1", "B2, ХОРОШИЙ уровень", "C1", "D1", "E2",
                                                             "ПЛОХОЙ", "")},
            "general_overview_open_and_closed": self.risky(
                {"total_contracts": total_contracts, "total_applications": self.pick(0, 5, 40, None),
                 "average_monthly_payment": self.risky(0, 800_000, 1_200_000, 2_500_000, 4_000_000, 6_000_000, None)},
                {},
            ) if r.random() < 0.95 or self.clean else None,
            "active_contracts": {"contracts": active, "total": {"monthly_payment": self.pick(None, 900_000, 3_500_000)}},
            "loan_agreements": {"contracts": contracts} if r.random() < 0.95 or self.clean else None,
            "applications_without_contracts": applications,
            "credit_ban_registry": self.risky({"in_registry": "No"}, {"in_registry": "Yes"}, None, {}),
            "warnings": [] if r.random() < 0.9 or self.clean else [self.pick("loan_agreements: parse", "applications_without_contracts: x")],
        }
        return report

    def mib(self):
        r = self.r
        answers, failures = {}, {}
        if r.random() < 0.1 and not self.clean:
            failures["debt"] = self.pick("timeout", "offline", "http_error")
        elif r.random() < 0.5 or self.clean:
            answers["debt"] = {"has_liability": False, "total_amount": self.risky(0, 500_000, 2_000_000)}
        else:
            items = [{"name": self.pick(*MIB_CATEGORIES), "amount": self.pick(0, 100_000, 1_200_000, 1_400_000, None)}
                     for _ in range(r.randint(1, 3))]
            answers["debt"] = {"has_liability": True, "total_amount": 1, "amounts_by_category": items}
        if "debt" in failures:
            failures["history"] = failures["debt"]  # не запрашивалась
        elif r.random() < 0.08 and not self.clean:
            failures["history"] = self.pick("timeout", "offline")
        else:
            answers["history"] = self.risky(
                {"has_history": False}, {"has_history": True}, {"data": []},
                {"data": [{"date": self.day(0, 800), "debt": 1} for _ in range(r.randint(1, 2))]},
            )
        if r.random() < 0.08 and not self.clean:
            failures["fly_limit"] = self.pick("timeout", "offline")
        else:
            answers["fly_limit"] = {"has_limit": r.random() < (0.02 if self.clean else 0.15)}
        return answers, failures


def reference(katm, answers, failures, client_type):
    """Как msfs: шаг МИБ (досрочный отказ по S-11), затем КАТМ"""
    raw_mib = {**{name: answers.get(name) for name in MIB_SOURCE}, "failures": {
        name: FAILURE_REASON[status] for name, status in failures.items()}}
    mib_only = ref.mib_factors(raw_mib)
    if mib_only["S-11"]["result"] == "reject":
        factors = mib_only
    else:
        factors, _ = ref.katm_factors(katm, raw_mib, client_type)
    return {code: (f["result"], f["exception"]) for code, f in factors.items()}, ref.get_verdict(factors)


class ParityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.version = ruleset_templates.install(make_org("parity"))

    def setUp(self):
        engine_config.clear_cache()
        self.config = engine_config.load(self.version)

    def ours(self, katm, answers, failures, client_type):
        status = {MIB_SOURCE[name]: "ok" for name in answers}
        reason = {}
        for name, failure in failures.items():
            # История не запрашивалась из-за сбоя долга — в пайплайне это «skipped» с причиной долга
            skipped = name == "history" and "debt" in failures
            status[MIB_SOURCE[name]] = "skipped" if skipped else failure
            reason[MIB_SOURCE[name]] = FAILURE_REASON[failure]

        def context(with_katm):
            return Context(
                katm=katm if with_katm else None,
                mib={MIB_SOURCE[name]: data for name, data in answers.items()},
                mib_status=status, mib_reason=reason,
                application={"client_type": client_type, "check_mode": "katm_loader", "channel": "api"},
                params=self.config.params, dictionaries=self.config.dictionaries,
                sources={"mib_debt", "mib_fly_limit", "mib_loan_history"} | ({"katm"} if with_katm else set()),
            )

        if has_short_circuit_reject(context(False), self.config):
            result = evaluate(context(False), self.config)
        else:
            result = evaluate(context(True), self.config)
        factors = {f["rule_code"]: (f["result"], f["exception_code"] or None) for f in result.factors}
        return factors, result.verdict["code"]

    def test_random_reports_match_msfs(self):
        mismatches = []
        verdicts = {}
        for seed in range(CASES):
            gen = Generator(seed)
            katm, (answers, failures) = gen.katm(), gen.mib()
            client_type = gen.pick("new", "old")
            expected, expected_verdict = reference(katm, answers, failures, client_type)
            actual, actual_verdict = self.ours(katm, answers, failures, client_type)
            verdicts[expected_verdict] = verdicts.get(expected_verdict, 0) + 1
            if (expected, expected_verdict) != (actual, actual_verdict):
                diff = {c: (expected.get(c), actual.get(c)) for c in set(expected) | set(actual)
                        if expected.get(c) != actual.get(c)}
                mismatches.append((seed, expected_verdict, actual_verdict, diff))
        self.assertEqual(mismatches[:5], [], f"{len(mismatches)} из {CASES} не совпали")
        # Генератор должен покрывать все вердикты msfs
        self.assertEqual(set(verdicts), {"hard_reject", "underwriter", "manual_review", "possible_old_client",
                                         "approved_by_exception", "clean"}, verdicts)
