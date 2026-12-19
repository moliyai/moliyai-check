"""Конфигурация правил. Всё, кроме каталога метрик, принадлежит версии набора правил организации."""
from django.conf import settings as django_settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.common.choices import FactorResult, Source, i18n_default
from apps.orgs.models import Organization
from apps.common.ui import tr, tr_lazy

USER = django_settings.AUTH_USER_MODEL


class RulesetVersion(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", tr_lazy("Черновик")
        PENDING_REVIEW = "pending_review", tr_lazy("На подтверждении")
        PUBLISHED = "published", tr_lazy("Опубликована")
        ARCHIVED = "archived", tr_lazy("В архиве")

    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, related_name="versions", verbose_name=tr_lazy("Организация")
    )
    number = models.PositiveIntegerField(tr_lazy("Номер"))
    status = models.CharField(tr_lazy("Статус"), max_length=20, choices=Status.choices, default=Status.DRAFT)
    # Может быть версией другой организации: копирование правил между организациими
    based_on = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    comment = models.TextField(tr_lazy("Комментарий"), blank=True)
    review_comment = models.TextField(tr_lazy("Причина отклонения"), blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    # При require_review публикует не тот, кто отправил (проверяется в сервисе публикации)
    published_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ruleset_versions"
        ordering = ["organization", "-number"]
        verbose_name = tr_lazy("Версия правил")
        verbose_name_plural = tr_lazy("Версии правил")
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="ruleset_version_number_unique"),
            models.UniqueConstraint(
                fields=["organization"], condition=models.Q(status="published"), name="ruleset_one_published"
            ),
        ]

    def __str__(self):
        return f"{self.organization.code} v{self.number} ({self.get_status_display()})"

    @property
    def is_editable(self):
        return self.status == self.Status.DRAFT


class MetricDefinition(models.Model):
    """Каталог метрик. Заполняется из реестра в коде при деплое, админ только читает"""

    class MetricSource(models.TextChoices):
        KATM = "katm", tr_lazy("КАТМ")
        MIB = "mib", tr_lazy("МИБ")
        APPLICATION = "application", tr_lazy("Заявка")
        OWN_HISTORY = "own_history", tr_lazy("Своя история")
        RESULTS = "results", tr_lazy("Результаты правил")

    class ValueType(models.TextChoices):
        NUMBER = "number", tr_lazy("Число")
        MONEY = "money", tr_lazy("Сумма")
        DAYS = "days", tr_lazy("Дни")
        BOOL = "bool", tr_lazy("Да/нет")
        STRING = "string", tr_lazy("Строка")
        DATE = "date", tr_lazy("Дата")
        LIST = "list", tr_lazy("Список")

    code = models.CharField(max_length=100, primary_key=True)
    source = models.CharField(max_length=20, choices=MetricSource.choices)
    required_sources = ArrayField(models.CharField(max_length=20, choices=Source.choices), default=list, blank=True)
    name = models.JSONField(default=i18n_default)
    description = models.JSONField(default=dict, blank=True)
    value_type = models.CharField(max_length=10, choices=ValueType.choices)
    params_schema = models.JSONField(default=dict, blank=True)
    is_deprecated = models.BooleanField(default=False)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "metric_definitions"
        ordering = ["code"]
        verbose_name = tr_lazy("Метрика")
        verbose_name_plural = tr_lazy("Каталог метрик")

    def __str__(self):
        return self.code


class VersionedModel(models.Model):
    version = models.ForeignKey(RulesetVersion, on_delete=models.CASCADE, related_name="+", verbose_name=tr_lazy("Версия"))

    class Meta:
        abstract = True


