"""OpenAPI 3.1 для API v1 и страница документации без внешних ассетов.

Спецификацию можно открыть в Swagger Editor, Postman или Insomnia: GET /api/v1/openapi.json.
"""
from django.contrib.auth.decorators import login_not_required
from django.http import JsonResponse
from django.shortcuts import render

from apps.common.choices import CheckMode, ClientType
from apps.common.ui import tr, tr_lazy

I18N = {"type": "object", "properties": {"ru": {"type": "string"}, "uz_lat": {"type": "string"},
                                         "uz_cyr": {"type": "string"}}}
ERROR = {
    "type": "object",
    "properties": {"error": {"type": "object", "required": ["code", "message"], "properties": {
        "code": {"type": "string", "enum": ["validation_error", "unauthorized", "forbidden", "not_found", "method_not_allowed",
                                            "conflict", "too_large", "internal"]},
        "message": {"type": "string"},
        "fields": {"type": "object", "additionalProperties": {"type": "string"},
                   "description": tr_lazy("Только у 400 validation_error")},
    }}},
}
STATUSES = ["queued", "mib", "katm", "evaluating", "done", "error", "awaiting_pdf"]
CHECK_ERRORS = ["not_configured", "mib_disabled", "mib_unavailable", "katm_not_configured", "katm_unavailable",
                "katm_frozen", "katm_rejected", "katm_parse_failed", "katm_report_expired", "pinfl_mismatch",
                "no_pinfl_in_report", "internal"]

ACCEPTED = {
    "type": "object",
    "properties": {"request_id": {"type": "string"}, "id": {"type": "string", "format": "uuid"},
                   "status": {"type": "string", "enum": STATUSES}},
}

CHECK = {
    "type": "object",
    "properties": {
        "request_id": {"type": "string"},
        "id": {"type": "string", "format": "uuid"},
        "application_id": {"type": ["integer", "null"]},
        "organization": {"type": "string"},
        "check_mode": {"type": "string", "enum": CheckMode.values},
        "client_type": {"type": "string", "enum": ClientType.values},
        "status": {"type": "string", "enum": STATUSES,
                   "description": tr_lazy("queued, mib, katm, evaluating — в работе; done — готово; error — ошибка; "
                                  "awaiting_pdf — ждёт PUT katm.pdf")},
        "created_at": {"type": "string", "format": "date-time"},
        "finished_at": {"type": ["string", "null"], "format": "date-time"},
        "ruleset_version": {"type": ["integer", "null"], "description": tr_lazy("Версия стоп-факторов организации, по которой считалось")},
        "verdict": {"type": ["object", "null"], "properties": {
            "code": {"type": "string", "description": tr_lazy("Код вердикта из настроек организации. В шаблоне msfs: hard_reject, "
                                                     "underwriter, manual_review, possible_old_client, "
                                                     "approved_by_exception, clean")},
            "title": I18N,
            "reasons": {"type": "array", "items": {"type": "string"}},
        }},
        "factors": {"type": "array", "items": {"type": "object", "properties": {
            "code": {"type": "string", "example": "S-6"},
            "level": {"type": ["integer", "null"]},
            "result": {"type": "string", "enum": ["pass", "reject", "manual", "skipped", "exception"]},
            "original_result": {"type": "string", "description": tr_lazy("До исключений и проверок данных")},
            "exception": {"type": ["string", "null"], "example": "I-6"},
            "title": I18N, "value": I18N, "threshold": {**I18N, "type": ["object", "null"]},
            "reason": {**I18N, "type": ["object", "null"]},
        }}, "description": tr_lazy("Столько, сколько правил включено у организации и применимо к проверке")},
        "own_history": {"type": ["object", "null"], "properties": {
            "closed_clean": {"type": "integer"}, "open_debt": {"type": "number"},
            "overdue_30d_12m": {"type": "boolean"}}},
        "katm": {"type": ["object", "null"], "properties": {
            "source": {"type": "string", "enum": ["loader", "upload"]},
            "report_date": {"type": ["string", "null"], "format": "date"},
            "report_type": {"type": ["integer", "null"]},
            "uploaded_at": {"type": "string", "format": "date-time"},
            "has_pdf": {"type": "boolean", "description": tr_lazy("PDF хранится 30 дней")}}},
        "error": {"type": ["object", "null"], "properties": {
            "code": {"type": "string", "enum": CHECK_ERRORS},
            "message": I18N,
            "retryable": {"type": "boolean", "description": tr_lazy("true — повторный POST с тем же телом перезапустит проверку")},
        }},
    },
}

