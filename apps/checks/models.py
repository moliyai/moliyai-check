"""Проверки клиентов и всё, что по ним получено и посчитано."""
import uuid

from django.conf import settings as django_settings
from django.db import models

from apps.accounts.models import Branch
from apps.common.choices import Channel, CheckMode, ClientType, FactorResult
from apps.orgs.models import ApiClient, Organization
from apps.rules.models import MetricDefinition, Rule, RulesetVersion
from apps.common.ui import tr_lazy

USER = django_settings.AUTH_USER_MODEL


class Verification(models.Model):
    """Одна проверка клиента (таблица checks)"""

    class Status(models.TextChoices):
        QUEUED = "queued", tr_lazy("В очереди")
        MIB = "mib", tr_lazy("Запрос МИБ")
        KATM = "katm", tr_lazy("Запрос КАТМ")
        EVALUATING = "evaluating", tr_lazy("Расчёт")
        DONE = "done", tr_lazy("Готово")
        ERROR = "error", tr_lazy("Ошибка")
        # API, режим «КАТМ PDF»: проверка создана, ждёт PUT katm.pdf
        AWAITING_PDF = "awaiting_pdf", tr_lazy("Ждёт PDF")

    ACTIVE = (Status.QUEUED, Status.MIB, Status.KATM, Status.EVALUATING)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    channel = models.CharField(tr_lazy("Канал"), max_length=10, choices=Channel.choices)
    request_id = models.CharField(tr_lazy("ID запроса"), max_length=64, unique=True, null=True, blank=True)
    api_client = models.ForeignKey(ApiClient, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    application_id = models.BigIntegerField(tr_lazy("ID заявки"), null=True, blank=True, db_index=True)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="verifications", verbose_name=tr_lazy("Организация")
    )
    # Фиксируется, когда воркер берёт проверку
    ruleset_version = models.ForeignKey(
        RulesetVersion, on_delete=models.PROTECT, null=True, blank=True, related_name="+", verbose_name=tr_lazy("Версия правил")
    )
    branch = models.ForeignKey(Branch, on_delete=models.SET_NULL, null=True, blank=True, verbose_name=tr_lazy("Филиал"))
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    client_type = models.CharField(tr_lazy("Тип клиента"), max_length=3, choices=ClientType.choices, default=ClientType.NEW)
    # Для КАТМ PDF ПИНФЛ известен только после разбора отчёта
    pinfl = models.CharField(tr_lazy("ПИНФЛ"), max_length=14, blank=True)
    check_mode = models.CharField(tr_lazy("Режим"), max_length=20, choices=CheckMode.choices)
    # Паспорт, MRZ, телефон, адрес, сумма, срок — удаляются вместе с PDF через FILE_RETENTION_DAYS
    applicant = models.JSONField(null=True, blank=True)
    applicant_purged_at = models.DateTimeField(null=True, blank=True)
    body_hash = models.CharField(max_length=64, blank=True)
    status = models.CharField(tr_lazy("Статус"), max_length=12, choices=Status.choices, default=Status.QUEUED)
    resume_status = models.CharField(max_length=12, choices=Status.choices, blank=True)
    verdict_code = models.CharField(tr_lazy("Вердикт"), max_length=64, blank=True)
    verdict = models.JSONField(null=True, blank=True)  # {"title": {...}, "badge": "...", "reasons": [...]}
    error = models.JSONField(null=True, blank=True)  # {"code": "...", "message": "...", "retryable": true}
    attempts = models.PositiveSmallIntegerField(default=0)
    locked_by = models.CharField(max_length=64, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(tr_lazy("Создана"), auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "checks"
        ordering = ["-created_at"]
        verbose_name = tr_lazy("Проверка")
        verbose_name_plural = tr_lazy("Проверки")
        indexes = [
            models.Index(
                fields=["created_at"], name="checks_queue",
                condition=models.Q(status__in=["queued", "mib", "katm", "evaluating"]),
            ),
            models.Index(fields=["pinfl", "-created_at"], name="checks_pinfl"),
            models.Index(fields=["branch", "-created_at"], name="checks_branch"),
            models.Index(fields=["organization", "-created_at"], name="checks_org"),
            models.Index(fields=["verdict_code", "-created_at"], name="checks_verdict"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(pinfl="") | models.Q(pinfl__regex=r"^[0-9]{14}$"), name="checks_pinfl_format"
            ),
            models.CheckConstraint(
                condition=~models.Q(check_mode="katm_upload") | ~models.Q(pinfl="") | ~models.Q(status="done"),
                name="checks_done_has_pinfl",
            ),
        ]

    def __str__(self):
        return f"{self.organization.code} {self.pinfl or '—'} ({self.get_status_display()})"

    @property
    def is_active(self):
        return self.status in self.ACTIVE


class SourceCall(models.Model):
    """Каждый вызов внешнего сервиса"""

    class Status(models.TextChoices):
        OK = "ok", "OK"
        TIMEOUT = "timeout", tr_lazy("Таймаут")
        OFFLINE = "offline", tr_lazy("Нет связи")
        HTTP_ERROR = "http_error", tr_lazy("Ошибка HTTP")
        INVALID = "invalid", tr_lazy("Неверный ответ")
        FROZEN = "frozen", "Freeze"
        SKIPPED = "skipped", tr_lazy("Не вызывался")

    verification = models.ForeignKey(
        Verification, on_delete=models.CASCADE, related_name="source_calls", db_column="check_id"
    )
    source = models.CharField(max_length=20)  # mib_debt ... katm_loader, katm_extractor
    attempt = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices)
    http_status = models.PositiveSmallIntegerField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    response = models.JSONField(null=True, blank=True)  # хранится бессрочно: история, симулятор
    error = models.TextField(blank=True)  # замаскировано

    class Meta:
        db_table = "check_source_calls"
        ordering = ["requested_at"]
        indexes = [models.Index(fields=["verification", "source"], name="check_source_calls_check")]


class KatmReport(models.Model):
    class Source(models.TextChoices):
        LOADER = "loader", tr_lazy("Загрузчик")
        UPLOAD = "upload", tr_lazy("Загрузка PDF")

    verification = models.ForeignKey(
        Verification, on_delete=models.CASCADE, related_name="katm_reports", db_column="check_id"
    )
    source = models.CharField(max_length=10, choices=Source.choices)
    client_type = models.CharField(max_length=3, choices=ClientType.choices, blank=True)
    file = models.FileField(upload_to="katm_reports/%Y/%m/%d/", blank=True, db_column="file_path")
    file_sha256 = models.CharField(max_length=64, blank=True)
    file_size = models.PositiveIntegerField(null=True, blank=True)
    report_type_code = models.PositiveSmallIntegerField(null=True, blank=True)  # 177 InfoScore / 188 Universal
    report_date = models.DateField(null=True, blank=True)
    subject_pinfl = models.CharField(max_length=14, blank=True)
    extracted = models.JSONField(null=True, blank=True)  # ответ /extract-universal, хранится бессрочно
    uploaded_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    purged_at = models.DateTimeField(null=True, blank=True)  # PDF удалён через FILE_RETENTION_DAYS

    class Meta:
        db_table = "katm_reports"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["verification", "-created_at"], name="katm_reports_check")]


