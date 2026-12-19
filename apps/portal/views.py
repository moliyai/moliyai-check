import uuid
from urllib.parse import urlencode

from django.conf import settings
from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from apps.checks import pipeline

from apps.accounts.models import Role, can_run_checks, organizations_for, role_of
from apps.common.choices import Channel, CheckMode
from apps.common.i18n import TRANSLATIONS, get_lang

from . import forms, presenters, services

HISTORY_PAGE_SIZE = 10
# Поля, которые возвращаются в форму после ошибки (PDF выбирается заново)
KEPT_FIELDS = (
    "pinfl", "passport_series", "passport_number", "mrz", "phone_number", "address", "credit_amount",
    "credit_end_date", "client_type",
)


MODE_ICONS = {CheckMode.KATM_UPLOAD: "file-text", CheckMode.KATM_LOADER: "credit-card", CheckMode.MIB_ONLY: "shield-check"}
# Подпись вкладки, когда полная не помещается
MODE_SHORT = {CheckMode.KATM_LOADER: "mode_katm_loader"}
# Шаги хода проверки: по одному на статусы «в очереди», «МИБ и КАТМ», «расчёт», «готово» (static/js/verify.js)
MODE_STEPS = {
    CheckMode.KATM_UPLOAD: ("step_upload", "step_read_report", "step_factors", "step_result"),
    CheckMode.KATM_LOADER: ("step_request", "step_load_all", "step_factors", "step_result"),
    CheckMode.MIB_ONLY: ("step_request", "step_load_mib", "step_factors", "step_result"),
}


def mode_view(mode, t):
    label = t[f"tab_{mode}"]
    return {"code": mode, "label": label, "short": t[MODE_SHORT[mode]] if mode in MODE_SHORT else label,
            "icon": MODE_ICONS[mode], "steps": [t[key] for key in MODE_STEPS[mode]]}


def pick_org(organizations, code):
    if code:
        return next((p for p in organizations if p.code == code), None)
    return organizations[0] if organizations else None


def history_page(items, t, lang):
    return [presenters.verification_view(v, t, lang) for v in items]


def main(request):
    # Аудитор работает только с журналом действий
    if role_of(request.user) == Role.AUDITOR:
        return redirect("rules:audit")
    lang = get_lang(request)
    t = TRANSLATIONS[lang]

    # Организация пользователя; su выбирает, от имени какой организации проверять
    organizations = list(
        organizations_for(request.user).filter(is_active=True, channels__contains=[Channel.PORTAL])
    )
    requested_code = request.POST.get("org") if request.method == "POST" else request.GET.get("org")
    organization = pick_org(organizations, requested_code)
    if organization is None and request.method == "GET":
        organization = pick_org(organizations, None)
    modes = organization.ordered_check_modes() if organization else []
    active_mode = request.POST.get("mode") or request.GET.get("mode") or (modes[0] if modes else "")
    if active_mode not in modes and modes:
        active_mode = modes[0]

    error = None
    form = {}
    if request.method == "POST":
        form = {name: request.POST.get(name, "") for name in KEPT_FIELDS}
        mode = request.POST.get("mode", "")
        if not can_run_checks(request.user):
            error = "err_role_cannot_check"
        elif not organizations:
            error = "err_no_org"
        elif organization is None:
            error = "err_org_forbidden"
        elif mode not in organization.check_modes:
            error = "err_mode_forbidden"
        else:
            data, error = forms.validate(mode, request.POST, request.FILES)
            if not error:
                verification = services.create_verification(request.user, organization, mode, data)
                query = urlencode({"lang": lang, "org": organization.code, "mode": mode, "check": verification.pk})
                return redirect(f"{request.path}?{query}")
        active_mode = mode if mode in modes else active_mode

    # Результат выбранной проверки
    shown = None
    check_id = request.GET.get("check")
    if check_id:
        try:
            found = services.visible_verifications(request.user).filter(pk=uuid.UUID(check_id)).first()
        except ValueError:
            found = None
        if found:
            shown = presenters.verification_view(found, t, lang, with_sources=True)
        else:
            error = error or "check_not_found"

    items, filters = services.history(request, request.user)
    page = Paginator(items, HISTORY_PAGE_SIZE).get_page(request.GET.get("page"))

    max_mb = str(settings.KATM_PDF_MAX_SIZE // 1024 ** 2)
    context = {
        "t": t,
        "lang": lang,
        "organizations": [{"code": o.code, "name": o.name} for o in organizations],
        "organization": organization,
        "modes": [mode_view(m, t) for m in modes],
        "active_mode": active_mode,
        "form": form,
        "error": t.get(error, error).replace("{mb}", max_mb) if error else None,
        "max_file_size": settings.KATM_PDF_MAX_SIZE,
        "max_file_text": t["max_file_size"].replace("{mb}", max_mb),
        "err_file_size": t["err_file_too_large"].replace("{mb}", max_mb),
        "can_run": can_run_checks(request.user),
        "shown": shown,
        "reports": page,
        "history": history_page(page, t, lang),
        **filters,
        "MODE": CheckMode,
    }
    return render(request, "portal/main.html", context, status=400 if error and request.method == "POST" else 200)


def find_visible(user, check_id):
    try:
        pk = uuid.UUID(str(check_id))
    except ValueError:
        raise Http404
    verification = services.visible_verifications(user).filter(pk=pk).first()
    if verification is None:
        raise Http404
    return verification


@require_GET
def check_status(request, check_id):
    """Статус для автообновления страницы, пока проверка в работе"""
    verification = find_visible(request.user, check_id)
    return JsonResponse({"status": verification.status, "active": verification.is_active})


@require_POST
def retry(request, check_id):
    verification = find_visible(request.user, check_id)
    if can_run_checks(request.user):
        pipeline.restart(verification.pk)
    query = urlencode({"lang": get_lang(request), "org": verification.organization.code, "check": verification.pk})
    return redirect(f"{reverse('portal:main')}?{query}")
