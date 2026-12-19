from django.conf import settings
from django.db import models

from apps.orgs.models import Organization
from apps.rules.models import RulesetVersion
from apps.common.ui import tr_lazy


class AuditLog(models.Model):
    class ActorType(models.TextChoices):
        USER = "user", tr_lazy("Пользователь")
        API = "api", "API"
        SYSTEM = "system", tr_lazy("Система")

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    actor_type = models.CharField(max_length=10, choices=ActorType.choices, default=ActorType.USER)
    # create / update / delete / submit / approve / reject / publish / rollback / login
    action = models.CharField(max_length=32)
    entity_type = models.CharField(max_length=32)  # organization / rule / rule_exception / verdict_policy / ...
    entity_id = models.CharField(max_length=64, blank=True)
    organization = models.ForeignKey(Organization, on_delete=models.SET_NULL, null=True, blank=True)
    version = models.ForeignKey(RulesetVersion, on_delete=models.SET_NULL, null=True, blank=True)
    diff = models.JSONField(null=True, blank=True)  # {"field": [old, new]}
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_log"
        ordering = ["-created_at"]
        verbose_name = tr_lazy("Запись аудита")
        verbose_name_plural = tr_lazy("Журнал аудита")
        indexes = [
            models.Index(fields=["entity_type", "entity_id", "-created_at"], name="audit_log_entity"),
            models.Index(fields=["-created_at"], name="audit_log_time"),
        ]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.action} {self.entity_type} {self.entity_id}"


def record(action, entity, *, user=None, actor_type=AuditLog.ActorType.USER, diff=None, ip=None,
           organization=None, version=None):
    """Записать действие в журнал. entity — объект модели или пара (тип, id)"""
    if isinstance(entity, tuple):
        entity_type, entity_id = entity
    else:
        entity_type, entity_id = entity._meta.model_name, str(entity.pk)
    return AuditLog.objects.create(
        actor=user if user and user.is_authenticated else None,
        actor_type=actor_type,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        organization=organization,
        version=version,
        diff=plain(diff),
        ip=ip,
    )


def plain(value):
    """Ленивые переводы (tr_lazy) → строки, чтобы diff сохранился в JSON"""
    from django.utils.functional import Promise

    if isinstance(value, Promise):
        return str(value)
    if isinstance(value, dict):
        return {plain(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value
