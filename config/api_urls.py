"""Root of the versioned REST API (/api/v1/). Each app adds its own routes here."""

from django.urls import include, path
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.reverse import reverse
from rest_framework.routers import SimpleRouter

from apps.accounts.api import ObtainTokenView
from apps.phd.api import PhdSearchViewSet
from apps.resumes.api import ProfileAPIView, ResumeAPIView
from apps.searches.api import AlertViewSet, SearchViewSet

router = SimpleRouter()
router.register("searches", SearchViewSet, basename="search")
router.register("alerts", AlertViewSet, basename="alert")
router.register("phd/searches", PhdSearchViewSet, basename="phd-search")


@api_view(["GET"])
def api_root(request, format=None):
    names = {
        "token": "token",
        "profile": "profile",
        "resume": "resume",
        "searches": "search-list",
        "alerts": "alert-list",
        "phd_searches": "phd-search-list",
    }
    return Response(
        {key: reverse(f"api:{name}", request=request, format=format) for key, name in names.items()}
    )


app_name = "api"
urlpatterns = [
    path("", api_root, name="root"),
    path("auth/token/", ObtainTokenView.as_view(), name="token"),
    path("profile/", ProfileAPIView.as_view(), name="profile"),
    path("resume/", ResumeAPIView.as_view(), name="resume"),
    path("", include(router.urls)),
]
