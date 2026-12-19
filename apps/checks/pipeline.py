"""Пайплайн проверки: шаги, переходы статусов, ошибки, повтор, очередь.

Статус проверки — шаг, который выполнится следующим. Порядок шагов зависит от режима:
- katm_loader: МИБ → КАТМ (загрузчик + экстрактор) → расчёт. МИБ первым: досрочный отказ экономит платный запрос КАТМ;
- katm_upload: КАТМ (экстрактор) → МИБ → расчёт. ПИНФЛ для МИБ берётся из отчёта;
- mib_only:    МИБ → расчёт.
Шаг МИБ пропускается, если у организации не включён ни один запрос МИБ.
"""
import datetime
import hashlib
import logging
import os
import socket
import traceback
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.crypto import get_random_string

from apps import engine
from apps.common.choices import CheckMode, Source
from apps.common.log import PERSONAL_DATA
from apps.integrations import katm, mib
from apps.integrations.http import endpoint
from apps.rules import services as rules

from .errors import ERRORS, CheckError
from .models import CheckEvent, CheckMetric, FactorResultRow, KatmReport, SourceCall, Verification

logger = logging.getLogger(__name__)
Status = Verification.Status

ROUTES = {
    CheckMode.KATM_LOADER: (Status.MIB, Status.KATM, Status.EVALUATING),
    CheckMode.KATM_UPLOAD: (Status.KATM, Status.MIB, Status.EVALUATING),
    CheckMode.MIB_ONLY: (Status.MIB, Status.EVALUATING),
}
DEFAULT_REPORT_VALID_DAYS = 30
WORKER_ID = f"{socket.gethostname()}:{os.getpid()}"


# --- Переходы ----------------------------------------------------------------


def move(verification, status, message=""):
    CheckEvent.objects.create(verification=verification, from_status=verification.status, to_status=status,
                              message=message)
    verification.status = status


def next_status(verification, current):
    route = list(ROUTES[verification.check_mode])
    if not rules.enabled_mib_policies(verification.ruleset_version):
        route.remove(Status.MIB)
    position = route.index(current) + 1 if current in route else 0
    return route[position]


def advance(verification, current):
    move(verification, next_status(verification, current))


def finish(verification, evaluation):
    FactorResultRow.objects.filter(verification=verification).delete()
    FactorResultRow.objects.bulk_create(
        FactorResultRow(verification=verification, **factor) for factor in evaluation.factors
    )
    CheckMetric.objects.filter(verification=verification).delete()
    CheckMetric.objects.bulk_create(
        CheckMetric(verification=verification, **row) for row in getattr(evaluation, "metrics", [])
    )
    verification.verdict = evaluation.verdict
    verification.verdict_code = (evaluation.verdict or {}).get("code", "")
    verification.finished_at = timezone.now()
    move(verification, Status.DONE)


def fail(verification, code):
    message, retryable = ERRORS[code]
    # Загруженный вручную старый отчёт повтор не исправит
    if code == "katm_report_expired" and verification.check_mode == CheckMode.KATM_UPLOAD:
        retryable = False
    verification.resume_status = verification.status
    verification.error = {"code": code, "message": message, "retryable": retryable}
    verification.finished_at = timezone.now()
    move(verification, Status.ERROR, code)


# --- Шаги --------------------------------------------------------------------


def step_start(verification):
    version = rules.published_version(verification.organization)
    if version is None:
        raise CheckError("not_configured")
    verification.ruleset_version = version
    verification.started_at = timezone.now()
    if verification.check_mode == CheckMode.MIB_ONLY and not rules.enabled_mib_policies(version):
        raise CheckError("mib_disabled")
    advance(verification, Status.QUEUED)


def record_calls(verification, source, attempts, keep_response=True):
    SourceCall.objects.bulk_create(
        SourceCall(
            verification=verification,
            source=source,
            attempt=number,
            status=result.status,
            http_status=result.http_status,
            duration_ms=result.duration_ms,
            response=result.data if keep_response else None,
            error=result.error,
        )
        for number, result in enumerate(attempts, start=1)
    )