class Parameter(VersionedModel):
    class ValueType(models.TextChoices):
        NUMBER = "number", tr_lazy("Число")
        MONEY = "money", tr_lazy("Сумма")
        DAYS = "days", tr_lazy("Дни")
        BOOL = "bool", tr_lazy("Да/нет")
        STRING = "string", tr_lazy("Строка")
        LIST = "list", tr_lazy("Список")

    key = models.CharField(tr_lazy("Ключ"), max_length=64)  # BRV_AMOUNT, KATM_REPORT_VALID_DAYS ...
    value = models.JSONField(tr_lazy("Значение"))
    value_type = models.CharField(tr_lazy("Тип"), max_length=10, choices=ValueType.choices)
    description = models.TextField(tr_lazy("Описание"), blank=True)

    class Meta:
        db_table = "ruleset_parameters"
        verbose_name = tr_lazy("Параметр")
        verbose_name_plural = tr_lazy("Параметры")
        constraints = [models.UniqueConstraint(fields=["version", "key"], name="parameter_key_unique")]

    def __str__(self):
        return f"{self.key}={self.value}"


class Dictionary(VersionedModel):
    class MatchMode(models.TextChoices):
        EXACT = "exact", tr_lazy("Точное совпадение")
        CONTAINS = "contains", tr_lazy("Содержит")
        ICONTAINS = "icontains", tr_lazy("Содержит (без регистра)")
        REGEX = "regex", tr_lazy("Регулярное выражение")

    code = models.SlugField(tr_lazy("Код"), max_length=64)  # retailers, own_creditors, mib_debt_categories ...
    name = models.JSONField(tr_lazy("Название"), default=i18n_default)
    match_mode = models.CharField(tr_lazy("Сравнение"), max_length=10, choices=MatchMode.choices, default=MatchMode.EXACT)

    class Meta:
        db_table = "dictionaries"
        verbose_name = tr_lazy("Справочник")
        verbose_name_plural = tr_lazy("Справочники")
        constraints = [models.UniqueConstraint(fields=["version", "code"], name="dictionary_code_unique")]

    def __str__(self):
        return self.code


class DictionaryItem(models.Model):
    dictionary = models.ForeignKey(Dictionary, on_delete=models.CASCADE, related_name="items")
    value = models.TextField(tr_lazy("Значение"))
    label = models.CharField(tr_lazy("Подпись"), max_length=255, blank=True)
    attrs = models.JSONField(tr_lazy("Атрибуты"), default=dict, blank=True)  # {"group": "court"}

    class Meta:
        db_table = "dictionary_items"
        verbose_name = tr_lazy("Элемент справочника")
        verbose_name_plural = tr_lazy("Элементы справочника")
        constraints = [models.UniqueConstraint(fields=["dictionary", "value"], name="dictionary_item_unique")]

    def __str__(self):
        return self.label or self.value


class SourcePolicy(VersionedModel):
    """Какие источники вызывать и что делать при сбое. Все три МИБ выключены = МИБ не проверяется"""

    class OnFailure(models.TextChoices):
        MANUAL = "manual", tr_lazy("Ручная проверка")
        SKIP = "skip", tr_lazy("Пропустить")
        REJECT = "reject", tr_lazy("Отказ")
        ERROR = "error", tr_lazy("Ошибка проверки")

    source = models.CharField(tr_lazy("Источник"), max_length=20, choices=Source.choices)
    is_enabled = models.BooleanField(tr_lazy("Включён"), default=True)
    on_failure = models.CharField(tr_lazy("При сбое"), max_length=10, choices=OnFailure.choices, default=OnFailure.MANUAL)
    timeout_ms = models.PositiveIntegerField(tr_lazy("Таймаут, мс"), default=10_000)
    retries = models.PositiveSmallIntegerField(tr_lazy("Повторы"), default=0)
    order_no = models.PositiveSmallIntegerField(tr_lazy("Порядок"), default=0)
    settings = models.JSONField(tr_lazy("Настройки"), default=dict, blank=True)  # {"depends_on": "mib_debt"}, {"report_id": 177}

    class Meta:
        db_table = "source_policies"
        ordering = ["order_no"]
        verbose_name = tr_lazy("Источник")
        verbose_name_plural = tr_lazy("Источники")
        constraints = [models.UniqueConstraint(fields=["version", "source"], name="source_policy_unique")]

    def __str__(self):
        return f"{self.get_source_display()}: {tr('вкл') if self.is_enabled else tr('выкл')}"


