from django.urls import path

from . import views

app_name = "portal"

urlpatterns = [
    path("", views.main, name="main"),
    path("checks/<str:check_id>/status", views.check_status, name="check_status"),
    path("checks/<str:check_id>/retry", views.retry, name="retry"),
]
