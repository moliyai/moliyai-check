from django.urls import reverse

from .i18n import TRANSLATIONS, get_lang


def i18n(request):
    from apps.accounts.models import Role, can_view_audit, can_view_rules, role_of

    # Страницы могут передать свои t и lang, они перекрывают эти
    lang = get_lang(request)
    t = TRANSLATIONS[lang]
    user = getattr(request, "user", None)
    role = role_of(user)

    # Разделы в шапке. «Команда» есть только у admin: su открывает её со страницы организации
    nav = []
    if role == Role.ADMIN:
        nav.append({"code": "team", "url": reverse("team"), "label": t["nav_team"], "icon": "users"})
    if can_view_rules(user):
        nav.append({"code": "rules", "url": reverse("rules:index"), "label": t["nav_rules"], "icon": "sliders-horizontal"})
    if can_view_audit(user):
        nav.append({"code": "audit", "url": reverse("rules:audit"), "label": t["nav_audit"], "icon": "history"})

    match = getattr(request, "resolver_match", None)
    name = match.view_name if match else ""
    active = ""
    if name == "rules:audit":
        active = "audit"
    elif name in ("team", "team_org"):
        active = "team" if role == Role.ADMIN else "rules"
    elif name.startswith("rules:"):
        active = "rules"
    return {
        "t": t,
        "lang": lang,
        "nav_items": nav,
        "nav_active": active,
        "is_su": role == Role.SU,
        "is_auditor": role == Role.AUDITOR,
    }