CREATE = {
    "type": "object",
    "required": ["request_id"],
    "properties": {
        "request_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$",
                       "description": tr_lazy("Ключ идемпотентности. Тот же id с другим телом — 409")},
        "check_mode": {"type": "string", "enum": CheckMode.values, "default": "katm_loader"},
        "client_type": {"type": "string", "enum": ClientType.values, "default": "new"},
        "application_id": {"type": "integer", "minimum": 1},
        "pinfl": {"type": "string", "pattern": "^[0-9]{14}$", "description": tr_lazy("Не нужен для katm_upload")},
        "doc_series": {"type": "string", "pattern": "^[A-Z]{2}$", "description": "katm_loader"},
        "doc_number": {"type": "string", "pattern": "^[0-9]{7}$", "description": "katm_loader"},
        "mrz": {"type": "string", "description": tr_lazy("katm_loader: 3×30 или 2×44 символа через \\n, ICAO 9303")},
        "phone": {"type": "string", "pattern": "^998[0-9]{9}$", "description": "katm_loader"},
        "address": {"type": "string", "minLength": 3, "maxLength": 255, "description": "katm_loader"},
        "amount": {"type": "string", "example": "4030800.00", "description": tr_lazy("katm_loader, сум")},
        "credit_end_date": {"type": "string", "format": "date", "description": "katm_loader"},
    },
}


def response(description, schema=None):
    body = {"description": description}
    if schema:
        body["content"] = {"application/json": {"schema": schema}}
    return body


ERRORS = {
    "400": response(tr_lazy("Ошибка в полях"), ERROR), "401": response(tr_lazy("Нет ключа или он неверный"), ERROR),
    "404": response(tr_lazy("Проверки нет или она чужая"), ERROR), "500": response(tr_lazy("Внутренняя ошибка"), ERROR),
}
REQUEST_ID_PARAM = {"name": "request_id", "in": "path", "required": True, "schema": {"type": "string"}}


