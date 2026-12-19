"""Организации-клиенты платформы (банки, МФО, BNPL), их API-ключи и адреса внешних сервисов."""
import hashlib
import secrets

from django.conf import settings as django_settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.common.choices import Channel, CheckMode
from apps.common.ui import tr_lazy


def default_check_modes():
    return list(CheckMode.values)


def default_channels():
    return list(Channel.values)


class Organization(models.Model):
    """Клиент платформы. У него свои филиалы, пользователи и один набор стоп-факторов"""

    class Type(models.TextChoices):
        BANK = "bank", tr_lazy("Банк")
        MFO = "mfo", tr_lazy("МФО")
        BNPL = "bnpl", tr_lazy("BNPL / рассрочка")
        OTHER = "other", tr_lazy("Другое")

    code = models.SlugField(tr_lazy("Код"), max_length=64, unique=True, help_text=tr_lazy("Латиницей, например ipak-bank"))
    name = models.CharField(tr_lazy("Название"), max_length=255)
    type = models.CharField(tr_lazy("Тип"), max_length=10, choices=Type.choices, default=Type.BANK)
    contract_number = models.CharField(tr_lazy("Номер договора"), max_length=64, blank=True)
    contract_date = models.DateField(tr_lazy("Дата договора"), null=True, blank=True)
    require_review = models.BooleanField(
        tr_lazy("Публикация с подтверждением"), default=False,
        help_text=tr_lazy("Черновик стоп-факторов публикует другой администратор организации"),
    )
    channels = ArrayField(
        models.CharField(max_length=10, choices=Channel.choices), default=default_channels, verbose_name=tr_lazy("Каналы")
    )
    check_modes = ArrayField(
        models.CharField(max_length=20, choices=CheckMode.choices),
        default=default_check_modes,
        verbose_name=tr_lazy("Способы проверки"),
    )
    is_active = models.BooleanField(tr_lazy("Активна"), default=True, help_text=tr_lazy("Выключенная организация не может проверять"))
    created_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "organizations"
        ordering = ["name"]
        verbose_name = tr_lazy("Организация")
        verbose_name_plural = tr_lazy("Организации")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(check_modes__contained_by=CheckMode.values) & models.Q(check_modes__len__gt=0),
                name="organization_check_modes_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(channels__contained_by=Channel.values) & models.Q(channels__len__gt=0),
                name="organization_channels_valid",
            ),
        ]

    def __str__(self):
        return self.name

    def ordered_check_modes(self):
        """Способы проверки в порядке вкладок портала"""
        return [mode for mode in CheckMode.values if mode in self.check_modes]


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


class ApiClient(models.Model):
    """Ключ, с которым система заявок организации обращается к API"""

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name="api_clients", verbose_name=tr_lazy("Организация")
    )
    name = models.CharField(tr_lazy("Название"), max_length=255)
    key_prefix = models.CharField(tr_lazy("Начало ключа"), max_length=8, editable=False)
    key_hash = models.CharField(max_length=128, unique=True, editable=False)
    is_active = models.BooleanField(tr_lazy("Активен"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "api_clients"
        verbose_name = tr_lazy("API-ключ")
        verbose_name_plural = tr_lazy("API-ключи")

    def __str__(self):
        return f"{self.name} ({self.key_prefix}…)"

    def issue_key(self):
        """Создать новый ключ. Возвращается один раз, хранится только хэш"""
        key = secrets.token_hex(32)
        self.key_prefix = key[:8]
        self.key_hash = hash_key(key)
        return key

    @classmethod
    def by_key(cls, key):
        return cls.objects.select_related("organization").filter(
            key_hash=hash_key(key), is_active=True, organization__is_active=True
        ).first()


class Integration(models.Model):
    """Адреса внешних сервисов платформы. Секреты — только в env"""

    class Code(models.TextChoices):
        MIB = "mib", "mib-checker"
        KATM_EXTRACTOR = "katm_extractor", "KATM-Extractor-X"
        KATM_LOADER = "katm_loader", tr_lazy("Загрузчик КАТМ")

    code = models.CharField(max_length=20, choices=Code.choices, primary_key=True)
    base_url = models.URLField("URL")
    is_enabled = models.BooleanField(tr_lazy("Включено"), default=True)
    timeout_ms = models.PositiveIntegerField(tr_lazy("Таймаут, мс"))
    settings = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "integrations"
        verbose_name = tr_lazy("Интеграция")
        verbose_name_plural = tr_lazy("Интеграции")

    def __str__(self):
        return self.get_code_display()
