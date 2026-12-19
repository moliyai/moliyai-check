"""Движок в пайплайне и настройка правил без кода: включение, пороги, источники."""
import httpx
from django.test import SimpleTestCase

from apps.checks.models import CheckMetric, Verification
from apps.checks.tests import PINFL, PipelineTests, extracted
from apps.common.choices import CheckMode, Source
from apps.engine import config as engine_config
from apps.engine.conditions import Scope, check
from apps.engine.context import Context
from apps.rules import ruleset_templates
from apps.rules.models import Rule, RuleException, SourcePolicy


class ConditionTests(SimpleTestCase):
    def check(self, node, value=None, **ctx):
        return check(node, Scope(Context(params={"BRV_AMOUNT": 440_000}, **ctx), value=value))

    def test_operators_and_params(self):
        self.assertTrue(self.check({"op": "gt", "value": {"param": "BRV_AMOUNT", "mul": 3}}, 1_400_000))
        self.assertFalse(self.check({"op": "gt", "value": {"param": "BRV_AMOUNT", "mul": 3}}, 1_300_000))
        self.assertTrue(self.check({"op": "starts_with", "value": ["D", "E"]}, "E2"))
        self.assertTrue(self.check({"op": "not_subset_of", "value": ["I-5"]}, ["C-1"]))
        self.assertTrue(self.check({"any": [{"op": "eq", "value": 1}, {"not": {"op": "eq", "value": 2}}]}, 3))
        self.assertTrue(self.check({"all": []}, 0))

    def test_application_metric(self):
        node = {"metric": "application.client_type", "op": "eq", "value": "old"}
        self.assertTrue(self.check(node, application={"client_type": "old"}))


def katm_report(**sections):
    report = extracted()
    report.update({
        "general_overview_open_and_closed": {"total_contracts": 0, "total_applications": 0,
                                             "average_monthly_payment": 0},
        "active_contracts": {"contracts": [], "total": {"monthly_payment": 0}},
        "loan_agreements": {"contracts": []},
        "applications_without_contracts": [],
        "credit_ban_registry": {"in_registry": "No"},
        "warnings": [],
    })
    report.update(sections)
    return report