class Rule(VersionedModel):
    """Стоп-фактор. Формат outcomes, threshold_cases и условий — docs/ARCHITECTURE.md, §4"""

    class OnMissing(models.TextChoices):
        PASS = "pass", tr_lazy("Пройдено")
        REJECT = "reject", tr_lazy("Отказ")
        MANUAL = "manual", tr_lazy("Ручная проверка")
        SKIP = "skip", tr_lazy("Пропустить")

    code = models.CharField(tr_lazy("Код"), max_length=32)  # S-6
    title = models.JSONField(tr_lazy("Название"), default=i18n_default)
    description = models.JSONField(tr_lazy("Описание"), default=dict, blank=True)
    level = models.PositiveSmallIntegerField(tr_lazy("Уровень"), null=True, blank=True, choices=[(1, "1"), (2, "2")])
    tags = ArrayField(models.CharField(max_length=32), default=list, blank=True, verbose_name=tr_lazy("Теги"))
    is_enabled = models.BooleanField(tr_lazy("Включено"), default=True)
    eval_order = models.IntegerField(tr_lazy("Порядок"), default=0)
    applies_to = models.JSONField(tr_lazy("Применяется к"), default=dict, blank=True)
    metric = models.ForeignKey(
        MetricDefinition, on_delete=models.PROTECT, null=True, blank=True, db_column="metric_code",
        related_name="rules", verbose_name=tr_lazy("Метрика"),
    )
    metric_params = models.JSONField(tr_lazy("Параметры метрики"), default=dict, blank=True)
    threshold_cases = models.JSONField(tr_lazy("Условные пороги"), default=list, blank=True)
    threshold_default = models.JSONField(tr_lazy("Порог по умолчанию"), null=True, blank=True)
    outcomes = models.JSONField(tr_lazy("Исходы"), default=list, blank=True)
    # Проверки полноты данных, после исключений: [{"when": <cond>, "result": "manual", "keep_reject": true, "reason": {...}}]
    guards = models.JSONField(tr_lazy("Проверки данных"), default=list, blank=True)
    default_result = models.CharField(
        tr_lazy("Результат по умолчанию"), max_length=10, default=FactorResult.PASS,
        choices=[(FactorResult.PASS, tr_lazy("Пройдено")), (FactorResult.REJECT, tr_lazy("Отказ")), (FactorResult.MANUAL, tr_lazy("Ручная проверка"))],
    )
    on_missing = models.CharField(tr_lazy("Нет данных"), max_length=10, choices=OnMissing.choices, default=OnMissing.MANUAL)
    short_circuit = models.BooleanField(tr_lazy("Досрочный отказ"), default=False)
    display = models.JSONField(tr_lazy("Отображение"), default=dict, blank=True)
    updated_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "rules"
        ordering = ["eval_order", "code"]
        verbose_name = tr_lazy("Правило")
        verbose_name_plural = tr_lazy("Правила")
        constraints = [models.UniqueConstraint(fields=["version", "code"], name="rule_code_unique")]

    def __str__(self):
        return self.code