class CheckMetric(models.Model):
    """Посчитанная метрика: объяснимость и быстрый симулятор"""

    class Status(models.TextChoices):
        OK = "ok", "OK"
        MISSING = "missing", tr_lazy("Нет данных")
        ERROR = "error", tr_lazy("Ошибка")

    verification = models.ForeignKey(
        Verification, on_delete=models.CASCADE, related_name="metrics", db_column="check_id"
    )
    metric = models.ForeignKey(MetricDefinition, on_delete=models.PROTECT, db_column="metric_code")
    params_hash = models.CharField(max_length=16)
    params = models.JSONField(default=dict)
    value = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OK)

    class Meta:
        db_table = "check_metrics"
        constraints = [
            models.UniqueConstraint(fields=["verification", "metric", "params_hash"], name="check_metric_unique")
        ]


class FactorResultRow(models.Model):
    """Результат одного стоп-фактора"""

    RESULTS = FactorResult.choices
    ORIGINAL_RESULTS = [c for c in FactorResult.choices if c[0] != FactorResult.EXCEPTION]

    verification = models.ForeignKey(
        Verification, on_delete=models.CASCADE, related_name="factors", db_column="check_id"
    )
    rule = models.ForeignKey(Rule, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    rule_code = models.CharField(max_length=32)  # копия, переживает удаление правила
    level = models.PositiveSmallIntegerField(null=True, blank=True)
    eval_order = models.IntegerField(default=0)
    original_result = models.CharField(max_length=16, choices=ORIGINAL_RESULTS)
    result = models.CharField(max_length=16, choices=RESULTS)
    exception_code = models.CharField(max_length=32, blank=True)
    value = models.JSONField(null=True, blank=True)
    threshold = models.JSONField(null=True, blank=True)
    title = models.JSONField()  # снимок на 3 языках
    value_display = models.JSONField(default=dict)
    threshold_display = models.JSONField(null=True, blank=True)
    matched_outcome = models.SmallIntegerField(null=True, blank=True)
    reason = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "check_factor_results"
        ordering = ["eval_order", "rule_code"]
        constraints = [
            models.UniqueConstraint(fields=["verification", "rule_code"], name="check_factor_unique"),
        ]


class CheckEvent(models.Model):
    verification = models.ForeignKey(
        Verification, on_delete=models.CASCADE, related_name="events", db_column="check_id"
    )
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "check_events"
        ordering = ["created_at"]
        indexes = [models.Index(fields=["verification", "created_at"], name="check_events_check")]
