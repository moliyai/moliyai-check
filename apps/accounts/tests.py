from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Branch, Role, UserProfile
from apps.audit.models import AuditLog
from apps.common.testing import PASSWORD, make_branch, make_org, make_user
from apps.orgs.models import ApiClient

User = get_user_model()


class TeamTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.bank = make_org("bank")
        cls.other = make_org("other")
        cls.branch = make_branch(cls.bank, "Чиланзар")
        cls.admin = make_user("admin", Role.ADMIN, cls.bank)
        cls.moderator = make_user("moderator", Role.MODERATOR, branch=cls.branch)
        cls.other_admin = make_user("other_admin", Role.ADMIN, cls.other)
        cls.su = make_user("su", Role.SU)

    def act(self, user, url=None, **data):
        self.client.force_login(user)
        return self.client.post(url or reverse("team"), data)

    def test_access(self):
        self.client.force_login(self.moderator)
        self.assertEqual(self.client.get(reverse("team")).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("team")).status_code, 200)
        self.assertEqual(self.client.get(reverse("team_org", args=["other"])).status_code, 404)
        self.client.force_login(self.su)
        self.assertEqual(self.client.get(reverse("team_org", args=["other"])).status_code, 200)

    def test_admin_builds_team(self):
        self.act(self.admin, action="add_branch", title="Юнусабад")
        branch = Branch.objects.get(organization=self.bank, title="Юнусабад")
        self.act(self.admin, action="add_user", username="new_mod", password="new-Strong-pass1", role="moderator",
                 branch=branch.pk, first_name="Ali")
        profile = UserProfile.objects.get(user__username="new_mod")
        self.assertEqual((profile.organization, profile.branch, profile.role), (self.bank, branch, Role.MODERATOR))
        self.assertTrue(self.client.login(username="new_mod", password="new-Strong-pass1"))
        self.assertTrue(AuditLog.objects.filter(action="create", organization=self.bank, entity_type="user").exists())

    def test_moderator_needs_branch_and_strong_password(self):
        self.act(self.admin, action="add_user", username="x1", password="new-Strong-pass1", role="moderator")
        self.act(self.admin, action="add_user", username="x2", password="123", role="admin")
        self.assertFalse(User.objects.filter(username__in=["x1", "x2"]).exists())

    def test_cannot_use_branch_of_other_organization(self):
        foreign = make_branch(self.other, "Чужой")
        response = self.act(self.admin, action="add_user", username="x", password="new-Strong-pass1",
                            role="moderator", branch=foreign.pk)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(User.objects.filter(username="x").exists())

    def test_edit_user_and_close_access(self):
        profile = self.moderator.profile
        self.act(self.admin, action="edit_user", id=profile.pk, role="admin", branch="", is_active="")
        self.moderator.refresh_from_db()
        self.assertEqual((self.moderator.profile.role, self.moderator.is_active), (Role.ADMIN, False))
        self.assertFalse(self.client.login(username="moderator", password=PASSWORD))

    def test_admin_cannot_lock_himself(self):
        self.act(self.admin, action="edit_user", id=self.admin.profile.pk, role="moderator", branch=self.branch.pk)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.profile.role, Role.ADMIN)

    def test_cannot_edit_member_of_other_organization(self):
        response = self.act(self.admin, action="edit_user", id=self.other_admin.profile.pk, role="moderator")
        self.assertEqual(response.status_code, 404)

    def test_api_key(self):
        self.act(self.admin, action="add_key", name="CRM")
        key = self.client.get(reverse("team")).context["new_key"]["key"]
        client = ApiClient.by_key(key)
        self.assertEqual((client.organization, client.name), (self.bank, "CRM"))
        # Второй раз ключ не показывается
        self.assertIsNone(self.client.get(reverse("team")).context["new_key"])
        self.act(self.admin, action="toggle_key", id=client.pk)
        self.assertIsNone(ApiClient.by_key(key))

    def test_su_manages_any_organization(self):
        self.act(self.su, reverse("team_org", args=["other"]), action="add_branch", title="Центр")
        self.assertTrue(Branch.objects.filter(organization=self.other, title="Центр").exists())


class AuditorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from apps.audit.models import record

        cls.bank = make_org("bank")
        cls.other = make_org("other")
        cls.auditor = make_user("auditor", Role.AUDITOR, cls.bank)
        cls.admin = make_user("admin", Role.ADMIN, cls.bank)
        record("update", ("rule", "1"), user=cls.admin, organization=cls.bank, diff={"Порог": [1, 2]})
        record("update", ("rule", "2"), organization=cls.other, diff={"Чужое": [1, 2]})

    def setUp(self):
        self.client.force_login(self.auditor)

    def test_sees_only_own_organization_journal(self):
        page = self.client.get(reverse("rules:audit")).content.decode()
        self.assertIn("Порог", page)
        self.assertNotIn("Чужое", page)
        self.assertNotIn("Чужое", self.client.get(reverse("rules:audit"), {"org": "other"}).content.decode())

    def test_nothing_else(self):
        self.assertRedirects(self.client.get(reverse("portal:main")), reverse("rules:audit"))
        self.assertEqual(self.client.get(reverse("rules:index")).status_code, 403)
        self.assertEqual(self.client.get(reverse("team")).status_code, 403)
        self.assertEqual(self.client.post(reverse("portal:main"), {"mode": "mib_only"}).status_code, 302)
        from apps.checks.models import Verification
        self.assertFalse(Verification.objects.exists())

    def test_admin_adds_auditor_without_branch(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("team"), {"action": "add_user", "username": "aud2", "password": "aud-Strong-pass1",
                                           "role": "auditor"})
        profile = UserProfile.objects.get(user__username="aud2")
        self.assertEqual((profile.role, profile.organization, profile.branch), (Role.AUDITOR, self.bank, None))
