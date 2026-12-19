from django.urls import path

from . import views

app_name = "rules"

urlpatterns = [
    path("", views.index, name="index"),
    path("audit/", views.audit, name="audit"),
    path("orgs/new/", views.organization_create, name="organization_create"),
    path("orgs/<slug:code>/", views.organization_detail, name="organization"),
    path("orgs/<slug:code>/draft/", views.create_draft, name="create_draft"),
    path("versions/<int:pk>/", views.version_detail, name="version"),
    path("versions/<int:pk>/action/", views.version_action, name="version_action"),
    path("versions/<int:pk>/sources/", views.sources_save, name="sources_save"),
    path("versions/<int:pk>/simulate/", views.simulate, name="simulate"),
    path("simulations/<int:pk>/", views.simulation_detail, name="simulation"),
    path("versions/<int:pk>/params/", views.params_save, name="params_save"),
    path("versions/<int:pk>/dicts/", views.dictionary_save, name="dictionary_save"),
    path("versions/<int:pk>/rules/<int:item_pk>/numbers/", views.rule_numbers, name="rule_numbers"),
    path("versions/<int:pk>/<str:kind>/new/", views.item_edit, name="item_new"),
    path("versions/<int:pk>/<str:kind>/<int:item_pk>/", views.item_edit, name="item_edit"),
    path("versions/<int:pk>/<str:kind>/<int:item_pk>/toggle/", views.item_toggle, name="item_toggle"),
    path("versions/<int:pk>/<str:kind>/<int:item_pk>/delete/", views.item_delete, name="item_delete"),
]