def spec(server="/api/v1"):
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Automated Onboarding API",
            "version": "1.0.0",
            "description": (
                tr("Проверка клиента по КАТМ и МИБ по стоп-факторам организации. Проверка асинхронная: POST создаёт её, "
                "GET возвращает статус и результат. Опрашивайте GET раз в 2–3 секунды, пока status не done или error.\n\n"
                "Режимы: katm_loader — отчёт КАТМ запрашивается по реквизитам; katm_upload — после POST отправьте "
                "PDF через PUT katm.pdf; mib_only — только МИБ.\n\n"
                "После ошибок КАТМ (katm_*, pinfl_mismatch) можно загрузить PDF вручную через PUT katm.pdf.")
            ),
        },
        "servers": [{"url": server}],
        "security": [{"bearer": []}],
        "components": {
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer",
                                           "description": tr("API-ключ организации (выпускает администратор организации на странице «Команда»)")}},
            "schemas": {"Check": CHECK, "CreateCheck": CREATE, "Accepted": ACCEPTED, "Error": ERROR},
        },
        "paths": {
            "/organization": {"get": {
                "summary": tr("Организация ключа и её способы проверки"),
                "responses": {"200": response(tr("Организация"), {"type": "object", "properties": {
                    "code": {"type": "string"}, "name": {"type": "string"},
                    "type": {"type": "string", "enum": ["bank", "mfo", "bnpl", "other"]},
                    "check_modes": {"type": "array", "items": {"type": "string", "enum": CheckMode.values}},
                    "api_enabled": {"type": "boolean"}}}), "401": ERRORS["401"]},
            }},
            "/checks": {"post": {
                "summary": tr("Создать проверку (или перезапустить после ошибки с retryable)"),
                "requestBody": {"required": True, "content": {"application/json": {
                    "schema": {"$ref": "#/components/schemas/CreateCheck"}}}},
                "responses": {
                    "202": response(tr("Создана или перезапущена"), {"$ref": "#/components/schemas/Accepted"}),
                    "200": response(tr("Уже есть с тем же телом — текущее состояние"), {"$ref": "#/components/schemas/Check"}),
                    "409": response(tr("request_id уже использован с другим телом"), ERROR),
                    **{k: v for k, v in ERRORS.items() if k != "404"},
                },
            }},
            "/checks/{request_id}": {"get": {
                "summary": tr("Статус и результат"), "parameters": [REQUEST_ID_PARAM],
                "responses": {"200": response(tr("Проверка"), {"$ref": "#/components/schemas/Check"}), **ERRORS},
            }},
            "/checks/{request_id}/katm.pdf": {
                "put": {
                    "summary": tr("Загрузить PDF отчёта КАТМ (до 15 МБ)"),
                    "parameters": [REQUEST_ID_PARAM, {"name": "client_type", "in": "query", "required": True,
                                                      "schema": {"type": "string", "enum": ClientType.values}}],
                    "requestBody": {"required": True, "content": {"application/pdf": {
                        "schema": {"type": "string", "format": "binary"}}}},
                    "responses": {
                        "202": response(tr("Принят, проверка продолжается"), {"$ref": "#/components/schemas/Accepted"}),
                        "409": response(tr("Проверка не ждёт отчёта"), ERROR),
                        "413": response(tr("Больше 15 МБ"), ERROR), **ERRORS,
                    },
                },
                "get": {
                    "summary": tr("Скачать PDF отчёта (хранится 30 дней)"), "parameters": [REQUEST_ID_PARAM],
                    "responses": {"200": {"description": "PDF", "content": {"application/pdf": {}}}, **ERRORS},
                },
            },
            "/checks/{request_id}/raw": {"get": {
                "summary": tr("Исходные ответы МИБ и JSON отчёта КАТМ"), "parameters": [REQUEST_ID_PARAM],
                "responses": {"200": response(tr("Ответы источников"), {"type": "object", "properties": {
                    "mib": {"type": "object"}, "katm": {"type": ["object", "null"]}}}), **ERRORS},
            }},
        },
    }


@login_not_required
def openapi_json(request):
    return JsonResponse(spec(request.build_absolute_uri("/api/v1").rstrip("/")),
                        json_dumps_params={"ensure_ascii": False, "indent": 2})


def flatten(schema, components, depth=0):
    """Поля схемы для таблицы на странице документации"""
    if "$ref" in schema:
        schema = components[schema["$ref"].split("/")[-1]]
    rows = []
    for name, field in (schema.get("properties") or {}).items():
        kind = field.get("type", "object")
        kind = " | ".join(kind) if isinstance(kind, list) else kind
        details = str(field.get("description", ""))
        if "enum" in field:
            details = (details + " " if details else "") + tr("Значения: {items}", items=", ".join(map(str, field["enum"])))
        if "pattern" in field:
            details = (details + " " if details else "") + tr("Формат: {pattern}", pattern=field['pattern'])
        rows.append({"name": name, "type": kind, "details": details, "depth": depth,
                     "required": name in schema.get("required", [])})
        if field.get("properties"):
            rows += flatten(field, components, depth + 1)
        elif field.get("items", {}).get("properties"):
            rows += flatten(field["items"], components, depth + 1)
    return rows


@login_not_required
def docs_page(request):
    data = spec(request.build_absolute_uri("/api/v1").rstrip("/"))
    components = data["components"]["schemas"]
    endpoints = []
    for path, methods in data["paths"].items():
        for method, operation in methods.items():
            body = (operation.get("requestBody") or {}).get("content", {})
            body_schema = (body.get("application/json") or {}).get("schema")
            endpoints.append({
                "method": method.upper(), "path": path, "summary": operation["summary"],
                "parameters": operation.get("parameters", []),
                "body": flatten(body_schema, components) if body_schema else None,
                "pdf_body": "application/pdf" in body,
                "responses": [{"code": code, "description": r["description"]} for code, r in operation["responses"].items()],
            })
    return render(request, "api/docs.html", {
        "info": data["info"], "server": data["servers"][0]["url"], "endpoints": endpoints,
        "check_fields": flatten(components["Check"], components),
    })
