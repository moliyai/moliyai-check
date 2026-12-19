from django.urls import path

from . import docs, views

app_name = "api"

urlpatterns = [
    path("openapi.json", docs.openapi_json, name="openapi"),
    path("docs/", docs.docs_page, name="docs"),
    path("organization", views.organization, name="organization"),
    path("checks", views.checks, name="checks"),
    path("checks/<str:request_id>", views.check_detail, name="check"),
    path("checks/<str:request_id>/katm.pdf", views.check_pdf, name="check_pdf"),
    path("checks/<str:request_id>/raw", views.check_raw, name="check_raw"),
]