def step_mib(verification):
    policies = sorted(rules.enabled_mib_policies(verification.ruleset_version), key=lambda p: p.order_no)
    target = endpoint("mib")
    results = {}

    def run(batch):
        # Потоки не трогают БД: адрес сервиса получен заранее
        with ThreadPoolExecutor(max_workers=len(batch) or 1) as pool:
            futures = {
                p.source: pool.submit(mib.fetch, p.source, verification.pinfl, target, p.timeout_ms, p.retries)
                for p in batch
            }
            for source, future in futures.items():
                results[source] = future.result()

    independent = [p for p in policies if not p.settings.get("depends_on")]
    dependent = [p for p in policies if p.settings.get("depends_on")]
    run(independent)
    ready = []
    for policy in dependent:
        parent = results.get(policy.settings["depends_on"])
        if parent is not None and not parent[-1].ok:
            # Как в msfs: МИБ не ответил о долге — историю не запрашиваем
            results[policy.source] = [mib.CallResult("skipped", error=f"{policy.settings['depends_on']} failed")]
        else:
            ready.append(policy)
    run(ready)

    for policy in policies:
        record_calls(verification, policy.source, results[policy.source])
    failed = [p for p in policies if not results[p.source][-1].ok]
    if any(p.on_failure == p.OnFailure.ERROR for p in failed):
        raise CheckError("mib_unavailable")

    if (early := engine.stop_after_mib(verification)) is not None:
        finish(verification, early)
        return
    advance(verification, Status.MIB)


def current_report(verification):
    return verification.katm_reports.filter(purged_at__isnull=True).exclude(file="").first()


def load_report(verification, policy):
    """Запросить PDF у загрузчика и сохранить как отчёт проверки"""
    if policy and not policy.is_enabled:
        raise CheckError("katm_not_configured")
    settings_ = policy.settings if policy else {}
    result = katm.load_report(verification.pinfl, verification.applicant or {}, settings_.get("report_id"),
                              policy.timeout_ms if policy else None)
    record_calls(verification, Source.KATM_LOADER, [result], keep_response=False)
    if result.status == "skipped":
        raise CheckError("katm_not_configured")
    if result.status == "frozen":
        raise CheckError("katm_frozen")
    if result.status == "http_error":
        if result.http_status in (401, 403):
            raise CheckError("katm_not_configured")
        raise CheckError("katm_rejected" if result.http_status < 500 else "katm_unavailable")
    if not result.ok:
        raise CheckError("katm_unavailable")
    report = KatmReport(
        verification=verification,
        source=KatmReport.Source.LOADER,
        client_type=verification.client_type,
        file_sha256=hashlib.sha256(result.content).hexdigest(),
        file_size=len(result.content),
    )
    report.file.save(f"{get_random_string(32)}.pdf", ContentFile(result.content), save=False)
    report.save()
    return report


def parse_date(value):
    text = str(value or "")[:10].strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def step_katm(verification):
    policies = rules.source_policies(verification.ruleset_version)
    report = current_report(verification)
    if report is None:
        if verification.check_mode != CheckMode.KATM_LOADER:
            # Файл загрузки удалён ретенцией: нужен новый PDF
            raise CheckError("katm_unavailable")
        report = load_report(verification, policies.get(Source.KATM_LOADER))

    try:
        with report.file.open("rb") as f:
            content = f.read()
    except FileNotFoundError as e:
        raise CheckError("katm_unavailable") from e

    upload_policy = policies.get(Source.KATM_UPLOAD)
    result = katm.extract(content, upload_policy.timeout_ms if upload_policy else None)
    record_calls(verification, "katm_extractor", [result])
    if result.status == "skipped":
        raise CheckError("katm_not_configured")
    if not result.ok:
        raise CheckError("katm_parse_failed")

    data = result.data
    metadata = data.get("report_metadata") or {}
    subject_pinfl = str((data.get("credit_information_subject") or {}).get("personal_id_number") or "")
    report.extracted = data
    report.subject_pinfl = subject_pinfl[:14]
    report.report_date = parse_date(metadata.get("report_date"))
    report.report_type_code = metadata.get("report_type_code") if isinstance(metadata.get("report_type_code"), int) else None
    report.save()

    if verification.check_mode == CheckMode.KATM_UPLOAD:
        if not (len(subject_pinfl) == 14 and subject_pinfl.isdigit()):
            raise CheckError("no_pinfl_in_report")
        verification.pinfl = subject_pinfl
    elif subject_pinfl != verification.pinfl:
        raise CheckError("pinfl_mismatch")

    if report.report_date is None:
        # Без даты срок действия отчёта не проверить
        raise CheckError("katm_parse_failed")
    valid_days = rules.parameter(verification.ruleset_version, "KATM_REPORT_VALID_DAYS", DEFAULT_REPORT_VALID_DAYS)
    if (timezone.localdate() - report.report_date).days > int(valid_days):
        raise CheckError("katm_report_expired")
    advance(verification, Status.KATM)


def step_evaluate(verification):
    finish(verification, engine.evaluate(verification))


