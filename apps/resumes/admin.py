from django.contrib import admin

from .models import Profile, Resume


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "user", "status", "size_bytes", "created_at")
    list_filter = ("status", "content_type")
    search_fields = ("original_filename", "user__email")
    readonly_fields = ("sha256", "size_bytes", "content_type", "created_at", "updated_at")
    raw_id_fields = ("user",)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "seniority", "remote_preference", "is_edited", "updated_at")
    list_filter = ("seniority", "remote_preference", "is_edited")
    search_fields = ("user__email", "location", "description")
    readonly_fields = ("extracted", "created_at", "updated_at")
    raw_id_fields = ("user",)
