from .i18n import TRANSLATIONS, get_lang


def i18n(request):
    from apps.accounts.models import Role, can_view_rules, role_of

    # Страницы могут передать свои t и lang, они перекрывают эти
    lang = get_lang(request)
    user = getattr(request, "user", None)
    return {
        "t": TRANSLATIONS[lang],
        "lang": lang,
        "show_rules_link": bool(user and can_view_rules(user)),
        "show_team_link": bool(user and role_of(user) == Role.ADMIN),
        "is_auditor": bool(user and role_of(user) == Role.AUDITOR),
    }
