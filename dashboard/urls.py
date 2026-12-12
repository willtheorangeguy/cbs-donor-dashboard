from django.conf import settings
from django.contrib.auth.views import LogoutView
from django.http import FileResponse, JsonResponse
from django.urls import path

from donors import api, views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.DonorLogin.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("access/", views.access, name="access"),
    path("access/<int:user_id>/toggle/", views.toggle_user, name="toggle_user"),
    path("preferences/", views.preferences, name="preferences"),
    path("tokens/", views.tokens, name="tokens"),
    path("tokens/<int:token_id>/revoke/", views.revoke, name="revoke"),
    path("donations/add/", views.add_donation, name="add_donation"),
    path("donations/<uuid:donation_id>/edit/<str:metric>/", views.edit_metric, name="edit_donation_metric"),
    path("metrics/<str:metric>/edit/", views.edit_metric, name="edit_metric"),
    path("eligibility/<str:kind>/edit/", views.edit_eligibility, name="edit_eligibility"),
    path("cbs/connect/", views.connect, name="connect"),
    path("cbs/pair-firefox/", views.pair_firefox, name="pair_firefox"),
    path("cbs/firefox-status/", api.firefox_status),
    path("cbs/firefox-refresh/", views.firefox_refresh, name="firefox_refresh"),
    path("cbs/capture/", api.capture, name="capture"),
    path("cbs/import/", views.import_dashboard, name="import_dashboard"),
    path("cbs/connect/<uuid:job_id>/", views.connect_page, name="connect_page"),
    path("cbs/connect/<uuid:job_id>/status/", views.connect_status, name="connect_status"),
    path("cbs/connect/<uuid:job_id>/cancel/", views.cancel_connect, name="cancel_connect"),
    path("cbs/sync/", views.sync_now, name="sync_now"),
    path("cbs/disconnect/", views.disconnect_cbs, name="disconnect_cbs"),
    path("health/", lambda request: JsonResponse({"status": "ok"})),
    path("api/v1/openapi.yaml", lambda request: FileResponse(
        (settings.BASE_DIR / "openapi.yaml").open("rb"), content_type="application/yaml",
    ), name="openapi"),
    path("api/v1/hemoglobin", api.metric_view("hemoglobin")),
    path("api/v1/bleed-time", api.metric_view("bleed_time")),
    path("api/v1/collection-volume", api.metric_view("collection_volume")),
    path("api/v1/donations", api.donations),
    path("api/v1/eligibility", api.eligibility),
    path("api/v1/appointments", api.appointments),
    path("api/v1/sync-status", api.sync_status),
]
