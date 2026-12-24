from django.urls import path

from . import views

app_name = "phd"
urlpatterns = [
    path("", views.phd_home, name="home"),
    path("regions/", views.phd_regions, name="regions"),
    path("<int:pk>/", views.phd_detail, name="detail"),
    path("<int:pk>/status/", views.phd_status, name="status"),
    path("<int:pk>/delete/", views.phd_delete, name="delete"),
    path("<int:pk>/professors/<int:prof_id>/email/", views.phd_email, name="email"),
]
