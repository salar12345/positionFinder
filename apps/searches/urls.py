from django.urls import path

from . import views

app_name = "searches"
urlpatterns = [
    path("", views.search_list, name="list"),
    path("<int:pk>/", views.search_detail, name="detail"),
    path("<int:pk>/status/", views.search_status, name="status"),
    path("<int:pk>/delete/", views.search_delete, name="delete"),
]
