import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, UserProfile
from apps.checks.models import KatmReport, Verification
from apps.common.choices import Channel, CheckMode
from apps.common.testing import make_branch, make_org, make_user
from apps.orgs.models import ApiClient
from apps.rules.models import RulesetVersion

MEDIA = tempfile.mkdtemp()

# Пример из README tuyona-msfs: ПИНФЛ и документ совпадают с MRZ, контрольные цифры верные
MRZ = "I<UZBAD1234567712345678901234<\n9001011M3001019UZB<<<<<<<<<<<7\nTEST<<TEST<<<<<<<<<<<<<<<<<<<<"
LOADER_FORM = {
    "pinfl": "12345678901234", "passport_series": "AD", "passport_number": "1234567", "mrz": MRZ,
    "phone_number": "+998901234567", "address": "Toshkent", "credit_amount": "4030800.00",
    "credit_end_date": "2099-11-24",
}


class Fixtures(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bank = make_org("bank")
        cls.bnpl = make_org("bnpl", check_modes=[CheckMode.KATM_UPLOAD])
        cls.chilonzor = make_branch(cls.bank, "Чиланзар")
        cls.yunusobod = make_branch(cls.bank, "Юнусабад")
        cls.bnpl_branch = make_branch(cls.bnpl, "Центр")
        cls.operator = make_user("operator", Role.MODERATOR, branch=cls.chilonzor)
        cls.other_operator = make_user("other", Role.MODERATOR, branch=cls.yunusobod)
        cls.bnpl_operator = make_user("bnpl_op", Role.MODERATOR, branch=cls.bnpl_branch)
        cls.admin = make_user("admin", Role.ADMIN, cls.bank)
        cls.su = make_user("su", Role.SU)


class AccessTests(Fixtures):
    def test_roles(self):
        from apps.accounts import models as m
        self.assertEqual(list(m.organizations_for(self.operator)), [self.bank])
        self.assertEqual(set(m.organizations_for(self.su)), {self.bank, self.bnpl})
        self.assertTrue(m.is_org_admin(self.admin, self.bank))
        self.assertFalse(m.is_org_admin(self.admin, self.bnpl))
        self.assertFalse(m.can_view_rules(self.operator))
        self.assertTrue(m.can_run_checks(self.operator))

    def test_disabled_organization_locks_users(self):
        from apps.accounts import models as m
        self.bank.is_active = False
        self.bank.save()
        self.operator.refresh_from_db()
        self.assertIsNone(m.role_of(self.operator))
        self.assertFalse(m.can_run_checks(self.operator))

    def test_profile_needs_organization_except_su(self):
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user("x")
        with self.assertRaises(IntegrityError), transaction.atomic():
            UserProfile.objects.create(user=user, role=Role.MODERATOR)

    def test_modes_are_ordered_like_tabs(self):
        organization = make_org("mix", check_modes=[CheckMode.MIB_ONLY, CheckMode.KATM_UPLOAD])
        self.assertEqual(organization.ordered_check_modes(), [CheckMode.KATM_UPLOAD, CheckMode.MIB_ONLY])


class ConstraintTests(Fixtures):
    def test_check_modes_must_be_known_and_not_empty(self):
        for modes in ([], ["katm_upload", "telepathy"]):
            with self.subTest(modes=modes), self.assertRaises(IntegrityError), transaction.atomic():
                make_org(f"bad{len(modes)}", check_modes=modes)

    def test_one_published_version_per_organization(self):
        RulesetVersion.objects.create(organization=self.bank, number=1, status=RulesetVersion.Status.PUBLISHED)
        RulesetVersion.objects.create(organization=self.bnpl, number=1, status=RulesetVersion.Status.PUBLISHED)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RulesetVersion.objects.create(organization=self.bank, number=2, status=RulesetVersion.Status.PUBLISHED)

    def test_pinfl_format(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Verification.objects.create(
                channel=Channel.PORTAL, organization=self.bank, check_mode=CheckMode.MIB_ONLY, pinfl="123"
            )

    def test_api_key_is_stored_as_hash(self):
        client = ApiClient(name="leads", organization=self.bank)
        key = client.issue_key()
        client.save()
        self.assertNotIn(key, client.key_hash)
        self.assertEqual(ApiClient.by_key(key), client)
        self.assertIsNone(ApiClient.by_key("wrong"))


@override_settings(MEDIA_ROOT=MEDIA)
class PortalTests(Fixtures):
    url = reverse("portal:main")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def post(self, user, **data):
        self.client.force_login(user)
        return self.client.post(self.url, {"lang": "ru", "client_type": "new", **data})

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_tabs_follow_organization_modes(self):
        self.client.force_login(self.operator)
        page = self.client.get(self.url, {"lang": "ru"}).content.decode()
        for mode in ("katm_upload", "katm_loader", "mib_only"):
            self.assertIn(f'data-mode-tab="{mode}"', page)
        self.assertNotIn('id="organization-select"', page)  # у модератора одна организация — выбора нет
        self.client.force_login(self.bnpl_operator)
        page = self.client.get(self.url, {"lang": "ru"}).content.decode()
        self.assertIn('data-mode-tab="katm_upload"', page)
        self.assertNotIn('data-mode-tab="mib_only"', page)

    def test_mib_only_check_is_queued(self):
        response = self.post(self.operator, mode="mib_only", pinfl="12345678901234")
        verification = Verification.objects.get()
        self.assertRedirects(response, f"{self.url}?lang=ru&org=bank&mode=mib_only&check={verification.pk}",
                             fetch_redirect_response=False)
        self.assertEqual((verification.status, verification.organization, verification.branch),
                         (Verification.Status.QUEUED, self.bank, self.chilonzor))
        self.assertEqual(verification.events.get().to_status, "queued")
        page = self.client.get(response["Location"]).content.decode()
        self.assertIn("Проверка принята", page)

    def test_moderator_cannot_check_for_other_organization(self):
        response = self.post(self.operator, org="bnpl", mode="katm_upload")
        self.assertContains(response, "Нет доступа к этой организации", status_code=400)

    def test_su_chooses_organization(self):
        self.client.force_login(self.su)
        page = self.client.get(self.url, {"lang": "ru", "org": "bnpl"}).content.decode()
        self.assertIn('id="organization-select"', page)
        self.post(self.su, org="bank", mode="mib_only", pinfl="12345678901234")
        self.assertEqual(Verification.objects.get().organization, self.bank)

    def test_loader_check_keeps_applicant_data(self):
        self.post(self.operator, mode="katm_loader", **LOADER_FORM)
        verification = Verification.objects.get()
        self.assertEqual(verification.check_mode, CheckMode.KATM_LOADER)
        self.assertEqual(verification.applicant["doc_series"], "AD")
        self.assertEqual(verification.applicant["phone"], "998901234567")

    def test_loader_check_rejects_wrong_mrz(self):
        response = self.post(self.operator, mode="katm_loader", **{**LOADER_FORM, "passport_number": "7654321"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Verification.objects.exists())
        self.assertContains(response, "Toshkent", status_code=400)

    def test_pdf_upload_is_stored(self):
        pdf = SimpleUploadedFile("report.pdf", b"%PDF-1.7 test", content_type="application/pdf")
        self.post(self.bnpl_operator, mode="katm_upload", katm_pdf=pdf)
        report = KatmReport.objects.get()
        self.assertEqual((report.source, report.file_size, len(report.file_sha256)), (KatmReport.Source.UPLOAD, 13, 64))
        self.assertEqual(report.verification.pinfl, "")

    def test_not_a_pdf_is_refused(self):
        fake = SimpleUploadedFile("report.pdf", b"hello", content_type="application/pdf")
        response = self.post(self.bnpl_operator, mode="katm_upload", katm_pdf=fake)
        self.assertContains(response, "PDF", status_code=400)
        self.assertFalse(Verification.objects.exists())

    def test_mode_not_allowed_for_organization(self):
        response = self.post(self.bnpl_operator, mode="mib_only", pinfl="12345678901234")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Verification.objects.exists())

    def test_client_type_required(self):
        response = self.post(self.operator, mode="mib_only", pinfl="12345678901234", client_type="")
        self.assertEqual(response.status_code, 400)

    def test_visibility_by_role(self):
        self.post(self.operator, mode="mib_only", pinfl="11111111111111")
        self.post(self.other_operator, mode="mib_only", pinfl="22222222222222")
        self.post(self.bnpl_operator, mode="katm_upload",
                  katm_pdf=SimpleUploadedFile("r.pdf", b"%PDF-1.7", content_type="application/pdf"))
        Verification.objects.filter(organization=self.bnpl).update(pinfl="33333333333333")
        foreign = Verification.objects.get(pinfl="22222222222222")

        def page(user, **params):
            self.client.force_login(user)
            return self.client.get(self.url, {"lang": "ru", **params}).content.decode()

        # Модератор — только свой филиал
        text = page(self.operator)
        self.assertIn("11111111111111", text)
        self.assertNotIn("22222222222222", text)
        self.assertIn("Проверка не найдена", page(self.operator, check=foreign.pk))
        # Администратор — все филиалы своей организации, но не чужую организацию
        text = page(self.admin)
        self.assertIn("11111111111111", text)
        self.assertIn("22222222222222", text)
        self.assertNotIn("33333333333333", text)
        # su — всё
        text = page(self.su)
        self.assertIn("33333333333333", text)

    def test_history_filters(self):
        self.post(self.operator, mode="mib_only", pinfl="11111111111111")
        self.post(self.operator, mode="mib_only", pinfl="33333333333333")
        self.client.force_login(self.operator)
        page = self.client.get(self.url, {"lang": "ru", "search_pinfl": "3333"}).content.decode()
        self.assertIn("33333333333333", page)
        self.assertNotIn("11111111111111", page)


class ProfileTests(Fixtures):
    def test_profile_page_renders(self):
        for user in (self.operator, self.admin, self.su):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("profile"), {"lang": "uz_cyr"}).status_code, 200)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("profile"), {"lang": "ru"}), reverse("team"))
