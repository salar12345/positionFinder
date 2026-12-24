from rest_framework import serializers

from .models import Profile, Resume


class ProfileSerializer(serializers.ModelSerializer):
    titles = serializers.ListField(
        child=serializers.CharField(max_length=100), max_length=20, required=False
    )
    skills = serializers.ListField(
        child=serializers.CharField(max_length=60), max_length=200, required=False
    )
    years_experience = serializers.DecimalField(
        max_digits=4, decimal_places=1, min_value=0, max_value=60, allow_null=True, required=False
    )

    class Meta:
        model = Profile
        fields = [
            "titles",
            "skills",
            "description",
            "years_experience",
            "seniority",
            "location",
            "remote_preference",
            "is_edited",
            "updated_at",
        ]
        read_only_fields = ["is_edited", "updated_at"]


class ResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resume
        fields = [
            "original_filename",
            "content_type",
            "size_bytes",
            "status",
            "error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ResumeUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
