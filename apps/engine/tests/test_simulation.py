"""Симулятор и сравнение версий на проверках, прошедших пайплайн с поддельными сервисами."""
import httpx
from django.urls import reverse

from apps.accounts.models import Role
from apps.checks.models import Verification
from apps.common.choices import CheckMode, Source
from apps.engine import config as engine_config
from apps.common.testing import make_user
from apps.rules import diff, simulation, versioning
from apps.rules.models import Rule, RuleException, SimulationResult, SourcePolicy

from .test_engine import EngineInPipelineTests, katm_report

PAYMENTS = [0, 2_000_000, 3_200_000, 3_800_000, 4_500_000]


class SimulationTests(EngineInPipelineTests):
    def make_checks(self):
        for pay in PAYMENTS:
            report = katm_report(general_overview_open_and_closed={
                "total_contracts": 0, "total_applications": 0, "average_monthly_payment": pay})
            self.fake.answers["extract-universal"] = httpx.Response(200, json=report)
            self.loader()
        # Досрочный отказ по МИБ: отчёта КАТМ нет
        self.fake.answers["check_debt"] = httpx.Response(200, json={
            "has_liability": True, "total_amount": 2_400_000,
            "amounts_by_category": [{"name": "Қарз ундириш", "amount": 2_400_000}]})
        self.loader()
        # Ошибка загрузчика: в симуляцию не попадает
        self.fake.answers["check_debt"] = httpx.Response(200, json={"has_liability": False, "total_amount": 0})
        self.fake.answers["loader"] = httpx.Response(502)
        self.loader()

    def draft(self):
        risk = make_user("risk", Role.ADMIN, self.organization)
        return versioning.create_draft(self.organization, risk), risk

    def test_same_rules_change_nothing(self):
        self.make_checks()
        draft, risk = self.draft()
        run = simulation.run(draft, risk)
        self.assertEqual((run.total, run.changed), (6, 0))
        self.assertEqual(Verification.objects.filter(status="done").count(), 6)
        # Базовая версия совпадает с сохранённым вердиктом каждой проверки
        stored = sorted(Verification.objects.filter(status="done").values_list("verdict_code", flat=True))
        self.assertEqual(sorted(c["old"] for c in run.summary["matrix"] for _ in range(c["count"])), stored)

    def test_threshold_change(self):
        self.make_checks()
        draft, risk = self.draft()
        # I-8b выключено: превышение платежа — отказ; порог 3 млн → 4 млн
        RuleException.objects.filter(version=draft, code="I-8b").update(is_enabled=False)
        Rule.objects.filter(version=draft, code="S-8").update(threshold_default=4_000_000)
        engine_config.clear_cache()
        run = simulation.run(draft, risk)
        matrix = {(c["old"], c["new"]): c["count"] for c in run.summary["matrix"]}
        # 3,2 и 3,8 млн: было «по исключению» (I-8b), стало «чисто»; 4,5 млн: стало «к андеррайтеру»
        self.assertEqual(matrix[("approved_by_exception", "clean")], 2)
        self.assertEqual(matrix[("approved_by_exception", "underwriter")], 1)
        self.assertEqual(matrix[("clean", "clean")], 2)
        self.assertEqual(matrix[("hard_reject", "hard_reject")], 1)
        self.assertEqual(run.summary["verdict_changed"], 3)
        self.assertEqual(run.summary["by_factor"], {"S-8": 3})
        diff_row = SimulationResult.objects.filter(run=run, new_verdict="underwriter").get().factor_diff
        self.assertEqual(diff_row, [{"code": "S-8", "old": "exception I-8b", "new": "reject"}])

    def test_disabled_mib_source_hides_rule(self):
        self.make_checks()
        draft, risk = self.draft()
        SourcePolicy.objects.filter(version=draft, source=Source.MIB_FLY_LIMIT).update(is_enabled=False)
        run = simulation.run(draft, risk)
        self.assertEqual(run.summary["by_factor"], {"MIB-1": 6})
        self.assertEqual(run.summary["verdict_changed"], 0)

    def test_compare(self):
        draft, risk = self.draft()
        Rule.objects.filter(version=draft, code="S-8").update(threshold_default=4_000_000)
        Rule.objects.filter(version=draft, code="S-9").delete()
        sections = {s["title"]: {i["key"]: i for i in s["items"]} for s in diff.compare(self.version, draft)}
        self.assertEqual(set(sections), {"Правила"})
        self.assertEqual(sections["Правила"]["S-9"]["status"], "removed")
        change = sections["Правила"]["S-8"]["changes"][0]
        self.assertEqual((change["field"], change["old"], change["new"]), ("Порог", "3000000", "4000000"))

    def test_editor_wrapping_is_not_a_change(self):
        draft, _ = self.draft()
        rule = Rule.objects.get(version=draft, code="S-2")
        rule.outcomes = [{"when": {"all": [{**rule.outcomes[0]["when"], "params": {}}]}, "result": "reject"}]
        rule.save()
        self.assertEqual(diff.compare(self.version, draft), [])

    def test_pages(self):
        self.make_checks()
        draft, risk = self.draft()
        Rule.objects.filter(version=draft, code="S-8").update(threshold_default=4_000_000)
        self.client.force_login(risk)
        page = self.client.get(reverse("rules:version", args=[draft.pk]), {"tab": "compare"})
        self.assertContains(page, "4000000")
        response = self.client.post(reverse("rules:simulate", args=[draft.pk]), {"days": "30", "limit": "100"})
        page = self.client.get(response["Location"])
        self.assertContains(page, "Было → стало")
        self.assertContains(page, "approved_by_exception")
        self.client.force_login(self.operator)
        self.assertEqual(self.client.post(reverse("rules:simulate", args=[draft.pk])).status_code, 403)

    def test_mib_only_checks(self):
        self.run_checks(self.create(CheckMode.MIB_ONLY))
        draft, risk = self.draft()
        run = simulation.run(draft, risk)
        self.assertEqual((run.total, run.changed), (1, 0))
