from django.contrib import admin, messages

from .models import ApiClient, Integration, Organization


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "type", "contract_number", "check_modes", "require_review", "is_active")
    list_filter = ("type", "is_active", "require_review")
    search_fields = ("name", "code", "contract_number")
    readonly_fields = ("created_by", "created_at")


@admin.register(ApiClient)
class ApiClientAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "key_prefix", "is_active", "last_used_at")
    list_filter = ("organization",)
    readonly_fields = ("key_prefix", "created_at", "last_used_at")
    actions = ["regenerate_key"]

    def save_model(self, request, obj, form, change):
        if not change:
            key = obj.issue_key()
            messages.warning(request, f"Ключ API (показывается один раз): {key}")
        super().save_model(request, obj, form, change)

    @admin.action(description="Выпустить новый ключ")
    def regenerate_key(self, request, queryset):
        for client in queryset:
            key = client.issue_key()
            client.save(update_fields=["key_prefix", "key_hash"])
            messages.warning(request, f"{client.name}: новый ключ (показывается один раз): {key}")


@admin.register(Integration)
class IntegrationAdmin(admin.ModelAdmin):
    list_display = ("code", "base_url", "timeout_ms", "is_enabled", "updated_at")
    readonly_fields = ("updated_by", "updated_at")

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
