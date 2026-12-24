from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .models import Resume
from .serializers import ProfileSerializer, ResumeSerializer, ResumeUploadSerializer


class ProfileAPIView(generics.RetrieveUpdateAPIView):
    """GET / PUT / PATCH the current user's profile. Works without a resume."""

    serializer_class = ProfileSerializer

    def get_object(self):
        return services.get_profile(self.request.user)

    def perform_update(self, serializer):
        services.save_profile(serializer.instance, **serializer.validated_data)


class ResumeAPIView(APIView):
    """GET metadata + parse status, POST (multipart `file`) to upload/replace, DELETE."""

    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "upload"

    def get(self, request):
        resume = Resume.objects.for_user(request.user).first()
        if resume is None:
            return Response({"detail": "No resume uploaded."}, status=status.HTTP_404_NOT_FOUND)
        return Response(ResumeSerializer(resume).data)

    def post(self, request):
        upload = ResumeUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        try:
            resume, changed = services.upload_resume(request.user, upload.validated_data["file"])
        except DjangoValidationError as exc:
            raise ValidationError({"file": exc.messages}) from exc
        code = status.HTTP_202_ACCEPTED if changed else status.HTTP_200_OK
        return Response(ResumeSerializer(resume).data, status=code)

    def delete(self, request):
        if not services.delete_resume(request.user):
            return Response({"detail": "No resume uploaded."}, status=status.HTTP_404_NOT_FOUND)
        return Response(status=status.HTTP_204_NO_CONTENT)
