from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("profile/", include("apps.resumes.urls")),
    path("searches/", include("apps.searches.urls")),
    path("phd/", include("apps.phd.urls")),
    path("api/v1/", include("config.api_urls")),
    path("", include("apps.core.urls")),
]