STEPS = {
    Status.QUEUED: step_start,
    Status.MIB: step_mib,
    Status.KATM: step_katm,
    Status.EVALUATING: step_evaluate,
}


# --- Повтор ------------------------------------------------------------------


def restart(verification_id):
    """Продолжить проверку, упавшую с ошибкой, которую можно повторить. True — перезапущена"""
    with transaction.atomic():
        verification = Verification.objects.select_for_update().filter(pk=verification_id, status=Status.ERROR).first()
        if not verification or not (verification.error or {}).get("retryable"):
            return False
        code = verification.error["code"]
        if code in ("katm_unavailable", "katm_report_expired") and verification.check_mode == CheckMode.KATM_LOADER:
            # Нужен новый отчёт: старый выводится из оборота
            verification.katm_reports.filter(purged_at__isnull=True).update(purged_at=timezone.now())
        resume = verification.resume_status or Status.QUEUED
        verification.error = None
        verification.finished_at = None
        verification.attempts += 1
        move(verification, resume, "restart")
        verification.save()
        return True


# --- Загрузка отчёта по API --------------------------------------------------

PDF_ERRORS = ("katm_unavailable", "katm_frozen", "katm_rejected", "katm_not_configured", "katm_parse_failed",
              "katm_report_expired", "pinfl_mismatch", "no_pinfl_in_report")


def waits_for_pdf(verification):
    if verification.status == Status.AWAITING_PDF:
        return True
    return verification.status == Status.ERROR and (verification.error or {}).get("code") in PDF_ERRORS


def accept_pdf(verification_id, content, client_type, user=None):
    """Продолжить проверку с загруженным PDF. False — проверка не ждёт отчёта"""
    with transaction.atomic():
        verification = Verification.objects.select_for_update().filter(pk=verification_id).first()
        if verification is None or not waits_for_pdf(verification):
            return False
        # Прежние отчёты выводятся из оборота: считается новый
        verification.katm_reports.filter(purged_at__isnull=True).update(purged_at=timezone.now())
        report = KatmReport(
            verification=verification, source=KatmReport.Source.UPLOAD, client_type=client_type,
            file_sha256=hashlib.sha256(content).hexdigest(), file_size=len(content), uploaded_by=user,
        )
        report.file.save(f"{get_random_string(32)}.pdf", ContentFile(content), save=False)
        report.save()
        verification.client_type = client_type
        verification.error = None
        verification.finished_at = None
        if verification.status == Status.AWAITING_PDF:
            move(verification, Status.QUEUED, "pdf uploaded")
        else:
            verification.attempts += 1
            move(verification, Status.KATM, "pdf uploaded")
        verification.save()
        return True


# --- Очередь -----------------------------------------------------------------


def check_timeout():
    return datetime.timedelta(seconds=settings.CHECK_TIMEOUT_SECONDS)


def expire_overdue():
    """Завершить проверки, которые висят слишком долго, например пока воркер не работал"""
    with transaction.atomic():
        overdue = (
            Verification.objects.select_for_update(skip_locked=True)
            .filter(status__in=Verification.ACTIVE)
            .annotate(since=Coalesce("started_at", "created_at"))
            .filter(since__lt=timezone.now() - check_timeout())
        )
        for verification in overdue:
            fail(verification, "internal")
            verification.save()


def log_failure(verification):
    text = f"Check {verification.pk} failed at {verification.status}\n{traceback.format_exc()}"
    logger.error("%s", PERSONAL_DATA.sub("***", text))


def process_next():
    """Выполнить один шаг самой старой активной проверки. False — делать нечего"""
    expire_overdue()
    with transaction.atomic():
        # Блокировка строки держится весь шаг: если процесс упадёт, БД снимет её и шаг подхватит другой воркер
        verification = (
            Verification.objects.select_for_update(skip_locked=True)
            .filter(status__in=Verification.ACTIVE)
            .order_by("created_at")
            .first()
        )
        if verification is None:
            return False
        verification.locked_by, verification.locked_at = WORKER_ID, timezone.now()
        try:
            with transaction.atomic():
                try:
                    STEPS[verification.status](verification)
                except CheckError as e:
                    fail(verification, e.code)
                verification.save()
        except Exception:
            log_failure(verification)
            verification.refresh_from_db()
            fail(verification, "internal")
            verification.save()
    if verification.status in (Status.DONE, Status.ERROR):
        logger.info("Check %s: %s", verification.pk, verification.verdict_code or (verification.error or {}).get("code") or "done")
    return True


def run_until_idle(limit=100):
    """Обработать очередь до конца (тесты, разовый запуск)"""
    for _ in range(limit):
        if not process_next():
            return
