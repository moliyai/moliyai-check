"""Филиалы организаций, пользователи и права.

Роли:
- su — платформа (мы): все организации, создаёт организации и их первых администраторов после договора;
- admin — администратор организации: стоп-факторы, филиалы, пользователи, все проверки своей организации;
- moderator — сотрудник филиала: проверяет клиентов, видит проверки своего филиала;
- auditor — аудитор организации: только читает журнал действий своей организации.
"""
from django.conf import settings
from django.db import models
from apps.common.ui import tr_lazy


class Branch(models.Model):
    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.CASCADE, related_name="branches", verbose_name=tr_lazy("Организация")
    )
    title = models.CharField(tr_lazy("Название"), max_length=255)
    is_active = models.BooleanField(tr_lazy("Активен"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "branches"
        ordering = ["organization", "title"]
        verbose_name = tr_lazy("Филиал")
        verbose_name_plural = tr_lazy("Филиалы")
        constraints = [models.UniqueConstraint(fields=["organization", "title"], name="branch_title_unique")]

    def __str__(self):
        return self.title


class UserProfile(models.Model):
    class Role(models.TextChoices):
        SU = "su", tr_lazy("Суперпользователь платформы")
        ADMIN = "admin", tr_lazy("Администратор организации")
        MODERATOR = "moderator", tr_lazy("Модератор (проверки)")
        AUDITOR = "auditor", tr_lazy("Аудитор (журнал действий)")

    class Language(models.TextChoices):
        RU = "ru", "RU"
        UZ_LAT = "uz_lat", "UZ"
        UZ_CYR = "uz_cyr", "ЎЗ"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name="profile"
    )
    organization = models.ForeignKey(
        "orgs.Organization", on_delete=models.CASCADE, null=True, blank=True, related_name="members",
        verbose_name=tr_lazy("Организация"),
    )
    branch = models.ForeignKey(
        Branch, on_delete=models.SET_NULL, null=True, blank=True, related_name="users", verbose_name=tr_lazy("Филиал")
    )
    role = models.CharField(tr_lazy("Роль"), max_length=20, choices=Role.choices, default=Role.MODERATOR)
    language = models.CharField(tr_lazy("Язык"), max_length=10, choices=Language.choices, default=Language.UZ_LAT)

    class Meta:
        db_table = "user_profiles"
        verbose_name = tr_lazy("Профиль пользователя")
        verbose_name_plural = tr_lazy("Профили пользователей")
        constraints = [
            # Администратор и модератор всегда принадлежат организации, su — нет
            models.CheckConstraint(
                condition=models.Q(role="su", organization__isnull=True)
                | (~models.Q(role="su") & models.Q(organization__isnull=False)),
                name="profile_role_organization",
            ),
        ]

    def __str__(self):
        return f"{self.user.get_username()} ({self.get_role_display()})"


# --- Права -------------------------------------------------------------------
# Суперпользователь Django считается su, даже без профиля

Role = UserProfile.Role


def role_of(user):
    if not user or not user.is_authenticated:
        return None
    if user.is_superuser:
        return Role.SU
    profile = getattr(user, "profile", None)
    if profile is None:
        return None
    # Пользователь выключенной организации ничего не может
    if profile.organization_id and not profile.organization.is_active:
        return None
    return profile.role


def org_of(user):
    profile = getattr(user, "profile", None)
    return profile.organization if profile else None


def branch_of(user):
    profile = getattr(user, "profile", None)
    return profile.branch if profile else None


def is_su(user):
    return role_of(user) == Role.SU


def is_org_admin(user, organization=None):
    """admin этой организации (или su — он может всё)"""
    role = role_of(user)
    if role == Role.SU:
        return True
    if role != Role.ADMIN:
        return False
    return organization is None or org_of(user) == organization


def sees_whole_org(user):
    """su и admin видят проверки всех филиалов, модератор — только своего"""
    return role_of(user) in (Role.SU, Role.ADMIN)


def can_run_checks(user):
    return role_of(user) in (Role.SU, Role.ADMIN, Role.MODERATOR)


def can_edit_rules(user, organization=None):
    return is_org_admin(user, organization)


def can_view_rules(user):
    return role_of(user) in (Role.SU, Role.ADMIN)


def organizations_for(user):
    """Организации, с которыми пользователь работает"""
    from apps.orgs.models import Organization

    if is_su(user):
        return Organization.objects.all()
    org = org_of(user)
    return Organization.objects.filter(pk=org.pk) if org and role_of(user) else Organization.objects.none()


def can_view_audit(user):
    """Журнал действий: su — весь, admin и аудитор — своей организации"""
    return role_of(user) in (Role.SU, Role.ADMIN, Role.AUDITOR)
