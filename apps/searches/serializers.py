from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.jobs.models import Job

from .models import Alert, SearchRequest, SearchResult, SourceRun
from .services import POSTED_WITHIN_CHOICES, clean_filters, enabled_sources


class SearchCreateSerializer(serializers.Serializer):
    remote_only = serializers.BooleanField(required=False, default=False)
    posted_within_days = serializers.ChoiceField(
        choices=POSTED_WITHIN_CHOICES, required=False, allow_null=True
    )
    sources = serializers.ListField(child=serializers.CharField(), required=False)
    min_score = serializers.FloatField(required=False, min_value=0, max_value=100)


class SourceRunSerializer(serializers.ModelSerializer):
    source = serializers.CharField(source="source.key")
    source_name = serializers.CharField(source="source.name")

    class Meta:
        model = SourceRun
        fields = [
            "source", "source_name", "status", "from_cache", "jobs_fetched", "jobs_new",
            "error", "started_at", "finished_at",
        ]  # fmt: skip


class SearchSerializer(serializers.ModelSerializer):
    source_runs = SourceRunSerializer(many=True, read_only=True)
    result_count = serializers.SerializerMethodField()
    results_url = serializers.HyperlinkedIdentityField(view_name="api:search-results")

    class Meta:
        model = SearchRequest
        fields = [
            "id", "status", "filters", "profile_snapshot", "created_at", "started_at",
            "finished_at", "error", "result_count", "source_runs", "results_url",
        ]  # fmt: skip

    def get_result_count(self, obj) -> int:
        return obj.results.count()


class JobSerializer(serializers.ModelSerializer):
    source = serializers.CharField(source="source.name")
    apply_url = serializers.SerializerMethodField()

    class Meta:
        model = Job
        fields = [
            "id", "title", "company_name", "location_raw", "regions", "remote_type",
            "employment_type", "seniority", "salary_min", "salary_max", "salary_currency",
            "salary_period", "salary_text", "posted_at", "skills", "source", "url", "apply_url",
        ]  # fmt: skip

    def get_apply_url(self, obj) -> str:
        return obj.apply_url or obj.url  # unchanged, as the source requires


class SearchResultSerializer(serializers.ModelSerializer):
    job = JobSerializer()

    class Meta:
        model = SearchResult
        fields = ["rank", "score", "score_breakdown", "matched_skills", "missing_skills", "job"]


class AlertSerializer(serializers.ModelSerializer):
    class Meta:
        model = Alert
        fields = [
            "id", "name", "filters", "frequency", "is_active", "last_run_at", "last_sent_at",
            "last_sent_count", "created_at",
        ]  # fmt: skip
        read_only_fields = ["last_run_at", "last_sent_at", "last_sent_count", "created_at"]

    def validate_filters(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Must be an object.")
        try:
            return clean_filters(value, [s.key for s in enabled_sources()])
        except (DjangoValidationError, ValueError, TypeError) as exc:
            raise serializers.ValidationError(getattr(exc, "messages", [str(exc)])) from exc
