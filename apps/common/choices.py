"""Общие перечисления, которые используют несколько приложений."""
from django.db import models
from apps.common.ui import tr_lazy


class CheckMode(models.TextChoices):
    KATM_UPLOAD = "katm_upload", tr_lazy("КАТМ PDF")
    KATM_LOADER = "katm_loader", tr_lazy("КАТМ по API")
    MIB_ONLY = "mib_only", tr_lazy("Только МИБ")


class Channel(models.TextChoices):
    PORTAL = "portal", tr_lazy("Портал")
    API = "api", "API"


class ClientType(models.TextChoices):
    NEW = "new", tr_lazy("Новый")
    OLD = "old", tr_lazy("Старый")


class Source(models.TextChoices):
    MIB_DEBT = "mib_debt", tr_lazy("МИБ: долги")
    MIB_FLY_LIMIT = "mib_fly_limit", tr_lazy("МИБ: запрет на выезд")
    MIB_LOAN_HISTORY = "mib_loan_history", tr_lazy("МИБ: исполнительные производства")
    KATM_LOADER = "katm_loader", tr_lazy("КАТМ: загрузчик")
    KATM_UPLOAD = "katm_upload", tr_lazy("КАТМ: загрузка PDF")


MIB_SOURCES = (Source.MIB_DEBT, Source.MIB_FLY_LIMIT, Source.MIB_LOAN_HISTORY)


class FactorResult(models.TextChoices):
    PASS = "pass", tr_lazy("Пройдено")
    REJECT = "reject", tr_lazy("Отказ")
    MANUAL = "manual", tr_lazy("Ручная проверка")
    SKIPPED = "skipped", tr_lazy("Пропущено")
    EXCEPTION = "exception", tr_lazy("Исключение")
    NOT_APPLICABLE = "not_applicable", tr_lazy("Не применяется")


def i18n_default():
    return {"ru": "", "uz_lat": "", "uz_cyr": ""}
