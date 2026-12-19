from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Branch, UserProfile

User = get_user_model()


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("title", "organization", "is_active", "created_at")
    list_filter = ("organization", "is_active")
    search_fields = ("title",)


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False


admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [UserProfileInline]
    list_display = ("username", "first_name", "last_name", "role", "organization", "branch", "is_active")
    list_select_related = ("profile__organization", "profile__branch")
    list_filter = ("profile__role", "profile__organization", "is_active")

    @admin.display(description="Роль")
    def role(self, user):
        profile = getattr(user, "profile", None)
        return profile.get_role_display() if profile else ("su" if user.is_superuser else "—")

    @admin.display(description="Организация")
    def organization(self, user):
        profile = getattr(user, "profile", None)
        return profile.organization if profile and profile.organization else "—"

    @admin.display(description="Филиал")
    def branch(self, user):
        profile = getattr(user, "profile", None)
        return profile.branch if profile and profile.branch else "—"
