from django.contrib import admin

from .models import CheckEvent, FactorResultRow, KatmReport, SourceCall, Verification


class FactorInline(admin.TabularInline):
    model = FactorResultRow
    extra = 0
    can_delete = False
    fields = ("rule_code", "level", "original_result", "result", "exception_code", "value")
    readonly_fields = fields


class SourceCallInline(admin.TabularInline):
    model = SourceCall
    extra = 0
    can_delete = False
    fields = ("source", "attempt", "status", "http_status", "duration_ms", "requested_at")
    readonly_fields = fields


class KatmReportInline(admin.TabularInline):
    model = KatmReport
    extra = 0
    can_delete = False
    fields = ("source", "file", "report_date", "subject_pinfl", "created_at", "purged_at")
    readonly_fields = fields


class EventInline(admin.TabularInline):
    model = CheckEvent
    extra = 0
    can_delete = False
    fields = ("created_at", "from_status", "to_status", "message")
    readonly_fields = fields


@admin.register(Verification)
class VerificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "organization", "check_mode", "channel", "pinfl", "branch", "status", "verdict_code")
    list_filter = ("organization", "check_mode", "channel", "status", "verdict_code", "branch")
    search_fields = ("pinfl", "request_id", "application_id")
    # Персональные данные заявки (MRZ, паспорт) в админке не показываются
    exclude = ("applicant",)
    readonly_fields = [f.name for f in Verification._meta.fields if f.name != "applicant"]
    inlines = [FactorInline, SourceCallInline, KatmReportInline, EventInline]

    def has_add_permission(self, request):
        return False
