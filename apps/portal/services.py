import hashlib

from django.db import transaction

from apps.accounts.models import Branch, Role, branch_of, is_su, org_of, role_of
from apps.checks.models import CheckEvent, KatmReport, Verification
from apps.common.choices import Channel


@transaction.atomic
def create_verification(user, organization, mode, data):
    """Поставить проверку портала в очередь. Обрабатывает её воркер"""
    verification = Verification.objects.create(
        channel=Channel.PORTAL,
        organization=organization,
        branch=branch_of(user),
        created_by=user,
        client_type=data["client_type"],
        pinfl=data["pinfl"],
        check_mode=mode,
        applicant=data["applicant"],
    )
    if pdf := data["pdf"]:
        digest = hashlib.sha256()
        for chunk in pdf.chunks():
            digest.update(chunk)
        pdf.seek(0)
        KatmReport.objects.create(
            verification=verification,
            source=KatmReport.Source.UPLOAD,
            client_type=data["client_type"],
            file=pdf,
            file_sha256=digest.hexdigest(),
            file_size=pdf.size,
            uploaded_by=user,
        )
    CheckEvent.objects.create(verification=verification, to_status=Verification.Status.QUEUED)
    return verification


def visible_verifications(user):
    """Проверки, которые пользователь может видеть: su — все, admin — своей организации, модератор — своего филиала"""
    qs = Verification.objects.select_related("organization", "branch", "ruleset_version")
    role = role_of(user)
    if role == Role.SU:
        return qs
    if role == Role.ADMIN:
        return qs.filter(organization=org_of(user))
    branch = branch_of(user)
    if role == Role.MODERATOR and branch:
        return qs.filter(organization=org_of(user), branch=branch)
    return qs.none()


def history(request, user):
    """Отфильтрованная история и значения фильтров для шаблона"""
    qs = visible_verifications(user)
    filters = {
        "selected_branch": (request.GET.get("branch") or "").strip(),
        "selected_org": (request.GET.get("filter_org") or "").strip(),
        "search_pinfl": (request.GET.get("search_pinfl") or "").strip(),
    }
    role = role_of(user)
    branches = []
    if role == Role.SU:
        branches = Branch.objects.select_related("organization")
        if filters["selected_org"]:
            branches = branches.filter(organization__code=filters["selected_org"])
            qs = qs.filter(organization__code=filters["selected_org"])
    elif role == Role.ADMIN:
        branches = Branch.objects.filter(organization=org_of(user))
    if branches and filters["selected_branch"].isdigit():
        qs = qs.filter(branch_id=filters["selected_branch"])
    if filters["search_pinfl"]:
        qs = qs.filter(pinfl__contains=filters["search_pinfl"])
    return qs.prefetch_related("factors"), {**filters, "branches": branches, "show_org_filter": is_su(user)}
