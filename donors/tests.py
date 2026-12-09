from datetime import UTC, date, datetime, timedelta
from io import StringIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .api import token_digest
from .data import eligibility_for
from .importer import apply_data
from .jobs import disconnect, enqueue
from .models import ApiToken, Appointment, CbsConnection, Donation, DonorSettings, Eligibility, Invite, MetricSnapshot
from .portal import PortalData, appointment_history, dashboard_data, donation_history, portal_rejected


DASHBOARD = """Days until my next eligible blood donation
40
Thursday January 21, 2027
View Details
Days until my next eligible plasma donation
2
Monday December 14, 2026
View Details
Days until my next eligible platelets donation
Unavailable
View Details
My hemoglobin level
139
Grams / Litre
View Details
My bleed time
8:42
Minutes
View Details
My collection volume
465
Milliliters
View Details"""

DETAILS = """<main>
<table><thead><tr><th>Date</th><th>Donation Type</th><th>Hemoglobin (g/L)</th>
<th>Bleed time</th><th>Collection volume</th></tr></thead>
<tbody><tr data-donation-id="synthetic-id"><td>December 2, 2026</td><td>Whole blood</td>
<td>137</td><td>9:24</td><td>488 mL</td></tr></tbody></table></main>"""

APPOINTMENTS = """<main><table><thead><tr><th>Date</th><th>Time</th>
<th>Donation Type</th><th>Location</th><th>Status</th></tr></thead>
<tbody><tr data-appointment-id="synthetic-id"><td>February 8, 2027</td><td>10:30 a.m.</td>
<td>Plasma</td><td>Example donor centre</td><td>Confirmed</td></tr></tbody></table></main>"""


class DonorTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(username="donor")
        self.other = User.objects.create_user(username="other")
        self.token = "cbs_test"
        ApiToken.objects.create(
            owner=self.owner, name="test", digest=token_digest(self.token),
            scopes=["hemoglobin", "bleed-time", "collection-volume", "appointments", "eligibility", "donations"],
        )

    def api(self, path):
        return self.client.get("/api/v1/" + path, HTTP_AUTHORIZATION=f"Bearer {self.token}")

    def test_dashboard_import_keeps_undated_snapshots_out_of_history(self):
        data = dashboard_data(DASHBOARD)
        self.assertEqual(data.metrics, {"hemoglobin": 139, "bleed_time": 522, "collection_volume": 465})
        self.assertEqual(data.eligibility["blood"], date(2027, 1, 21))
        self.assertEqual(data.eligibility["plasma"], date(2026, 12, 14))
        self.assertIsNone(data.eligibility["platelets"])
        apply_data(self.owner.pk, data)
        for path, expected, unit in (
            ("hemoglobin", 139, "g/L"), ("bleed-time", 522, "seconds"), ("collection-volume", 465, "mL"),
        ):
            result = self.api(path).json()
            self.assertEqual(result["history"]["results"], [])
            self.assertEqual(result["latest"]["value"], expected)
            self.assertEqual(result["latest"]["unit"], unit)
            self.assertIsNone(result["latest"]["donation_id"])
            self.assertIsNone(result["latest"]["observed_on"])

    def test_detail_import_corrects_cbs_data_and_keeps_manual_overrides(self):
        valid, records = donation_history(DETAILS)
        self.assertTrue(valid)
        apply_data(self.owner.pk, PortalData(donations=records))
        row = Donation.objects.get(owner=self.owner)
        row.manual_values = {"hemoglobin": 141}
        row.save(update_fields=["manual_values"])
        _, corrected = donation_history(DETAILS.replace("137", "140").replace("488", "470"))
        apply_data(self.owner.pk, PortalData(donations=corrected))
        self.assertEqual(Donation.objects.get(owner=self.owner).pk, row.pk)
        self.assertEqual(self.api("hemoglobin").json()["latest"]["value"], 141)
        self.assertEqual(self.api("hemoglobin").json()["latest"]["source"], "manual")
        self.assertEqual(self.api("collection-volume").json()["latest"]["value"], 470)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("edit_donation_metric", args=[row.pk, "hemoglobin"]), {"hemoglobin": ""})
        self.assertRedirects(response, "/")
        self.assertEqual(self.api("hemoglobin").json()["latest"]["value"], 140)

    def test_appointment_reschedules_and_explicit_empty_state(self):
        valid, records, empty = appointment_history(APPOINTMENTS, "America/Winnipeg")
        self.assertTrue(valid)
        self.assertFalse(empty)
        apply_data(self.owner.pk, PortalData(appointments=records))
        stored = Appointment.objects.get(owner=self.owner)
        self.assertEqual(stored.starts_at.astimezone(ZoneInfo('America/Winnipeg')).strftime('%H:%M'), '10:30')
        _, records, _ = appointment_history(APPOINTMENTS.replace("10:30 a.m.", "1:15 p.m."), "America/Winnipeg")
        apply_data(self.owner.pk, PortalData(appointments=records))
        stored.refresh_from_db()
        self.assertEqual(stored.starts_at.astimezone(ZoneInfo('America/Winnipeg')).strftime('%H:%M'), '13:15')
        self.assertEqual(stored.status, "scheduled")
        apply_data(self.owner.pk, PortalData())
        stored.refresh_from_db()
        self.assertEqual(stored.status, "scheduled")
        with patch("donors.importer.timezone.now", return_value=stored.starts_at - timedelta(days=1)):
            valid, rows, empty = appointment_history("<main>You have no upcoming appointments.</main>", "America/Winnipeg")
            self.assertTrue(valid)
            apply_data(self.owner.pk, PortalData(appointments=rows, no_upcoming_appointments=empty))
        stored.refresh_from_db()
        self.assertEqual(stored.status, "removed")
        result = self.api("appointments?changed_since=2020-01-01T00:00:00Z").json()
        self.assertEqual(result["results"][0]["id"], str(stored.pk))
        self.assertEqual(result["results"][0]["status"], "removed")

    def test_api_scope_pagination_and_donor_isolation(self):
        Donation.objects.create(owner=self.other, donated_on=date(2026, 12, 8), kind="blood", hemoglobin=190)
        Donation.objects.create(owner=self.owner, donated_on=date(2026, 12, 8), kind="blood", hemoglobin=134)
        Donation.objects.create(owner=self.owner, donated_on=date(2026, 12, 7), kind="plasma", hemoglobin=135)
        self.assertEqual(self.api("hemoglobin?limit=1").json()["history"]["next_offset"], 1)
        self.assertEqual(self.api("hemoglobin?limit=1&offset=1").json()["history"]["results"][0]["value"], 135)
        results = self.api("hemoglobin?type=blood&from=2026-12-08").json()["history"]["results"]
        self.assertEqual([row["value"] for row in results], [134])
        self.assertEqual(self.api("hemoglobin?type=invalid").status_code, 400)
        self.assertEqual(self.api("hemoglobin?limit=0").status_code, 400)
        self.assertEqual(self.client.get("/api/v1/hemoglobin").status_code, 401)
        token = ApiToken.objects.get(owner=self.owner)
        token.scopes = ["appointments"]
        token.save()
        self.assertEqual(self.api("appointments").status_code, 200)
        self.assertEqual(self.api("hemoglobin").status_code, 403)
        token.delete()
        self.assertEqual(self.api("appointments").status_code, 401)

    def test_portal_rejection_pauses_sync(self):
        self.assertTrue(portal_rejected("The requested URL was\n rejected. Please consult with your administrator."))
        self.assertFalse(portal_rejected("Sign in or create an account"))
        CbsConnection.objects.create(owner=self.owner, encrypted_state=b"opaque", status="portal_rejected")
        self.assertEqual(enqueue(self.owner, "sync"), (None, False))
        self.assertTrue(enqueue(self.owner, "connect", "browser-session")[1])

    def test_dashboard_text_import_fills_missing_values_only(self):
        MetricSnapshot.objects.create(owner=self.owner, metric="hemoglobin", value=153)
        Eligibility.objects.create(owner=self.owner, kind="blood", manual_date=date(2027, 2, 3))
        self.client.force_login(self.owner)
        response = self.client.post(reverse("import_dashboard"), {"dashboard_text": DASHBOARD})
        self.assertRedirects(response, "/")
        self.assertEqual(self.api("hemoglobin").json()["latest"]["value"], 153)
        self.assertEqual(self.api("bleed-time").json()["latest"]["source"], "manual")
        self.assertEqual(self.api("bleed-time").json()["latest"]["value"], 522)
        self.assertEqual(self.api("collection-volume").json()["history"]["results"], [])
        self.assertEqual(self.api("eligibility").json()["results"][0]["next_date"], "2027-02-03")
        self.assertFalse(MetricSnapshot.objects.filter(owner=self.other).exists())

    def test_manual_controls_are_private(self):
        row = Donation.objects.create(owner=self.other, donated_on=date(2026, 12, 8), kind="blood")
        self.client.force_login(self.owner)
        denied = self.client.post(reverse("edit_donation_metric", args=[row.pk, "hemoglobin"]), {"hemoglobin": 145})
        self.assertEqual(denied.status_code, 404)
        response = self.client.post(reverse("edit_metric", args=["bleed_time"]), {"bleed_time": "10:02"})
        self.assertRedirects(response, "/")
        self.assertEqual(MetricSnapshot.objects.get(owner=self.owner).manual_value, 602)
        self.assertContains(self.client.get("/"), "10:02")
        self.assertContains(self.client.get("/"), "Unavailable")

    def test_countdown_uses_local_date_at_dst_change(self):
        DonorSettings.objects.create(owner=self.owner, timezone="America/Winnipeg")
        Eligibility.objects.create(owner=self.owner, kind="blood", cbs_date=date(2024, 3, 10))
        with patch("donors.data.datetime") as clock:
            instant = datetime(2024, 3, 10, 5, 59, tzinfo=UTC)
            clock.now.side_effect = lambda zone: instant.astimezone(zone)
            self.assertEqual(next(eligibility_for(self.owner))["days_remaining"], 1)
            instant += timedelta(minutes=1)
            self.assertEqual(next(eligibility_for(self.owner))["days_remaining"], 0)

    def test_one_active_job_per_donor_and_disconnect(self):
        first, created = enqueue(self.owner, "connect", "session-1")
        self.assertTrue(created)
        repeated, created = enqueue(self.owner, "connect", "session-2")
        self.assertFalse(created)
        self.assertEqual(first.pk, repeated.pk)
        other, created = enqueue(self.other, "connect", "other-session")
        self.assertTrue(created)
        CbsConnection.objects.create(owner=self.owner, encrypted_state=b"opaque", status="connected")
        disconnect(self.owner)
        first.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(first.status, "cancelled")
        self.assertEqual(other.status, "queued")
        self.assertIsNone(CbsConnection.objects.get(owner=self.owner).encrypted_state)

    def test_invites_are_required_and_single_use(self):
        password = "mX14-wordpath-f4-violet"
        params = {"username": "joining", "password1": password, "password2": password, "code": "test-invite"}
        response = self.client.post(reverse("register"), params)
        self.assertContains(response, "invalid, expired, or already used")
        Invite.objects.create(digest=token_digest("test-invite"), created_by=self.owner, expires_at=timezone.now() + timedelta(days=1))
        self.assertRedirects(self.client.post(reverse("register"), params), "/")
        self.client.logout()
        response = self.client.post(reverse("register"), {**params, "username": "second-join"})
        self.assertContains(response, "invalid, expired, or already used")

    def test_bootstrap_invite_grants_access_without_superuser_privileges(self):
        output = StringIO()
        call_command("bootstrap_invite", stdout=output)
        password = "mX14-wordpath-f4-violet"
        response = self.client.post(reverse("register"), {
            "username": "administrator", "password1": password,
            "password2": password, "code": output.getvalue().strip(),
        })
        self.assertRedirects(response, "/")
        administrator = get_user_model().objects.get(username="administrator")
        self.assertTrue(administrator.is_staff)
        self.assertFalse(administrator.is_superuser)
        self.assertContains(self.client.get(reverse("access")), "Invite a donor")

    @override_settings(BROWSER_BRIDGE_URL="ws://worker:8765", BROWSER_BRIDGE_KEY="test")
    def test_connect_page_belongs_to_exact_browser_session(self):
        self.client.force_login(self.owner)
        response = self.client.post(reverse("connect"))
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response.url), "browser-viewer")
        self.client.logout()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(response.url).status_code, 404)
