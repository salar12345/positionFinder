"""Root of the versioned REST API (/api/v1/). Each app adds its own routes here."""

from django.urls import path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.reverse import reverse

from apps.accounts.api import ObtainTokenView
from apps.resumes.api import ProfileAPIView, ResumeAPIView


@api_view(["GET"])
def api_root(request, format=None):
    return Response(
        {
            name: reverse(f"api:{name}", request=request, format=format)
            for name in ("token", "profile", "resume")
        }
    )


app_name = "api"
urlpatterns = [
    path("", api_root, name="root"),
    path("auth/token/", ObtainTokenView.as_view(), name="token"),
    path("profile/", ProfileAPIView.as_view(), name="profile"),
    path("resume/", ResumeAPIView.as_view(), name="resume"),
]
