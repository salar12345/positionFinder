from django.contrib import admin

from .models import Source


@admin.register(Source)
class SourceAdmin(admin.ModelAdmin):
    list_display = ("name", "key", "kind", "enabled", "last_success_at")
    list_filter = ("kind", "enabled")
    list_editable = ("enabled",)
    search_fields = ("name", "key")
    readonly_fields = ("last_success_at", "last_error", "created_at", "updated_at")
