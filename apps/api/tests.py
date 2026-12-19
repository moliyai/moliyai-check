import json

import httpx
from django.urls import reverse

from apps.checks.models import Verification
from apps.checks.tests import PDF, PINFL
from apps.common.choices import CheckMode
from apps.engine.tests.test_engine import EngineInPipelineTests, katm_report
from apps.common.testing import make_org
from apps.portal.tests import LOADER_FORM
from apps.orgs.models import ApiClient
from apps.rules import ruleset_templates

LOADER_BODY = {
    "pinfl": PINFL, "doc_series": "AD", "doc_number": "1234567", "mrz": LOADER_FORM["mrz"],
    "phone": "998901234567", "address": "Toshkent", "amount": "4030800.00", "credit_end_date": "2099-11-24",
}


class ApiTests(EngineInPipelineTests):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.api_client = ApiClient(name="leads", organization=cls.organization)
        cls.key = cls.api_client.issue_key()
        cls.api_client.save()
        # Другая организация со своим ключом: проверки savdo ей не видны
        cls.bnpl = make_org("bnpl", check_modes=[CheckMode.KATM_UPLOAD])
        ruleset_templates.install(cls.bnpl)
        other = ApiClient(name="other", organization=cls.bnpl)
        cls.other_key = other.issue_key()
        other.save()

    def api(self, method, path, body=None, key=None, **kwargs):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {key or self.key}"}
        if body is not None and not isinstance(body, bytes):
            body, kwargs["content_type"] = json.dumps(body), "application/json"
        elif body is not None:
            kwargs.setdefault("content_type", "application/pdf")
        return getattr(self.client, method)(f"/api/v1{path}", body, **headers, **kwargs) if body is not None \
            else getattr(self.client, method)(f"/api/v1{path}", **headers, **kwargs)

    def post_check(self, request_id="app-1", **fields):
        return self.api("post", "/checks", {"request_id": request_id, **LOADER_BODY, **fields})

    def process(self):
        from apps.checks import pipeline
        pipeline.run_until_idle()

    # --- Доступ ---

    def test_auth_and_methods(self):
        self.assertEqual(self.client.get("/api/v1/organization").status_code, 401)
        self.assertEqual(self.api("get", "/organization", key="wrong").json()["error"]["code"], "unauthorized")
        self.assertEqual(self.api("delete", "/checks/x").status_code, 405)
        self.assertEqual(self.api("get", "/checks").status_code, 405)

    def test_organization(self):
        data = self.api("get", "/organization").json()
        self.assertEqual((data["code"], data["check_modes"]), ("savdo", ["katm_upload", "katm_loader", "mib_only"]))
        self.assertEqual(self.api("get", "/organization", key=self.other_key).json()["check_modes"], ["katm_upload"])

    def test_api_channel_and_disabled_organization(self):
        self.organization.channels = ["portal"]
        self.organization.save()
        self.assertEqual(self.api("get", "/organization").status_code, 403)
        self.organization.channels = ["portal", "api"]
        self.organization.is_active = False
        self.organization.save()
        self.assertEqual(self.api("get", "/organization").status_code, 401)

    # --- Создание и результат ---

    def test_loader_check(self):
        response = self.post_check(application_id=77)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "queued")
        self.process()
        data = self.api("get", "/checks/app-1").json()
        self.assertEqual((data["status"], data["verdict"]["code"], data["application_id"]), ("done", "clean", 77))
        self.assertEqual(len(data["factors"]), 13)
        self.assertEqual(data["katm"]["source"], "loader")
        self.assertEqual(data["ruleset_version"], self.version.number)
        s8 = next(f for f in data["factors"] if f["code"] == "S-8")
        self.assertEqual(s8["title"]["ru"], "Нагрузка по ежемесячному платежу")
        raw = self.api("get", "/checks/app-1/raw").json()
        self.assertEqual(set(raw["mib"]), {"mib_debt", "mib_fly_limit", "mib_loan_history"})
        self.assertEqual(raw["katm"]["report_metadata"]["report_type_code"], 177)

    def test_validation(self):
        response = self.api("post", "/checks", {"request_id": "bad id", "phone": "+99890", "organization": "nope"})
        fields = response.json()["error"]["fields"]
        self.assertEqual(response.status_code, 400)
        self.assertIn("request_id", fields)
        fields = self.post_check(phone="12345", mrz="").json()["error"]["fields"]
        self.assertEqual(fields, {"mrz": "обязательное поле"})
        fields = self.post_check(doc_number="7654321").json()["error"]["fields"]
        self.assertIn("mrz", fields)
        fields = self.api("post", "/checks", {"request_id": "b-1", **LOADER_BODY}, key=self.other_key).json()["error"]["fields"]
        self.assertIn("check_mode", fields)
        self.assertEqual(self.api("post", "/checks", b"not json", content_type="application/json").status_code, 400)

    def test_idempotency(self):
        self.assertEqual(self.post_check().status_code, 202)
        self.assertEqual(self.post_check().status_code, 200)
        self.assertEqual(self.post_check(address="Samarqand").status_code, 409)
        # Чужой ключ не видит и не может занять request_id
        self.assertEqual(self.api("get", "/checks/app-1", key=self.other_key).status_code, 404)
        # request_id уже занят проверкой другой организации
        self.assertEqual(self.api("post", "/checks", {"request_id": "app-1", "check_mode": "katm_upload"},
                                  key=self.other_key).status_code, 409)
        self.assertEqual(Verification.objects.count(), 1)

    def test_retry_after_error(self):
        self.fake.answers["loader"] = httpx.Response(502)
        self.post_check()
        self.process()
        data = self.api("get", "/checks/app-1").json()
        self.assertEqual(data["error"]["code"], "katm_unavailable")
        self.assertTrue(data["error"]["retryable"])
        self.fake.answers["loader"] = httpx.Response(200, content=PDF)
        self.assertEqual(self.post_check().status_code, 202)
        self.process()
        self.assertEqual(self.api("get", "/checks/app-1").json()["status"], "done")

    def test_mib_only(self):
        self.api("post", "/checks", {"request_id": "m-1", "check_mode": "mib_only", "pinfl": PINFL})
        self.process()
        data = self.api("get", "/checks/m-1").json()
        self.assertEqual({f["code"] for f in data["factors"]}, {"S-11", "S-12", "MIB-1"})
        self.assertIsNone(data["katm"])

    # --- PDF ---

    def test_upload_mode(self):
        self.key = self.other_key  # проверка организации bnpl
        response = self.api("post", "/checks", {"request_id": "u-1", "check_mode": "katm_upload"})
        self.assertEqual(response.json()["status"], "awaiting_pdf")
        self.process()  # ждёт PDF, воркер её не берёт
        self.assertEqual(self.api("get", "/checks/u-1").json()["status"], "awaiting_pdf")

        self.assertEqual(self.api("put", "/checks/u-1/katm.pdf", PDF).status_code, 400)  # нет client_type
        self.assertEqual(self.api("put", "/checks/u-1/katm.pdf?client_type=old", b"hello").status_code, 400)
        response = self.api("put", "/checks/u-1/katm.pdf?client_type=old", PDF)
        self.assertEqual((response.status_code, response.json()["status"]), (202, "queued"))
        self.process()
        data = self.api("get", "/checks/u-1").json()
        self.assertEqual((data["status"], data["client_type"], data["katm"]["source"]), ("done", "old", "upload"))
        self.assertEqual(Verification.objects.get(request_id="u-1").pinfl, PINFL)

        pdf = self.api("get", "/checks/u-1/katm.pdf")
        self.assertEqual((pdf.status_code, pdf["Content-Type"]), (200, "application/pdf"))
        self.assertEqual(b"".join(pdf.streaming_content), PDF)
        self.assertEqual(self.api("put", "/checks/u-1/katm.pdf?client_type=old", PDF).status_code, 409)

    def test_upload_after_freeze(self):
        self.fake.answers["loader"] = httpx.Response(400, json={"detail": "подключена услуга Freeze"})
        self.post_check()
        self.process()
        self.assertEqual(self.api("get", "/checks/app-1").json()["error"]["code"], "katm_frozen")
        self.assertEqual(self.api("put", "/checks/app-1/katm.pdf?client_type=new", PDF).status_code, 202)
        self.process()
        data = self.api("get", "/checks/app-1").json()
        self.assertEqual((data["status"], data["katm"]["source"]), ("done", "upload"))
        # МИБ не вызывался заново
        self.assertEqual(self.fake.calls.count("check_debt"), 1)

    def test_upload_of_another_person(self):
        self.fake.answers["loader"] = httpx.Response(502)
        self.post_check()
        self.process()
        self.fake.answers["extract-universal"] = httpx.Response(200, json={**katm_report(), "credit_information_subject": {
            "personal_id_number": 99999999999999}})
        self.api("put", "/checks/app-1/katm.pdf?client_type=new", PDF)
        self.process()
        self.assertEqual(self.api("get", "/checks/app-1").json()["error"]["code"], "pinfl_mismatch")

    def test_too_large(self):
        self.key = self.other_key
        self.api("post", "/checks", {"request_id": "u-2", "check_mode": "katm_upload"})
        response = self.api("put", "/checks/u-2/katm.pdf?client_type=new", PDF, HTTP_CONTENT_LENGTH=str(16 * 1024 * 1024))
        self.assertEqual(response.status_code, 413)

    # --- Документация ---

    def test_docs_without_login(self):
        spec = self.client.get(reverse("api:openapi")).json()
        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertIn("/checks/{request_id}/katm.pdf", spec["paths"])
        self.assertContains(self.client.get(reverse("api:docs")), "Automated Onboarding API")
