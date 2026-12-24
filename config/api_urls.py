"""Root of the versioned REST API (/api/v1/). Each app adds its own routes here."""

from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.reverse import reverse

from apps.accounts.api import ObtainTokenView


@api_view(["GET"])
def api_root(request, format=None):
    return Response({"token": reverse("api:token", request=request, format=format)})


app_name = "api"
urlpatterns = [
    path("", api_root, name="root"),
    path("auth/token/", ObtainTokenView.as_view(), name="token"),
]
