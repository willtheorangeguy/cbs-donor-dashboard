from datetime import UTC, date, datetime, timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from donors.api import token_digest
from donors.models import ApiToken, Appointment, CbsConnection, Donation, Invite, SyncJob


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("api-donor")
        cls.other = get_user_model().objects.create_user("other-api-donor")
        cls.token = "cbs_test_http_token"
        cls.record = ApiToken.objects.create(
            owner=cls.owner, name="integrations", digest=token_digest(cls.token),
            scopes=["hemoglobin", "bleed-time", "collection-volume", "donations", "eligibility", "appointments", "sync-status"],
        )

    def api(self, endpoint, query=None):
        return self.client.get("/api/v1/" + endpoint, query or {}, headers={"Authorization": "Bearer " + self.token})

    def test_every_endpoint_requires_its_scope(self):
        for endpoint in self.record.scopes:
            with self.subTest(endpoint=endpoint):
                ApiToken.objects.filter(pk=self.record.pk).update(scopes=[endpoint])
                for candidate in self.record.scopes:
                    self.assertEqual(self.api(candidate).status_code, 200 if candidate == endpoint else 403)

    def test_session_login_does_not_authenticate_api_and_invalid_tokens_fail(self):
        self.client.force_login(self.owner)
        for header in ("", "Bearer cbs_unknown", "Basic example", "Bearer cbs_" + "z" * 150):
            with self.subTest(header=header):
                response = self.client.get("/api/v1/donations", headers={"Authorization": header})
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response["WWW-Authenticate"], "Bearer")
                self.assertEqual(response["Cache-Control"], "no-store")

    def test_api_is_read_only_and_inactive_user_cannot_use_token(self):
        headers = {"Authorization": "Bearer " + self.token}
        self.assertEqual(self.client.post("/api/v1/donations", headers=headers).status_code, 405)
        self.assertEqual(self.client.head("/api/v1/donations", headers=headers).status_code, 200)
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assertEqual(self.api("donations").status_code, 401)

    def test_invalid_dates_pagination_and_naive_appointment_timestamps(self):
        for params in (
            {"from": "2024-02-30"}, {"from": "2024-04-01", "to": "2024-03-01"},
            {"offset": -1}, {"offset": "one"}, {"limit": 201},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.api("donations", params).status_code, 400)
        for value in ("2024-01-01", "2024-01-01T00:00:00", "garbage"):
            with self.subTest(value=value):
                self.assertEqual(self.api("appointments", {"changed_since": value}).status_code, 400)

    def test_missing_measurements_and_unknown_type_are_explicit_nulls(self):
        Donation.objects.create(owner=self.owner, donated_on=date(2024, 2, 3), kind="")
        row = self.api("donations").json()["results"][0]
        for key in ("type", "hemoglobin", "bleed_time", "collection_volume"):
            self.assertIsNone(row[key])
        self.assertEqual(self.api("hemoglobin").json(), {"latest": None, "history": {"results": [], "next_offset": None}})
        self.assertEqual(len(self.api("eligibility").json()["results"]), 3)

    def test_appointments_include_tombstones_and_only_changes_after_checkpoint(self):
        now = datetime(2024, 6, 2, 12, tzinfo=UTC)
        for owner, status in ((self.owner, "removed"), (self.other, "scheduled")):
            Appointment.objects.create(owner=owner, source_key="sample", kind="blood", starts_at=now,
                                       timezone="America/Winnipeg", status=status)
        Appointment.objects.filter(owner=self.owner).update(updated_at=now)
        self.assertEqual(self.api("appointments", {"changed_since": now.isoformat()}).json()["results"], [])
        row = self.api("appointments", {"changed_since": "2024-06-02T11:59:00Z"}).json()["results"][0]
        self.assertEqual(row["status"], "removed")
        self.assertEqual(row["local_start"], "2024-06-02T07:00:00-05:00")

    def test_encrypted_session_and_viewer_status_are_never_in_api(self):
        CbsConnection.objects.create(owner=self.owner, encrypted_state=b"private-cbs-session", status="connected")
        SyncJob.objects.create(owner=self.owner, kind="connect", browser_ready=True, browser_session="private-session")
        response = self.api("sync-status")
        self.assertEqual(response.json()["status"], "connected")
        self.assertNotIn("browser_ready", response.json())
        self.assertNotIn(b"private-", response.content)


class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user("staff", is_staff=True)
        cls.owner = get_user_model().objects.create_user("donor")
        cls.other = get_user_model().objects.create_user("different-donor")

    def test_admin_only_routes_are_hidden_from_donors(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("access")).status_code, 404)
        self.assertEqual(self.client.post(reverse("toggle_user", args=[self.other.pk])).status_code, 404)

    def test_deactivation_revokes_token_and_cancels_cbs_job(self):
        token = ApiToken.objects.create(owner=self.owner, name="appointments", digest=token_digest("cbs_inactive_test"),
                                        scopes=["appointments"])
        connection = CbsConnection.objects.create(owner=self.owner, encrypted_state=b"encrypted", status="connected")
        job = SyncJob.objects.create(owner=self.owner, kind="sync", status="running")
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.post(reverse("toggle_user", args=[self.owner.pk])), reverse("access"))
        self.owner.refresh_from_db()
        connection.refresh_from_db()
        job.refresh_from_db()
        self.assertFalse(self.owner.is_active)
        self.assertFalse(ApiToken.objects.filter(pk=token.pk).exists())
        self.assertIsNone(connection.encrypted_state)
        self.assertEqual(job.status, "cancelled")

    def test_mutating_views_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        for path in (reverse("import_dashboard"), reverse("disconnect_cbs"), reverse("tokens"), reverse("add_donation")):
            with self.subTest(path=path):
                self.assertEqual(client.post(path).status_code, 403)

    def test_expired_invitation_remains_unused(self):
        invite = Invite.objects.create(digest=token_digest("expired"), created_by=self.admin,
                                       expires_at=timezone.now() - timedelta(minutes=1))
        password = "synthetic-words-26-amber"
        response = self.client.post(reverse("register"), {
            "username": "blocked-signup", "code": "expired", "password1": password, "password2": password,
        })
        self.assertContains(response, "invalid, expired, or already used")
        invite.refresh_from_db()
        self.assertIsNone(invite.used_at)

    def test_an_existing_admin_prevents_new_bootstrap_invites(self):
        with self.assertRaisesMessage(CommandError, "An administrator already exists"):
            call_command("bootstrap_invite", stdout=StringIO())

    def test_other_donors_cannot_revoke_tokens_or_cancel_browser_jobs(self):
        token = ApiToken.objects.create(owner=self.other, name="sample", digest=token_digest("cbs_test_other"),
                                        scopes=["appointments"])
        self.client.force_login(self.other)
        job = SyncJob.objects.create(owner=self.other, kind="connect", browser_session=self.client.session.session_key)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(reverse("revoke", args=[token.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("connect_status", args=[job.pk])).status_code, 404)
        self.client.post(reverse("cancel_connect", args=[job.pk]))
        job.refresh_from_db()
        self.assertEqual(job.status, "queued")
        self.assertTrue(ApiToken.objects.filter(pk=token.pk).exists())
