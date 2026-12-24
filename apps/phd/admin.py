from django.contrib import admin

from .models import PhdSearch, PhdSearchProfessor, PhdSearchUniversity, Professor, University


@admin.register(University)
class UniversityAdmin(admin.ModelAdmin):
    list_display = ("name", "country_code", "region", "city", "kind")
    list_filter = ("country_code", "kind")
    search_fields = ("name", "openalex_id", "region", "city")


@admin.register(Professor)
class ProfessorAdmin(admin.ModelAdmin):
    list_display = ("name", "university", "h_index", "works_count")
    search_fields = ("name", "openalex_id", "orcid")
    raw_id_fields = ("university",)


class UniversityRowInline(admin.TabularInline):
    model = PhdSearchUniversity
    extra = 0
    raw_id_fields = ("university",)


class ProfessorRowInline(admin.TabularInline):
    model = PhdSearchProfessor
    extra = 0
    raw_id_fields = ("professor",)
    fields = ("rank", "professor", "score", "pi_papers")


@admin.register(PhdSearch)
class PhdSearchAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "country_code", "region", "status", "created_at")
    list_filter = ("status", "country_code")
    search_fields = ("user__email",)
    raw_id_fields = ("user",)
    inlines = [UniversityRowInline, ProfessorRowInline]
