from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import services
from .email_draft import build_draft
from .links import find_email_links
from .models import PhdSearch
from .orcid import public_email
from .serializers import PhdSearchCreateSerializer, PhdSearchSerializer


class PhdSearchViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """PhD searches.

    POST {fields, country_code, region?, interests?, student_name?, start_term?}."""

    serializer_class = PhdSearchSerializer
    throttle_scope = "phd"

    def get_queryset(self):
        return PhdSearch.objects.for_user(self.request.user).prefetch_related(
            "universities__university", "professors__professor__university"
        )

    def create(self, request):
        body = PhdSearchCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            search, created = services.start_phd_search(request.user, body.validated_data)
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages}) from exc
        return Response(
            self.get_serializer(search).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"], url_path=r"email-draft/(?P<prof_id>\d+)")
    def email_draft(self, request, pk=None, prof_id=None):
        search = get_object_or_404(PhdSearch.objects.for_user(request.user), pk=pk)
        row = get_object_or_404(
            search.professors.select_related("professor__university"), professor_id=prof_id
        )
        to_email = public_email(row.professor.orcid) if row.professor.orcid else ""
        draft = build_draft(search, row, to_email=to_email, sender_email=request.user.email)
        return Response({**draft, "find_email_links": find_email_links(row.professor)})
