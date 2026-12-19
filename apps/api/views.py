"""REST API v1 для систем заявок. Авторизация: Authorization: Bearer <ключ API-клиента>."""
import hashlib
import json
import logging
import re
import traceback
from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.db import IntegrityError, transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from apps.checks import pipeline
from apps.checks.models import CheckEvent, Verification
from apps.common.choices import Channel, CheckMode, ClientType
from apps.common.log import PERSONAL_DATA
from apps.portal import forms as portal_forms
from apps.orgs.models import ApiClient

from . import serializers

logger = logging.getLogger(__name__)

REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
LOADER_FIELDS = ("doc_series", "doc_number", "mrz", "phone", "address", "amount", "credit_end_date")
# Ключ ошибки портала → поле API и текст
FIELD_ERRORS = {
    "err_pinfl_length": ("pinfl", "14 цифр"),
    "err_passport_series": ("doc_series", "2 заглавные латинские буквы"),
    "err_passport_number": ("doc_number", "7 цифр"),
    "err_mrz_format": ("mrz", "3 строки по 30 символов или 2 по 44, A-Z, 0-9 и <, через \\n"),
    "err_mrz_check_digit": ("mrz", "контрольные цифры не сходятся"),
    "err_mrz_document": ("mrz", "номер документа не совпадает с doc_series + doc_number"),
    "err_mrz_pinfl": ("mrz", "ПИНФЛ в MRZ не совпадает с pinfl"),
    "err_phone_number": ("phone", "998 и 9 цифр без +"),
    "err_address": ("address", "от 3 до 255 символов"),
    "err_credit_amount": ("amount", "число больше 0, до 2 знаков после точки"),
    "err_credit_end_date": ("credit_end_date", "YYYY-MM-DD, не раньше сегодня"),
}


def error(status, code, message, **extra):
    return JsonResponse({"error": {"code": code, "message": message, **extra}}, status=status,
                        json_dumps_params={"ensure_ascii": False})


def ok(data, status=200):
    return JsonResponse(data, status=status, json_dumps_params={"ensure_ascii": False})


def api_view(*methods):
    def decorate(view):
        @csrf_exempt
        @login_not_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            header = request.headers.get("Authorization", "")
            client = ApiClient.by_key(header[7:].strip()) if header.startswith("Bearer ") else None
            if client is None:
                return error(401, "unauthorized", "Нужен заголовок Authorization: Bearer <ключ>")
            if request.method not in methods:
                return error(405, "method_not_allowed", f"Разрешено: {', '.join(methods)}")
            if Channel.API not in client.organization.channels:
                return error(403, "forbidden", "Для организации API не подключён")
            ApiClient.objects.filter(pk=client.pk).update(last_used_at=timezone.now())
            request.api_client = client
            try:
                return view(request, *args, **kwargs)
            except Exception:
                logger.error("API failure %s %s\n%s", request.method, request.path,
                             PERSONAL_DATA.sub("***", traceback.format_exc()))
                return error(500, "internal", "Внутренняя ошибка")
        return wrapper
    return decorate


def own_check(request, request_id):
    return (
        Verification.objects.select_related("organization", "ruleset_version")
        .filter(request_id=request_id, organization=request.api_client.organization, channel=Channel.API)
        .first()
    )


# --- Справочная информация -----------------------------------------------------


@api_view("GET")
def organization(request):
    """Организация ключа и её способы проверки"""
    org = request.api_client.organization
    return ok({"code": org.code, "name": org.name, "type": org.type, "check_modes": org.ordered_check_modes(),
               "api_enabled": Channel.API in org.channels})


# --- Создание и статус -------------------------------------------------------


def validate(body, client):
    """(данные, {поле: ошибка})"""
    errors = {}
    request_id = str(body.get("request_id") or "")
    if not REQUEST_ID.fullmatch(request_id):
        errors["request_id"] = "1–64 символа A-Z a-z 0-9 _ -"

    organization = client.organization

    mode = body.get("check_mode") or CheckMode.KATM_LOADER
    if mode not in CheckMode.values:
        errors["check_mode"] = f"одно из: {', '.join(CheckMode.values)}"
    elif organization and mode not in organization.check_modes:
        errors["check_mode"] = f"доступны: {', '.join(organization.ordered_check_modes())}"

    client_type = body.get("client_type") or ClientType.NEW
    if client_type not in ClientType.values:
        errors["client_type"] = "new или old"

    application_id = body.get("application_id")
    if application_id is not None and not (isinstance(application_id, int) and application_id > 0):
        errors["application_id"] = "целое число больше 0"

    pinfl = str(body.get("pinfl") or "")
    applicant = None
    if mode == CheckMode.KATM_LOADER:
        fields = {"pinfl": pinfl, **{name: str(body.get(name) or "").strip() for name in LOADER_FIELDS}}
        fields["doc_series"] = fields["doc_series"].upper()
        fields["phone"] = fields["phone"].lstrip("+")
        fields["mrz"] = portal_forms.normalize_mrz(fields["mrz"])
        missing = [name for name in LOADER_FIELDS if not fields[name]]
        for name in missing:
            errors[name] = "обязательное поле"
        if not missing:
            if key := portal_forms.loader_error(fields):
                field, message = FIELD_ERRORS.get(key, ("pinfl", key))
                errors.setdefault(field, message)
        applicant = {k: v for k, v in fields.items() if k != "pinfl"}
    if mode != CheckMode.KATM_UPLOAD and not portal_forms.PINFL.fullmatch(pinfl):
        errors.setdefault("pinfl", "14 цифр")
    if mode == CheckMode.KATM_UPLOAD:
        # ПИНФЛ берётся из загруженного отчёта
        pinfl = ""

    data = {
        "request_id": request_id, "organization": organization, "check_mode": mode, "client_type": client_type,
        "application_id": application_id, "pinfl": pinfl, "applicant": applicant,
    }
    return data, errors


