from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils.decorators import method_decorator

from apps.common.i18n import TRANSLATIONS, get_lang
from apps.portal import presenters, services

from .models import Role, is_org_admin, org_of, organizations_for, role_of


@method_decorator(login_not_required, name="dispatch")
class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_invalid(self, form):
        response = super().form_invalid(form)
        response.status_code = 401
        return response


class LogoutView(auth_views.LogoutView):
    pass


ROLE_LABELS = {Role.SU: "role_su", Role.ADMIN: "role_admin", Role.MODERATOR: "role_moderator",
               Role.AUDITOR: "role_auditor"}


def profile(request):
    """Личный кабинет: кто я, где работаю, история проверок"""
    lang = get_lang(request)
    t = TRANSLATIONS[lang]
    items, filters = services.history(request, request.user)
    page = Paginator(items, 10).get_page(request.GET.get("page"))
    role = role_of(request.user)
    organization = org_of(request.user)
    return render(request, "accounts/profile.html", {
        "t": t,
        "lang": lang,
        "role": role,
        "role_label": t.get(ROLE_LABELS.get(role, ""), ""),
        "organization": organization,
        "can_manage_team": bool(organization) and is_org_admin(request.user, organization),
        "reports": page,
        "history": [presenters.verification_view(v, t, lang) for v in page],
        "organizations": [{"code": o.code, "name": o.name} for o in organizations_for(request.user)],
        **filters,
    })
