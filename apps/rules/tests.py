import json

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Role, UserProfile
from apps.audit.models import AuditLog
from apps.common.choices import CheckMode, Source
from apps.common.testing import make_branch, make_org, make_user
from apps.orgs.models import Organization

from . import ruleset_templates, versioning
from .models import Dictionary, Parameter, Rule, RuleException, RulesetVersion, SourcePolicy, VerdictPolicy
from .validation import version_errors

Status = RulesetVersion.Status


class Fixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = make_org("savdo")
        cls.v1 = ruleset_templates.install(cls.organization)
        cls.risk = make_user("risk", Role.ADMIN, cls.organization)
        cls.risk2 = make_user("risk2", Role.ADMIN, cls.organization)
        cls.operator = make_user("op", Role.MODERATOR, branch=make_branch(cls.organization, "Ч"))
        cls.root = make_user("root", Role.SU)
        # Администратор другой организации: стоп-факторы savdo ему не видны
        cls.other_org = make_org("other")
        cls.v_other = ruleset_templates.install(cls.other_org)
        cls.stranger = make_user("stranger", Role.ADMIN, cls.other_org)


class VersioningTests(Fixtures):
    def test_template_version_is_valid(self):
        self.assertEqual(version_errors(self.v1), [])

    def test_draft_is_full_copy_and_independent(self):
        draft = versioning.create_draft(self.organization, self.risk)
        self.assertEqual((draft.number, draft.status, draft.based_on), (2, Status.DRAFT, self.v1))
        for model in (Rule, RuleException, VerdictPolicy, Parameter, SourcePolicy, Dictionary):
            self.assertEqual(model.objects.filter(version=draft).count(), model.objects.filter(version=self.v1).count())
        Rule.objects.filter(version=draft, code="S-2").update(is_enabled=False)
        self.assertTrue(Rule.objects.get(version=self.v1, code="S-2").is_enabled)
        # Второй черновик не создаётся
        self.assertEqual(versioning.create_draft(self.organization, self.risk2), draft)

    def test_publish_archives_previous(self):
        draft = versioning.create_draft(self.organization, self.risk)
        versioning.submit(draft, self.risk)
        self.v1.refresh_from_db()
        self.assertEqual((draft.status, self.v1.status), (Status.PUBLISHED, Status.ARCHIVED))
        self.assertTrue(AuditLog.objects.filter(action="publish", version=draft).exists())

    def test_errors_block_publication(self):
        draft = versioning.create_draft(self.organization, self.risk)
        SourcePolicy.objects.filter(version=draft, source=Source.MIB_FLY_LIMIT).update(is_enabled=False)
        with self.assertRaises(versioning.VersionError) as e:
            versioning.submit(draft, self.risk)
        self.assertIn("MIB-1 использует mib_fly_limit", " ".join(e.exception.errors))
        # Выключили правило — можно
        Rule.objects.filter(version=draft, code="MIB-1").update(is_enabled=False)
        versioning.submit(draft, self.risk)

    def test_mib_only_needs_mib(self):
        draft = versioning.create_draft(self.organization, self.risk)
        SourcePolicy.objects.filter(version=draft, source__startswith="mib_").update(is_enabled=False)
        Rule.objects.filter(version=draft, code__in=["S-11", "S-12", "MIB-1"]).update(is_enabled=False)
        self.assertIn("Только МИБ", " ".join(version_errors(draft)))
        self.organization.check_modes = [CheckMode.KATM_UPLOAD]
        self.organization.save()
        self.assertEqual(version_errors(draft), [])

    def test_bad_condition_is_reported(self):
        draft = versioning.create_draft(self.organization, self.risk)
        Rule.objects.filter(version=draft, code="S-2").update(
            outcomes=[{"when": {"metric": "katm.nope", "op": "gt", "value": 1}, "result": "reject"}])
        RuleException.objects.filter(version=draft, code="I-6").update(condition={"all": [{"op": "zz"}]})
        errors = " ".join(version_errors(draft))
        self.assertIn("нет метрики katm.nope", errors)
        self.assertIn("неизвестная операция zz", errors)

    def test_review_needs_another_person(self):
        self.organization.require_review = True
        self.organization.save()
        draft = versioning.create_draft(self.organization, self.risk)
        versioning.submit(draft, self.risk)
        self.assertEqual(draft.status, Status.PENDING_REVIEW)
        with self.assertRaises(versioning.VersionError):
            versioning.approve(draft, self.risk)
        versioning.reject(draft, self.risk2, "S-8 слишком строго")
        self.assertEqual((draft.status, draft.review_comment), (Status.DRAFT, "S-8 слишком строго"))
        versioning.submit(draft, self.risk)
        versioning.approve(draft, self.risk2)
        self.assertEqual((draft.status, draft.published_by), (Status.PUBLISHED, self.risk2))

    def test_rollback(self):
        draft = versioning.create_draft(self.organization, self.risk)
        Rule.objects.filter(version=draft, code="S-8").update(threshold_default=9)
        versioning.submit(draft, self.risk)
        v1 = RulesetVersion.objects.get(pk=self.v1.pk)
        back = versioning.rollback(v1, self.risk)
        self.assertEqual((back.number, back.status), (3, Status.PUBLISHED))
        self.assertEqual(Rule.objects.get(version=back, code="S-8").threshold_default, 3_000_000)

    def test_published_version_cannot_be_deleted(self):
        with self.assertRaises(versioning.VersionError):
            versioning.delete_draft(self.v1, self.risk)


