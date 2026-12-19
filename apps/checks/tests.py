"""Пайплайн проверки с поддельными mib-checker, загрузчиком и экстрактором (httpx.MockTransport)."""
import datetime
import os
import shutil
import tempfile

from unittest.mock import patch

import httpx
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role
from apps.checks import pipeline, retention
from apps.checks.models import KatmReport, SourceCall, Verification
from apps.common.choices import CheckMode, Source
from apps.integrations.http import use_transport
from apps.portal import services as portal
from apps.common.testing import make_branch, make_org, make_user
from apps.portal.tests import LOADER_FORM
from apps.orgs.models import Integration
from apps.rules.models import RulesetVersion, SourcePolicy
from apps.rules.services import create_default_version

MEDIA = tempfile.mkdtemp()
PINFL = "12345678901234"
PDF = b"%PDF-1.7 katm report"


def extracted(pinfl=PINFL, report_date=None):
    return {
        "report_metadata": {"report_type_code": 177, "report_date": (report_date or timezone.localdate()).isoformat()},
        "credit_information_subject": {"personal_id_number": int(pinfl)},
        "scoring_ciac": {"score_rating_class": "B2, ХОРОШИЙ уровень"},
    }


class FakeServices:
    """Поддельные сервисы. Ответ на путь можно заменить: answers['check_debt'] = httpx.Response(...) или исключение"""

    def __init__(self):
        self.calls = []
        self.answers = {
            "check_debt": httpx.Response(200, json={"has_liability": False, "total_amount": 0.0}),
            "check_fly_limit": httpx.Response(200, json={"has_limit": False}),
            "check_loan_history": httpx.Response(200, json={"has_history": False}),
            "loader": httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"}),
            "extract-universal": httpx.Response(200, json=extracted()),
        }

    def __call__(self, request):
        path = request.url.path
        key = next((k for k in self.answers if f"/{k}" in path), None)
        self.calls.append(key)
        answer = self.answers[key]
        if isinstance(answer, Exception):
            raise answer
        return answer


