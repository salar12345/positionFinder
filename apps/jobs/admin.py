from django.contrib import admin

from .models import Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "title_canonical",
        "company_name",
        "source",
        "remote_type",
        "seniority",
        "posted_at",
        "is_active",
        "duplicate_of",
    )
    list_filter = ("source", "is_active", "seniority", "employment_type", "title_canonical")
    search_fields = ("title", "company_name", "external_id", "fingerprint", "skills")
    date_hierarchy = "posted_at"
    raw_id_fields = ("duplicate_of",)
    readonly_fields = (
        "raw",
        "description_html",
        "fingerprint",
        "company_key",
        "normalized_version",
        "first_seen_at",
        "last_seen_at",
        "created_at",
        "updated_at",
    )