class AdminViewTests(Fixtures):
    def draft(self):
        return versioning.create_draft(self.organization, self.risk)

    def test_access(self):
        url = reverse("rules:index")
        self.client.force_login(self.operator)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.root)
        self.assertEqual(self.client.get(url).status_code, 200)
        # admin сразу попадает в свою организацию
        self.client.force_login(self.risk)
        self.assertRedirects(self.client.get(url), reverse("rules:organization", args=["savdo"]))

    def test_admin_does_not_see_other_organization(self):
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(reverse("rules:organization", args=["savdo"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("rules:version", args=[self.v1.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("rules:create_draft", args=["savdo"])).status_code, 404)
        rule = Rule.objects.get(version=self.v1, code="S-2")
        self.assertEqual(self.client.get(reverse("rules:item_edit", args=[self.v1.pk, "rules", rule.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("rules:audit")), "savdo v")

    def test_all_pages_render(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        for tab in ("rules", "exceptions", "verdicts", "sources", "params", "dicts"):
            self.assertEqual(self.client.get(reverse("rules:version", args=[draft.pk]), {"tab": tab}).status_code, 200)
        rule = Rule.objects.get(version=draft, code="S-11")
        exception = RuleException.objects.get(version=draft, code="C-1")
        verdict = VerdictPolicy.objects.get(version=draft, code="clean")
        for kind, pk in (("rules", rule.pk), ("exceptions", exception.pk), ("verdicts", verdict.pk)):
            response = self.client.get(reverse("rules:item_edit", args=[draft.pk, kind, pk]))
            self.assertEqual(response.status_code, 200)
        for kind in ("rules", "exceptions", "verdicts"):
            self.assertEqual(self.client.get(reverse("rules:item_new", args=[draft.pk, kind])).status_code, 200)
        self.assertEqual(self.client.get(reverse("rules:organization", args=["savdo"])).status_code, 200)
        self.assertEqual(self.client.get(reverse("rules:audit")).status_code, 200)

    def rule_post(self, **changes):
        data = {
            "code": "S-99", "title_ru": "Новое правило", "title_uz_lat": "", "title_uz_cyr": "", "level": "2",
            "tags": "", "eval_order": "200", "is_enabled": "on", "default_result": "pass", "on_missing": "manual",
            "metric": "katm.credit_score", "metric_params": "{}", "threshold_default": "null",
            "threshold_cases": "[]", "outcomes": json.dumps([{"result": "reject", "when": {"all": [{"op": "lt", "value": 300}]}}]),
            "guards": "[]", "display": "{}",
        }
        data.update(changes)
        return data

    def test_create_rule(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        response = self.client.post(reverse("rules:item_new", args=[draft.pk, "rules"]), self.rule_post())
        self.assertEqual(response.status_code, 302)
        rule = Rule.objects.get(version=draft, code="S-99")
        self.assertEqual((rule.metric_id, rule.level, rule.outcomes[0]["result"]), ("katm.credit_score", 2, "reject"))
        self.assertTrue(AuditLog.objects.filter(entity_type="rule", action="create", version=draft).exists())

    def test_invalid_rule_is_not_saved(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        bad = json.dumps([{"result": "reject", "when": {"metric": "katm.unknown", "op": "gt", "value": 1}}])
        response = self.client.post(reverse("rules:item_new", args=[draft.pk, "rules"]), self.rule_post(outcomes=bad))
        self.assertContains(response, "нет метрики katm.unknown")
        self.assertFalse(Rule.objects.filter(version=draft, code="S-99").exists())

    def test_duplicate_code(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        response = self.client.post(reverse("rules:item_new", args=[draft.pk, "rules"]), self.rule_post(code="S-1"))
        self.assertContains(response, "уже занят")

    def test_published_version_is_read_only(self):
        rule = Rule.objects.get(version=self.v1, code="S-2")
        self.client.force_login(self.risk)
        url = reverse("rules:item_edit", args=[self.v1.pk, "rules", rule.pk])
        self.assertEqual(self.client.post(url, self.rule_post(code="S-2")).status_code, 403)
        self.assertEqual(self.client.post(reverse("rules:item_toggle", args=[self.v1.pk, "rules", rule.pk])).status_code, 403)

    def test_toggle_exception_and_sources(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        exception = RuleException.objects.get(version=draft, code="I-8b")
        self.client.post(reverse("rules:item_toggle", args=[draft.pk, "exceptions", exception.pk]))
        exception.refresh_from_db()
        self.assertFalse(exception.is_enabled)

        data = {f"{s}__enabled": "on" for s in ("mib_debt", "mib_loan_history", "katm_loader", "katm_upload")}
        data.update({"mib_debt__on_failure": "error", "mib_debt__timeout_ms": "15000", "mib_debt__retries": "2",
                     "katm_loader__report_id": "188"})
        self.client.post(reverse("rules:sources_save", args=[draft.pk]), data)
        policies = {p.source: p for p in SourcePolicy.objects.filter(version=draft)}
        self.assertFalse(policies["mib_fly_limit"].is_enabled)
        self.assertEqual((policies["mib_debt"].on_failure, policies["mib_debt"].timeout_ms, policies["mib_debt"].retries),
                         ("error", 15000, 2))
        self.assertEqual(policies["katm_loader"].settings["report_id"], 188)
        self.assertNotIn("depends_on", policies["mib_loan_history"].settings)

    def test_params_and_dictionaries(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        self.client.post(reverse("rules:params_save", args=[draft.pk]),
                         {"key": "brv_amount", "value": "475 000", "value_type": "money", "action": "save"})
        self.assertEqual(Parameter.objects.get(version=draft, key="BRV_AMOUNT").value, 475000)
        self.client.post(reverse("rules:dictionary_save", args=[draft.pk]), {
            "code": "mib_debt_categories", "match_mode": "exact", "action": "save",
            "items": "Қарз ундириш | group=court\nЯнги тоифа | group=tax\n"})
        items = {i.value: i.attrs for i in Dictionary.objects.get(version=draft, code="mib_debt_categories").items.all()}
        self.assertEqual(items, {"Қарз ундириш": {"group": "court"}, "Янги тоифа": {"group": "tax"}})

    def test_audit_page_with_dictionary_change(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        self.client.post(reverse("rules:dictionary_save", args=[draft.pk]),
                         {"code": "retailers", "match_mode": "exact", "action": "save", "items": "DEMO SAVDO (20999)"})
        # Ключ «items» в диффе раньше ломал шаблон журнала
        from apps.audit.models import record
        record("update", ("dictionary", "1"), user=self.risk, organization=self.organization, diff={"items": [1, 2]})
        page = self.client.get(reverse("rules:audit"))
        self.assertContains(page, "DEMO SAVDO (20999)")

    def test_publish_from_page(self):
        draft = self.draft()
        self.client.force_login(self.risk)
        self.client.post(reverse("rules:version_action", args=[draft.pk]), {"action": "submit"})
        draft.refresh_from_db()
        self.assertEqual(draft.status, Status.PUBLISHED)

    def new_org_data(self, **extra):
        return {"name": "Ipak Bank", "code": "ipak", "type": "bank", "check_modes": ["katm_loader", "mib_only"],
                "channels": ["portal", "api"], "start": "template:msfs", "is_active": "on",
                "admin_username": "ipak_admin", "admin_password": "ipak-Strong-1", **extra}

    def test_only_su_connects_organizations(self):
        self.client.force_login(self.risk)
        self.assertEqual(self.client.post(reverse("rules:organization_create"), self.new_org_data()).status_code, 403)
        self.client.force_login(self.root)
        response = self.client.post(reverse("rules:organization_create"), self.new_org_data())
        self.assertEqual(response.status_code, 302, response.content.decode()[:800])
        org = Organization.objects.get(code="ipak")
        version = RulesetVersion.objects.get(organization=org, status=Status.PUBLISHED)
        self.assertEqual(Rule.objects.filter(version=version).count(), 13)
        admin = UserProfile.objects.get(user__username="ipak_admin")
        self.assertEqual((admin.role, admin.organization), (Role.ADMIN, org))
        self.assertTrue(self.client.login(username="ipak_admin", password="ipak-Strong-1"))

    def test_empty_start_and_copy(self):
        self.client.force_login(self.root)
        self.client.post(reverse("rules:organization_create"), self.new_org_data(start="empty"))
        version = RulesetVersion.objects.get(organization__code="ipak", status=Status.PUBLISHED)
        self.assertEqual(Rule.objects.filter(version=version).count(), 0)
        self.client.post(reverse("rules:organization_create"), self.new_org_data(
            code="copy", admin_username="copy_admin", start=f"copy:{self.organization.pk}"))
        version = RulesetVersion.objects.get(organization__code="copy", status=Status.PUBLISHED)
        self.assertEqual(version.based_on, self.v1)

    def test_duplicate_admin_login(self):
        self.client.force_login(self.root)
        response = self.client.post(reverse("rules:organization_create"), self.new_org_data(admin_username="risk"))
        self.assertContains(response, "Такой логин уже есть")
        self.assertFalse(Organization.objects.filter(code="ipak").exists())


class HumanizeTests(Fixtures):
    def namer(self):
        from .humanize import Namer
        return Namer.for_version(self.v1)

    def test_rules_read_as_sentences(self):
        namer = self.namer()
        texts = {r.code: namer.rule(r) for r in Rule.objects.filter(version=self.v1)}
        self.assertEqual(texts["S-6"]["main"], "Отказ, если самая длинная просрочка (по основному долгу, за 24 мес., "
                                               "кредиты без рассрочек) больше 120 дн.")
        self.assertEqual(texts["S-1"]["main"], "Отказ, если клиент в реестре запрета на кредит — да")
        self.assertTrue(texts["S-8"]["details"][0].startswith(
            "Порог: 3 000 000 сум; 5 000 000 сум, если есть открытый кредит вида из списка «Авто и ипотека» — да"))
        self.assertIn("3 × BRV_AMOUNT (1 320 000 сум)", texts["S-11"]["main"])
        self.assertEqual(len(texts["S-4"]["lines"]), 3)
        # Ни одного кода метрики в тексте
        for text in texts.values():
            self.assertNotRegex(text["main"], r"katm\.|mib\.|own\.")

    def test_exceptions_and_verdicts(self):
        namer = self.namer()
        i6 = namer.exception(RuleException.objects.get(version=self.v1, code="I-6"))["main"]
        self.assertTrue(i6.startswith("Заменяет отказ на исключение в факторе S-6, если тип клиента — «старый»"), i6)
        verdicts = [namer.verdict(v)["main"] for v in VerdictPolicy.objects.filter(version=self.v1).order_by("priority")]
        self.assertEqual(verdicts[0], "«Отказ», если есть отказ по фактору с пометкой «жёсткий отказ»")
        self.assertEqual(verdicts[-1], "«Одобрено» — во всех остальных случаях")

    def test_quick_number_edit(self):
        draft = versioning.create_draft(self.organization, self.risk)
        rule = Rule.objects.get(version=draft, code="S-8")
        self.client.force_login(self.risk)
        self.client.post(reverse("rules:rule_numbers", args=[draft.pk, rule.pk]), {
            "threshold_default": "3 500 000", "threshold_cases.0.value": "5000000", "threshold_cases.1.value": "1 200 000"})
        rule.refresh_from_db()
        self.assertEqual((rule.threshold_default, rule.threshold_cases[1]["value"]), (3_500_000, 1_200_000))
        audit = AuditLog.objects.filter(entity_type="rule", entity_id=str(rule.pk)).first()
        self.assertEqual(audit.diff["Порог"], [3_000_000, 3_500_000])

        s6 = Rule.objects.get(version=draft, code="S-6")
        self.client.post(reverse("rules:rule_numbers", args=[draft.pk, s6.pk]),
                         {"outcomes.0.when.value": "150", "metric_params.period_days": "365"})
        s6.refresh_from_db()
        self.assertEqual((s6.outcomes[0]["when"]["value"], s6.metric_params["period_days"]), (150, 365))

        response = self.client.post(reverse("rules:rule_numbers", args=[draft.pk, s6.pk]), {"outcomes.0.when.value": "abc"})
        self.assertEqual(response.status_code, 302)
        s6.refresh_from_db()
        self.assertEqual(s6.outcomes[0]["when"]["value"], 150)
        # Опубликованную версию так не поменять
        self.assertEqual(self.client.post(reverse("rules:rule_numbers", args=[self.v1.pk, rule.pk])).status_code, 403)

    def test_version_page_shows_sentences(self):
        self.client.force_login(self.risk)
        page = self.client.get(reverse("rules:version", args=[self.v1.pk]), {"tab": "rules"}).content.decode()
        self.assertIn("клиент в реестре запрета на кредит — да", page)
        self.assertIn("Ключевой", page)
        self.assertNotIn("/numbers/", page)  # опубликованная версия: формы правки чисел нет
