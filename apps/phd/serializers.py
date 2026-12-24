from rest_framework import serializers

from .fields import FIELDS
from .models import PhdSearch, PhdSearchProfessor, PhdSearchUniversity, Professor, University


class PhdSearchCreateSerializer(serializers.Serializer):
    fields = serializers.ListField(
        child=serializers.ChoiceField(choices=list(FIELDS)), allow_empty=False
    )
    country_code = serializers.RegexField(r"^[A-Za-z]{2}$")
    region = serializers.CharField(required=False, allow_blank=True, max_length=150)
    interests = serializers.CharField(required=False, allow_blank=True, max_length=2000)
    student_name = serializers.CharField(required=False, allow_blank=True, max_length=100)
    start_term = serializers.CharField(required=False, allow_blank=True, max_length=50)


class UniversitySerializer(serializers.ModelSerializer):
    class Meta:
        model = University
        fields = ["openalex_id", "name", "country_code", "region", "city", "homepage_url"]


class ProfessorSerializer(serializers.ModelSerializer):
    university = UniversitySerializer()

    class Meta:
        model = Professor
        fields = [
            "id", "openalex_id", "name", "orcid", "university", "works_count",
            "cited_by_count", "h_index", "topics",
        ]  # fmt: skip


class PhdSearchUniversitySerializer(serializers.ModelSerializer):
    university = UniversitySerializer()

    class Meta:
        model = PhdSearchUniversity
        fields = ["rank", "university", "field_works", "funded_projects"]


class PhdSearchProfessorSerializer(serializers.ModelSerializer):
    professor = ProfessorSerializer()

    class Meta:
        model = PhdSearchProfessor
        fields = [
            "rank", "score", "score_breakdown", "fields", "pi_papers", "recent_works",
            "matched_terms", "grants", "professor",
        ]  # fmt: skip


class PhdSearchSerializer(serializers.ModelSerializer):
    universities = PhdSearchUniversitySerializer(many=True, read_only=True)
    professors = PhdSearchProfessorSerializer(many=True, read_only=True)

    class Meta:
        model = PhdSearch
        fields = [
            "id", "status", "fields", "country_code", "country_name", "region", "interests",
            "student_name", "start_term", "created_at", "finished_at", "error",
            "universities", "professors",
        ]  # fmt: skip
