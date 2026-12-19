from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.accounts import team
from apps.accounts import views as accounts_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", accounts_views.LoginView.as_view(), name="login"),
    path("logout/", accounts_views.LogoutView.as_view(), name="logout"),
    path("profile/", accounts_views.profile, name="profile"),
    path("team/", team.team, name="team"),
    path("team/<slug:code>/", team.team, name="team_org"),
    path("rules/", include("apps.rules.urls")),
    path("api/v1/", include("apps.api.urls")),
    path("", include("apps.portal.urls")),
]

if settings.DEBUG:
    from django.conf.urls.static import static

    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
