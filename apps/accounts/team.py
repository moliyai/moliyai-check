"""«Команда» организации: филиалы, пользователи и API-ключи.

su управляет любой организацией, admin — только своей. Модераторы сюда не попадают.
"""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.audit.models import record
from apps.orgs.models import ApiClient

from .models import Branch, Role, UserProfile, is_org_admin, is_su, org_of, organizations_for
from apps.common.ui import tr, tr_lazy

User = get_user_model()
ORG_ROLES = [(Role.ADMIN, tr_lazy("Администратор — стоп-факторы, филиалы, пользователи")),
             (Role.MODERATOR, tr_lazy("Модератор — проверки клиентов")),
             (Role.AUDITOR, tr_lazy("Аудитор — только журнал действий"))]
ORG_ROLE_VALUES = (Role.ADMIN, Role.MODERATOR, Role.AUDITOR)


def team_org(request, code=None):
    """Организация страницы и проверка прав"""
    if code is None:
        organization = org_of(request.user)
        if organization is None:
            raise Http404
    else:
        organization = organizations_for(request.user).filter(code=code).first()
        if organization is None:
            raise Http404
    if not is_org_admin(request.user, organization):
        raise PermissionDenied
    return organization


def team_url(request, organization):
    from django.urls import reverse

    if is_su(request.user):
        return reverse("team_org", args=[organization.code])
    return reverse("team")


@transaction.atomic
def create_member(actor, organization, data):
    """Пользователь организации. data: username, password, first_name, last_name, role, branch"""
    if data["role"] not in ORG_ROLE_VALUES:
        raise ValidationError(tr("Роль: администратор, модератор или аудитор"))
    if data["role"] == Role.MODERATOR and data.get("branch") is None:
        raise ValidationError(tr("Модератору нужен филиал"))
    if data.get("branch") and data["branch"].organization_id != organization.pk:
        raise ValidationError(tr("Филиал другой организации"))
    user = User.objects.create_user(username=data["username"], password=data["password"],
                                    first_name=data.get("first_name", ""), last_name=data.get("last_name", ""))
    UserProfile.objects.create(user=user, organization=organization, role=data["role"], branch=data.get("branch"))
    record("create", user, user=actor, organization=organization,
           diff={"role": [None, data["role"]], "branch": [None, data["branch"].title if data.get("branch") else None]})
    return user


def team(request, code=None):
    if request.method == "POST":
        return team_action(request, code)
    organization = team_org(request, code)
    members = (UserProfile.objects.filter(organization=organization).select_related("user", "branch")
               .order_by("role", "user__username"))
    branches = Branch.objects.filter(organization=organization)
    return render(request, "accounts/team.html", {
        "organization": organization,
        "branches": [{"obj": b, "users": sum(1 for m in members if m.branch_id == b.pk)} for b in branches],
        "members": members,
        "roles": ORG_ROLES,
        "api_clients": ApiClient.objects.filter(organization=organization),
        "new_key": request.session.pop("new_api_key", None),
        "back": team_url(request, organization),
    })


@require_POST
def team_action(request, code=None):
    organization = team_org(request, code)
    action = request.POST.get("action")
    try:
        if action == "add_branch":
            title = (request.POST.get("title") or "").strip()
            if not title:
                raise ValidationError(tr("Укажите название филиала"))
            branch = Branch.objects.create(organization=organization, title=title)
            record("create", branch, user=request.user, organization=organization, diff={"title": [None, title]})
            messages.success(request, tr("Филиал «{title}» добавлен", title=title))

        elif action == "edit_branch":
            branch = get_object_or_404(Branch, pk=request.POST.get("id"), organization=organization)
            old = (branch.title, branch.is_active)
            branch.title = (request.POST.get("title") or branch.title).strip()
            branch.is_active = request.POST.get("is_active") == "on"
            branch.save()
            record("update", branch, user=request.user, organization=organization,
                   diff={"title": [old[0], branch.title], "is_active": [old[1], branch.is_active]})
            messages.success(request, tr("Филиал сохранён"))

        elif action == "add_user":
            branch_id = request.POST.get("branch") or None
            branch = get_object_or_404(Branch, pk=branch_id, organization=organization) if branch_id else None
            username = (request.POST.get("username") or "").strip()
            password = request.POST.get("password") or ""
            if not username or not password:
                raise ValidationError(tr("Логин и пароль обязательны"))
            if User.objects.filter(username__iexact=username).exists():
                raise ValidationError(tr("Такой логин уже есть"))
            validate_password(password)
            create_member(request.user, organization, {
                "username": username, "password": password, "role": request.POST.get("role"), "branch": branch,
                "first_name": (request.POST.get("first_name") or "").strip(),
                "last_name": (request.POST.get("last_name") or "").strip(),
            })
            messages.success(request, tr("Пользователь {username} добавлен", username=username))

        elif action == "edit_user":
            profile = get_object_or_404(UserProfile.objects.select_related("user"), pk=request.POST.get("id"),
                                        organization=organization)
            if profile.user_id == request.user.pk:
                raise ValidationError(tr("Свою роль и доступ меняет другой администратор"))
            branch_id = request.POST.get("branch") or None
            branch = get_object_or_404(Branch, pk=branch_id, organization=organization) if branch_id else None
            role = request.POST.get("role")
            if role not in ORG_ROLE_VALUES:
                raise ValidationError(tr("Роль: администратор, модератор или аудитор"))
            if role == Role.MODERATOR and branch is None:
                raise ValidationError(tr("Модератору нужен филиал"))
            before = {"role": profile.role, "branch": profile.branch_id, "is_active": profile.user.is_active}
            profile.role, profile.branch = role, branch
            profile.save()
            profile.user.is_active = request.POST.get("is_active") == "on"
            password = request.POST.get("password") or ""
            if password:
                validate_password(password, profile.user)
                profile.user.set_password(password)
            profile.user.save()
            after = {"role": role, "branch": branch and branch.pk, "is_active": profile.user.is_active}
            changes = {k: [before[k], v] for k, v in after.items() if before[k] != v}
            if password:
                changes["password"] = ["***", tr("новый")]
            record("update", profile.user, user=request.user, organization=organization, diff=changes)
            messages.success(request, tr("{username}: сохранено", username=profile.user.username))

        elif action == "add_key":
            name = (request.POST.get("name") or "").strip() or tr("Система заявок")
            client = ApiClient(organization=organization, name=name)
            key = client.issue_key()
            client.save()
            record("create", client, user=request.user, organization=organization, diff={"name": [None, name]})
            # Ключ показывается один раз, после редиректа
            request.session["new_api_key"] = {"name": name, "key": key}

        elif action == "toggle_key":
            client = get_object_or_404(ApiClient, pk=request.POST.get("id"), organization=organization)
            client.is_active = not client.is_active
            client.save(update_fields=["is_active"])
            record("update", client, user=request.user, organization=organization,
                   diff={"is_active": [not client.is_active, client.is_active]})
        else:
            raise Http404
    except ValidationError as e:
        for message in e.messages:
            messages.error(request, message)
    except IntegrityError:
        messages.error(request, "Такое название уже есть")
    return redirect(team_url(request, organization))
