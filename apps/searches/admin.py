from django.contrib import admin

from .models import Alert, SearchRequest, SearchResult, SourceRun


class SourceRunInline(admin.TabularInline):
    model = SourceRun
    extra = 0
    readonly_fields = (
        "source",
        "status",
        "from_cache",
        "jobs_fetched",
        "jobs_new",
        "error",
        "started_at",
        "finished_at",
    )
    can_delete = False


@admin.register(SearchRequest)
class SearchRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "status", "created_at", "finished_at")
    list_filter = ("status",)
    search_fields = ("user__email",)
    raw_id_fields = ("user", "profile")
    readonly_fields = ("profile_snapshot", "created_at", "updated_at")
    inlines = [SourceRunInline]


@admin.register(SearchResult)
class SearchResultAdmin(admin.ModelAdmin):
    list_display = ("search", "rank", "job", "score")
    list_filter = ("search__status",)
    search_fields = ("job__title", "job__company_name", "search__user__email")
    raw_id_fields = ("search", "job")
    readonly_fields = ("score_breakdown", "matched_skills", "missing_skills")


@admin.register(SourceRun)
class SourceRunAdmin(admin.ModelAdmin):
    list_display = ("search", "source", "status", "from_cache", "jobs_fetched", "jobs_new")
    list_filter = ("status", "source", "from_cache")
    raw_id_fields = ("search",)


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "frequency", "is_active", "last_run_at", "last_sent_at")
    list_filter = ("frequency", "is_active")
    search_fields = ("user__email",)
    raw_id_fields = ("user",)
    readonly_fields = ("last_run_at", "last_sent_at", "last_sent_count", "created_at", "updated_at")
