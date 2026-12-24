from django.contrib import admin

from .models import Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "company_name",
        "source",
        "remote_type",
        "seniority",
        "posted_at",
        "is_active",
        "duplicate_of",
    )
    list_filter = ("source", "is_active", "remote_type", "seniority", "employment_type")
    search_fields = ("title", "company_name", "external_id", "fingerprint")
    date_hierarchy = "posted_at"
    raw_id_fields = ("duplicate_of",)
    readonly_fields = ("raw", "first_seen_at", "last_seen_at", "created_at", "updated_at")
