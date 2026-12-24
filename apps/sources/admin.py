from django.contrib import admin, messages

from .models import Source
from .tasks import fetch_source


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ("name", "key", "kind", "enabled", "last_fetch_at", "last_success_at", "jobs")
    list_filter = ("kind", "enabled")
    list_editable = ("enabled",)
    search_fields = ("name", "key")
    readonly_fields = (
        "last_fetch_at",
        "last_success_at",
        "last_error",
        "created_at",
        "updated_at",
    )
    actions = ["fetch_now"]

    @admin.display(description="Jobs")
    def jobs(self, obj):
        return obj.jobs.count()

    @admin.action(description="Fetch now (in the background, ignores the interval)")
    def fetch_now(self, request, queryset):
        for source in queryset:
            fetch_source.delay(source.key, force=True)
        self.message_user(
            request, f"Queued a fetch for {queryset.count()} source(s).", messages.SUCCESS
        )