@override_settings(MEDIA_ROOT=MEDIA)
class PipelineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organization = make_org("savdo")
        cls.branch = make_branch(cls.organization, "Чиланзар")
        cls.version = create_default_version(cls.organization)
        cls.operator = make_user("operator", Role.MODERATOR, branch=cls.branch)
        Integration.objects.create(code="mib", base_url="http://mib.test/mib", timeout_ms=1000)
        Integration.objects.create(code="katm_extractor", base_url="http://katm.test", timeout_ms=1000)
        Integration.objects.create(code="katm_loader", base_url="http://loader.test/loader", timeout_ms=1000)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.fake = FakeServices()
        self.transport = use_transport(httpx.MockTransport(self.fake))
        self.transport.__enter__()
        self.addCleanup(self.transport.__exit__, None, None, None)

    def create(self, mode, pinfl=PINFL, applicant=None, pdf=None):
        data = {"client_type": "new", "pinfl": pinfl, "applicant": applicant, "pdf": pdf}
        return portal.create_verification(self.operator, self.organization, mode, data)

    def run_checks(self, verification):
        pipeline.run_until_idle()
        verification.refresh_from_db()
        return verification

    def loader_applicant(self):
        return {"doc_series": "AD", "doc_number": "1234567", "mrz": LOADER_FORM["mrz"], "phone": "998901234567",
                "address": "Toshkent", "amount": "4030800.00", "credit_end_date": "2099-11-24"}

    # --- Режимы ---

    def test_mib_only(self):
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.status, Verification.Status.DONE)
        self.assertEqual(v.ruleset_version, self.version)
        self.assertEqual(sorted(self.fake.calls), ["check_debt", "check_fly_limit", "check_loan_history"])
        self.assertEqual(SourceCall.objects.filter(verification=v, status="ok").count(), 3)
        self.assertEqual(list(v.events.values_list("to_status", flat=True)), ["queued", "mib", "evaluating", "done"])

    def test_loader_mode_order_mib_then_katm(self):
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        self.assertEqual(v.status, Verification.Status.DONE, v.error)
        self.assertEqual(self.fake.calls[-2:], ["loader", "extract-universal"])
        report = v.katm_reports.get()
        self.assertEqual((report.source, report.subject_pinfl, report.report_type_code), ("loader", PINFL, 177))
        self.assertTrue(report.file.name.endswith(".pdf"))
        # PDF загрузчика не пишется в ответ вызова
        self.assertIsNone(SourceCall.objects.get(verification=v, source="katm_loader").response)

    def test_upload_mode_takes_pinfl_from_report(self):
        pdf = SimpleUploadedFile("r.pdf", PDF, content_type="application/pdf")
        v = self.run_checks(self.create(CheckMode.KATM_UPLOAD, pinfl="", pdf=pdf))
        self.assertEqual(v.status, Verification.Status.DONE, v.error)
        self.assertEqual(v.pinfl, PINFL)
        self.assertEqual(self.fake.calls[0], "extract-universal")
        self.assertNotIn("loader", self.fake.calls)

    def test_mib_step_skipped_when_all_mib_disabled(self):
        SourcePolicy.objects.filter(version=self.version, source__startswith="mib_").update(is_enabled=False)
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        self.assertEqual(v.status, Verification.Status.DONE)
        self.assertEqual(self.fake.calls, ["loader", "extract-universal"])

    def test_disabled_mib_source_is_not_called(self):
        SourcePolicy.objects.filter(version=self.version, source=Source.MIB_FLY_LIMIT).update(is_enabled=False)
        self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertNotIn("check_fly_limit", self.fake.calls)

    def test_mib_only_with_mib_disabled_is_error(self):
        SourcePolicy.objects.filter(version=self.version, source__startswith="mib_").update(is_enabled=False)
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.error["code"], "mib_disabled")
        self.assertFalse(v.error["retryable"])

    def test_no_published_rules(self):
        RulesetVersion.objects.filter(pk=self.version.pk).update(status=RulesetVersion.Status.ARCHIVED)
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.error["code"], "not_configured")

    # --- Сбои МИБ ---

    def test_history_not_requested_when_debt_failed(self):
        self.fake.answers["check_debt"] = httpx.ReadTimeout("slow")
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.status, Verification.Status.DONE)
        self.assertNotIn("check_loan_history", self.fake.calls)
        statuses = dict(SourceCall.objects.filter(verification=v).values_list("source", "status"))
        self.assertEqual(statuses, {"mib_debt": "timeout", "mib_fly_limit": "ok", "mib_loan_history": "skipped"})

    def test_mib_retries(self):
        SourcePolicy.objects.filter(version=self.version, source=Source.MIB_FLY_LIMIT).update(retries=1)
        self.fake.answers["check_fly_limit"] = httpx.Response(503, json={"detail": "captcha"})
        with patch("apps.integrations.mib.RETRY_PAUSE_S", 0):
            v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(SourceCall.objects.filter(verification=v, source="mib_fly_limit").count(), 2)

    def test_mib_failure_policy_error(self):
        SourcePolicy.objects.filter(version=self.version, source=Source.MIB_DEBT).update(on_failure="error")
        self.fake.answers["check_debt"] = httpx.ConnectError("down")
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.error["code"], "mib_unavailable")
        self.assertTrue(v.error["retryable"])
        self.assertEqual(SourceCall.objects.get(verification=v, source="mib_debt").status, "offline")

    def test_invalid_mib_answer(self):
        self.fake.answers["check_fly_limit"] = httpx.Response(200, json={"oops": 1})
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(SourceCall.objects.get(verification=v, source="mib_fly_limit").status, "invalid")

    # --- Сбои КАТМ ---

    def assert_loader_error(self, answer, code):
        self.fake.answers["loader"] = answer
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        self.assertEqual(v.status, Verification.Status.ERROR)
        self.assertEqual(v.error["code"], code)
        return v

    def test_loader_freeze(self):
        detail = "Report failed: Субъект не дает согласия ... подключена услуга Freeze. (05555)"
        self.assert_loader_error(httpx.Response(400, json={"detail": detail}), "katm_frozen")

    def test_loader_rejected_and_unavailable(self):
        self.assert_loader_error(httpx.Response(422, json={"detail": []}), "katm_rejected")

    def test_loader_server_error(self):
        self.assert_loader_error(httpx.Response(502), "katm_unavailable")

    def test_loader_not_pdf(self):
        self.assert_loader_error(httpx.Response(200, content=b"<html>"), "katm_unavailable")

    def test_loader_denied(self):
        self.assert_loader_error(httpx.Response(403), "katm_not_configured")

    def test_pinfl_mismatch(self):
        self.fake.answers["extract-universal"] = httpx.Response(200, json=extracted(pinfl="99999999999999"))
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        self.assertEqual(v.error["code"], "pinfl_mismatch")

    def test_expired_report(self):
        old = timezone.localdate() - datetime.timedelta(days=31)
        self.fake.answers["extract-universal"] = httpx.Response(200, json=extracted(report_date=old))
        pdf = SimpleUploadedFile("r.pdf", PDF, content_type="application/pdf")
        v = self.run_checks(self.create(CheckMode.KATM_UPLOAD, pinfl="", pdf=pdf))
        self.assertEqual(v.error["code"], "katm_report_expired")
        # Старый загруженный файл повтор не исправит
        self.assertFalse(v.error["retryable"])

    def test_extractor_rejects_file(self):
        self.fake.answers["extract-universal"] = httpx.Response(422, json={"detail": "Not a KATM report"})
        pdf = SimpleUploadedFile("r.pdf", PDF, content_type="application/pdf")
        v = self.run_checks(self.create(CheckMode.KATM_UPLOAD, pinfl="", pdf=pdf))
        self.assertEqual(v.error["code"], "katm_parse_failed")

    def test_unconfigured_extractor(self):
        Integration.objects.filter(code="katm_extractor").update(is_enabled=False)
        pdf = SimpleUploadedFile("r.pdf", PDF, content_type="application/pdf")
        v = self.run_checks(self.create(CheckMode.KATM_UPLOAD, pinfl="", pdf=pdf))
        self.assertEqual(v.error["code"], "katm_not_configured")

    # --- Повтор, сбои кода, зависшие проверки ---

    def test_restart_requests_new_report(self):
        v = self.assert_loader_error(httpx.Response(502), "katm_unavailable")
        self.fake.answers["loader"] = httpx.Response(200, content=PDF)
        self.assertTrue(pipeline.restart(v.pk))
        v = self.run_checks(v)
        self.assertEqual(v.status, Verification.Status.DONE, v.error)
        self.assertEqual(v.attempts, 1)
        # МИБ при повторе не вызывается заново
        self.assertEqual(self.fake.calls.count("check_debt"), 1)

    def test_not_retryable_error_is_not_restarted(self):
        v = self.assert_loader_error(httpx.Response(422, json={"detail": []}), "katm_rejected")
        self.assertFalse(pipeline.restart(v.pk))

    def test_unexpected_exception_becomes_internal(self):
        self.fake.answers["check_debt"] = RuntimeError("boom")  # не сетевая ошибка: падает код
        v = self.run_checks(self.create(CheckMode.MIB_ONLY))
        self.assertEqual(v.error["code"], "internal")

    def test_overdue_check_expires(self):
        v = self.create(CheckMode.MIB_ONLY)
        Verification.objects.filter(pk=v.pk).update(created_at=timezone.now() - datetime.timedelta(hours=1))
        pipeline.expire_overdue()
        v.refresh_from_db()
        self.assertEqual(v.error["code"], "internal")
        self.assertEqual(self.fake.calls, [])

    # --- Ретенция ---

    def test_retention_deletes_pdf_and_applicant_after_30_days(self):
        v = self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        report = v.katm_reports.get()
        path = report.file.path
        later = timezone.now() + datetime.timedelta(days=31)
        self.assertEqual(retention.purge(now=later), (1, 1))
        report.refresh_from_db()
        v.refresh_from_db()
        self.assertEqual(report.file.name, "")
        self.assertIsNotNone(report.purged_at)
        self.assertIsNotNone(report.extracted)  # JSON остаётся для истории и симулятора
        self.assertIsNone(v.applicant)
        self.assertFalse(os.path.exists(path))

    def test_retention_keeps_recent(self):
        self.run_checks(self.create(CheckMode.KATM_LOADER, applicant=self.loader_applicant()))
        self.assertEqual(retention.purge(), (0, 0))

    # --- Портал ---

    def test_portal_shows_sources_and_retry(self):
        v = self.assert_loader_error(httpx.Response(502), "katm_unavailable")
        self.client.force_login(self.operator)
        url = reverse("portal:main")
        page = self.client.get(url, {"lang": "ru", "check": v.pk}).content.decode()
        self.assertIn("КАТМ не ответил", page)
        self.assertIn("МИБ: долги", page)
        self.assertIn("Повторить проверку", page)

        status = self.client.get(reverse("portal:check_status", args=[v.pk])).json()
        self.assertEqual(status, {"status": "error", "active": False})

        self.fake.answers["loader"] = httpx.Response(200, content=PDF)
        self.client.post(reverse("portal:retry", args=[v.pk]), {"lang": "ru"})
        v = self.run_checks(v)
        self.assertEqual(v.status, Verification.Status.DONE)
        page = self.client.get(url, {"lang": "ru", "check": v.pk}).content.decode()
        self.assertIn("Данные собраны", page)
        self.assertIn("скоринг B2", page)

    def test_status_of_foreign_check_is_404(self):
        other = make_user("other", Role.MODERATOR, branch=make_branch(self.organization, "Другой"))
        v = self.create(CheckMode.MIB_ONLY)
        self.client.force_login(other)
        self.assertEqual(self.client.get(reverse("portal:check_status", args=[v.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("portal:retry", args=[v.pk])).status_code, 404)