def body_hash(data):
    canonical = {k: (v.code if k == "organization" else v) for k, v in data.items()}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@api_view("POST", "GET")
def checks(request):
    if request.method == "GET":
        return error(405, "method_not_allowed", "Статус: GET /api/v1/checks/{request_id}")
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return error(400, "validation_error", "Тело запроса должно быть JSON")
    if not isinstance(body, dict):
        return error(400, "validation_error", "Тело запроса должно быть объектом JSON")
    data, errors = validate(body, request.api_client)
    if errors:
        return error(400, "validation_error", "Ошибка в полях", fields=errors)

    digest = body_hash(data)
    existing = Verification.objects.filter(request_id=data["request_id"]).first()
    if existing:
        if existing.organization_id != request.api_client.organization_id or existing.body_hash != digest:
            return error(409, "conflict", "request_id уже использован с другими данными")
        if existing.status == Verification.Status.ERROR and pipeline.restart(existing.pk):
            existing.refresh_from_db()
            return ok({"request_id": existing.request_id, "id": str(existing.pk), "status": existing.status}, 202)
        return ok(serializers.check(own_check(request, existing.request_id)))

    status = Verification.Status.AWAITING_PDF if data["check_mode"] == CheckMode.KATM_UPLOAD else Verification.Status.QUEUED
    try:
        with transaction.atomic():
            verification = Verification.objects.create(
                channel=Channel.API, request_id=data["request_id"], api_client=request.api_client,
                application_id=data["application_id"], organization=data["organization"], client_type=data["client_type"],
                pinfl=data["pinfl"], check_mode=data["check_mode"], applicant=data["applicant"], body_hash=digest,
                status=status,
            )
            CheckEvent.objects.create(verification=verification, to_status=status, message="api")
    except IntegrityError:
        return error(409, "conflict", "request_id уже использован")
    return ok({"request_id": verification.request_id, "id": str(verification.pk), "status": verification.status}, 202)


@api_view("GET")
def check_detail(request, request_id):
    verification = own_check(request, request_id)
    if verification is None:
        return error(404, "not_found", "Проверка не найдена")
    return ok(serializers.check(verification))


@api_view("GET")
def check_raw(request, request_id):
    verification = own_check(request, request_id)
    if verification is None:
        return error(404, "not_found", "Проверка не найдена")
    return ok(serializers.raw(verification))


@api_view("PUT", "GET")
def check_pdf(request, request_id):
    verification = own_check(request, request_id)
    if verification is None:
        return error(404, "not_found", "Проверка не найдена")

    if request.method == "GET":
        report = verification.katm_reports.filter(purged_at__isnull=True).exclude(file="").first()
        if report is None:
            return error(404, "not_found", "PDF нет или он уже удалён (хранится 30 дней)")
        return FileResponse(report.file.open("rb"), content_type="application/pdf",
                            filename=f"katm_{verification.request_id}.pdf")

    client_type = request.GET.get("client_type")
    if client_type not in ClientType.values:
        return error(400, "validation_error", "Ошибка в полях", fields={"client_type": "new или old в строке запроса"})
    if int(request.headers.get("Content-Length") or 0) > settings.KATM_PDF_MAX_SIZE:
        return error(413, "too_large", "PDF больше 15 МБ")
    content = request.body
    if not content.startswith(b"%PDF-"):
        return error(400, "validation_error", "Ошибка в полях", fields={"body": "тело запроса — файл PDF"})
    if not pipeline.accept_pdf(verification.pk, content, client_type):
        return error(409, "conflict", "Проверка не ждёт отчёта КАТМ")
    verification.refresh_from_db()
    return ok({"request_id": verification.request_id, "id": str(verification.pk), "status": verification.status}, 202)