class RuleException(VersionedModel):
    class Phase(models.TextChoices):
        RULE = "rule", tr_lazy("У правила")
        POST = "post", tr_lazy("После всех правил")
        FINAL = "final", tr_lazy("После проверок данных")

    class ToResult(models.TextChoices):
        EXCEPTION = "exception", tr_lazy("Исключение")
        PASS = "pass", tr_lazy("Пройдено")
        MANUAL = "manual", tr_lazy("Ручная проверка")
        REJECT = "reject", tr_lazy("Отказ")

    code = models.CharField(tr_lazy("Код"), max_length=32)  # I-6, C-1
    title = models.JSONField(tr_lazy("Название"), default=i18n_default)
    is_enabled = models.BooleanField(tr_lazy("Включено"), default=True)
    phase = models.CharField(tr_lazy("Этап"), max_length=10, choices=Phase.choices, default=Phase.RULE)
    priority = models.IntegerField(tr_lazy("Приоритет"), default=0)
    # {"rule_codes": ["S-6"]} | {"levels": [2]}, можно добавить "exception_codes": ["I-8b"]
    target = models.JSONField(tr_lazy("Цель"), default=dict)
    from_results = ArrayField(models.CharField(max_length=10), default=list, verbose_name=tr_lazy("Из результатов"))
    condition = models.JSONField(tr_lazy("Условие"), default=dict)
    to_result = models.CharField(tr_lazy("Итог"), max_length=10, choices=ToResult.choices, default=ToResult.EXCEPTION)
    annotation = models.JSONField(tr_lazy("Пояснение"), default=dict, blank=True)
    updated_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "rule_exceptions"
        ordering = ["phase", "priority"]
        verbose_name = tr_lazy("Исключение")
        verbose_name_plural = tr_lazy("Исключения")
        constraints = [models.UniqueConstraint(fields=["version", "code"], name="rule_exception_code_unique")]

    def __str__(self):
        return self.code


class VerdictPolicy(VersionedModel):
    class Badge(models.TextChoices):
        ROSE = "rose", tr_lazy("Красный")
        AMBER = "amber", tr_lazy("Жёлтый")
        BLUE = "blue", tr_lazy("Синий")
        EMERALD = "emerald", tr_lazy("Зелёный")
        ZINC = "zinc", tr_lazy("Серый")

    priority = models.IntegerField(tr_lazy("Приоритет"))
    code = models.CharField(tr_lazy("Код"), max_length=64)
    api_code = models.CharField(tr_lazy("Код в API"), max_length=64)
    title = models.JSONField(tr_lazy("Название"), default=i18n_default)
    condition = models.JSONField(tr_lazy("Условие"), default=dict)
    badge = models.CharField(tr_lazy("Цвет"), max_length=10, choices=Badge.choices, default=Badge.ZINC)
    is_enabled = models.BooleanField(tr_lazy("Включено"), default=True)

    class Meta:
        db_table = "verdict_policies"
        ordering = ["priority"]
        verbose_name = tr_lazy("Вердикт")
        verbose_name_plural = tr_lazy("Вердикты")
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="verdict_code_unique"),
            models.UniqueConstraint(fields=["version", "priority"], name="verdict_priority_unique"),
        ]

    def __str__(self):
        return f"{self.priority}: {self.api_code}"


# Модели, которые копируются вместе с версией (см. services.clone_version)
VERSIONED_MODELS = (Parameter, SourcePolicy, Rule, RuleException, VerdictPolicy)


class SimulationRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", tr_lazy("Выполняется")
        DONE = "done", tr_lazy("Готово")
        ERROR = "error", tr_lazy("Ошибка")

    version = models.ForeignKey(RulesetVersion, on_delete=models.CASCADE, related_name="simulations")
    baseline_version = models.ForeignKey(
        RulesetVersion, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    sample_filter = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    total = models.IntegerField(null=True, blank=True)
    changed = models.IntegerField(null=True, blank=True)
    summary = models.JSONField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "simulation_runs"
        ordering = ["-created_at"]
        verbose_name = tr_lazy("Симуляция")
        verbose_name_plural = tr_lazy("Симуляции")


class SimulationResult(models.Model):
    run = models.ForeignKey(SimulationRun, on_delete=models.CASCADE, related_name="results")
    verification = models.ForeignKey(
        "checks.Verification", on_delete=models.CASCADE, db_column="check_id", related_name="+"
    )
    old_verdict = models.CharField(max_length=64, blank=True)
    new_verdict = models.CharField(max_length=64, blank=True)
    factor_diff = models.JSONField(default=list)

    class Meta:
        db_table = "simulation_results"
        constraints = [models.UniqueConstraint(fields=["run", "verification"], name="simulation_result_unique")]
        indexes = [
            models.Index(
                fields=["run"], name="simulation_results_changed",
                condition=~models.Q(old_verdict=models.F("new_verdict")),
            )
        ]
