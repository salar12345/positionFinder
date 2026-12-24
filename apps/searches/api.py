from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import services
from .alerts import MAX_ALERTS_PER_USER
from .models import Alert, SearchRequest
from .serializers import (
    AlertSerializer,
    SearchCreateSerializer,
    SearchResultSerializer,
    SearchSerializer,
)


class SearchViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Your job searches. POST starts one; results are under /results/."""

    serializer_class = SearchSerializer
    throttle_scope = "search"

    def get_queryset(self):
        return SearchRequest.objects.for_user(self.request.user).prefetch_related(
            "source_runs__source"
        )

    def create(self, request):
        body = SearchCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            search, created = services.start_search(request.user, body.validated_data)
        except DjangoValidationError as exc:
            raise ValidationError({"detail": exc.messages}) from exc
        data = self.get_serializer(search).data
        return Response(data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)

    @action(detail=True, methods=["get"])
    def results(self, request, pk=None):
        search = get_object_or_404(SearchRequest.objects.for_user(request.user), pk=pk)
        page = self.paginate_queryset(services.filter_results(search, request.query_params))
        return self.get_paginated_response(SearchResultSerializer(page, many=True).data)


class AlertViewSet(viewsets.ModelViewSet):
    """Your email alerts (saved filters; new matching jobs are emailed daily or weekly)."""

    serializer_class = AlertSerializer
    throttle_scope = "alert"

    def get_queryset(self):
        return Alert.objects.for_user(self.request.user)

    def perform_create(self, serializer):
        if self.get_queryset().count() >= MAX_ALERTS_PER_USER:
            raise ValidationError({"detail": f"You can have at most {MAX_ALERTS_PER_USER} alerts."})
        serializer.save(user=self.request.user)