class EngineInPipelineTests(PipelineTests):
    """Наследует поддельные сервисы и проверки пайплайна, но с правилами msfs"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.version = ruleset_templates.install(cls.organization)

    def setUp(self):
        super().setUp()
        engine_config.clear_cache()
        self.fake.answers["extract-universal"] = httpx.Response(200, json=katm_report())

    def factors(self, verification):
        return {f.rule_code: f.result for f in verification.factors.all()}

    def loader(self):
        return self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))

    def test_clean_client(self):
        v = self.loader()
        self.assertEqual(v.verdict_code, "clean", v.error)
        self.assertEqual(len(self.factors(v)), 13)
        self.assertEqual(set(self.factors(v).values()), {"pass"})
        self.assertTrue(CheckMetric.objects.filter(verification=v, metric_id="katm.avg_monthly_payment").exists())
        s8 = v.factors.get(rule_code="S-8")
        self.assertEqual(s8.value_display["ru"], "0 сум")
        self.assertEqual(s8.threshold_display["ru"], "> 3 000 000 сум")

    def test_mib_only_shows_only_mib_rules(self):
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(set(self.factors(v)), {"S-11", "S-12", "MIB-1"})
        self.assertEqual(v.verdict_code, "clean")

    def test_court_debt_stops_before_katm(self):
        self.fake.answers["check_debt"] = httpx.Response(200, json={
            "has_liability": True, "total_amount": 2_400_000,
            "amounts_by_category": [{"name": "Қарз ундириш", "amount": 2_400_000}]})
        v = self.loader()
        self.assertEqual(v.verdict_code, "hard_reject")
        self.assertNotIn("loader", self.fake.calls)  # платный запрос КАТМ не сделан
        self.assertEqual(set(self.factors(v)), {"S-11", "S-12", "MIB-1"})

    def test_mib_timeout_is_manual_with_reason(self):
        self.fake.answers["check_debt"] = httpx.ReadTimeout("slow")
        v = self.loader()
        self.assertEqual(v.verdict_code, "manual_review")
        s12 = v.factors.get(rule_code="S-12")
        self.assertEqual(s12.result, "manual")
        self.assertEqual(s12.value_display["ru"], "МИБ не ответил вовремя")

    def test_disabled_mib_source_hides_its_rule(self):
        SourcePolicy.objects.filter(version=self.version, source=Source.MIB_FLY_LIMIT).update(is_enabled=False)
        v = self.loader()
        self.assertNotIn("MIB-1", self.factors(v))
        self.assertNotIn("check_fly_limit", self.fake.calls)

    def test_admin_can_disable_rule_and_change_threshold(self):
        report = katm_report(general_overview_open_and_closed={
            "total_contracts": 0, "total_applications": 0, "average_monthly_payment": 3_500_000})
        self.fake.answers["extract-universal"] = httpx.Response(200, json=report)
        # I-8b: при единственном превышении платежа — ограниченное одобрение
        self.assertEqual(self.loader().verdict_code, "approved_by_exception")

        RuleException.objects.filter(version=self.version, code="I-8b").update(is_enabled=False)
        engine_config.clear_cache()
        self.assertEqual(self.loader().verdict_code, "underwriter")

        Rule.objects.filter(version=self.version, code="S-8").update(threshold_default=4_000_000)
        engine_config.clear_cache()
        self.assertEqual(self.loader().verdict_code, "clean")

        Rule.objects.filter(version=self.version, code="S-8").update(is_enabled=False)
        engine_config.clear_cache()
        self.assertNotIn("S-8", self.factors(self.loader()))

    def test_old_client_with_ecofin_history(self):
        own = [{"contract_number": f"E{n}", "creditor": "ECOFIN (20425)", "status": "Закрыт",
                "contract_amount": 3_000_000, "interest_rate": 30, "overdue_principal_payments": []} for n in range(2)]
        report = katm_report(
            loan_agreements={"contracts": own},
            general_overview_open_and_closed={"total_contracts": 2, "total_applications": 0,
                                              "average_monthly_payment": 0},
            scoring_ciac={"score_rating_class": "D1"},
            applications_without_contracts=[],
        )
        # Просрочка у банка → S-5 без I-5
        report["loan_agreements"]["contracts"].append({
            "contract_number": "B1", "creditor": "BANK", "status": "Закрыт", "contract_amount": 5_000_000,
            "interest_rate": 24, "overdue_principal_payments": [{"days": 10, "start_date": "2025-01-01"}]})
        report["general_overview_open_and_closed"]["total_contracts"] = 3
        self.fake.answers["extract-universal"] = httpx.Response(200, json=report)
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        Verification.objects.filter(pk=v.pk).update(client_type="old")
        self.assertEqual(v.factors.get(rule_code="S-5").result, "reject")  # новый клиент

        v = self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant())
        Verification.objects.filter(pk=v.pk).update(client_type="old")
        v = self.run_checks(v)
        s5 = v.factors.get(rule_code="S-5")
        self.assertEqual((s5.result, s5.exception_code), ("exception", "C-1"))
        self.assertEqual(v.verdict_code, "possible_old_client")
        self.assertEqual(v.verdict["own_history"]["closed_clean"], 2)

    def test_portal_shows_verdict_and_factors(self):
        self.fake.answers["check_fly_limit"] = httpx.Response(200, json={"has_limit": True})
        v = self.loader()
        self.client.force_login(self.operator)
        page = self.client.get("/", {"lang": "ru", "check": v.pk}).content.decode()
        self.assertIn("К андеррайтеру", page)
        self.assertIn("Запрет на выезд за границу", page)
        self.assertIn("Имеется запрет", page)
        self.assertEqual(PINFL, v.pinfl)

    def test_portal_shows_sources_and_retry(self):
        # С правилами вместо «Данные собраны» показывается вердикт
        v = self.assert_loader_error(httpx.Response(502), "katm_unavailable")
        self.fake.answers["loader"] = httpx.Response(200, content=b"%PDF-1.7 katm report")
        self.client.force_login(self.operator)
        self.client.post(f"/checks/{v.pk}/retry", {"lang": "ru"})
        v = self.run_checks(v)
        page = self.client.get("/", {"lang": "ru", "check": v.pk}).content.decode()
        self.assertIn("Одобрено", page)
        self.assertIn("Полученные данные", page)
