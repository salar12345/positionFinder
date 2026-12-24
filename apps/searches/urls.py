from django.urls import path

from . import views

app_name = "searches"
urlpatterns = [
    path("", views.search_list, name="list"),
    path("<int:pk>/", views.search_detail, name="detail"),
    path("<int:pk>/status/", views.search_status, name="status"),
    path("<int:pk>/delete/", views.search_delete, name="delete"),
    path("<int:pk>/alert/", views.alert_create, name="alert_create"),
    path("alerts/<int:alert_id>/toggle/", views.alert_toggle, name="alert_toggle"),
    path("alerts/<int:alert_id>/delete/", views.alert_delete, name="alert_delete"),
    path("alerts/unsubscribe/<str:token>/", views.alert_unsubscribe, name="alert_unsubscribe"),
]
