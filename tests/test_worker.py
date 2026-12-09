from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest import SkipTest
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TransactionTestCase
from django.utils import timezone

from donors.jobs import disconnect
from donors.models import CbsConnection, MetricSnapshot, SyncJob
from donors.portal import PortalData

try:
    from donors.worker import (
        Cancelled, NeedsSignIn, PortalRejected, finish, network_filter, next_job, recover,
        wait_for_cards, wait_for_login,
    )
except ModuleNotFoundError as error:
    if error.name != "playwright":
        raise
    raise SkipTest("Install requirements-worker.txt to run the worker tests.") from error


class WorkerRequestTests(SimpleTestCase):
    async def test_browser_route_allows_only_intended_url_and_method_combinations(self):
        for mode, verb, url, kind, allowed in (
            (False, "GET", "https://myaccount.blood.ca/en/dashboard", "document", True),
            (False, "POST", "https://myaccount.blood.ca/en/user/login", "document", False),
            (True, "POST", "https://myaccount.blood.ca/en/user/login", "document", True),
            (True, "POST", "https://myaccount.blood.ca/en/appointments", "document", False),
            (True, "GET", "https://myaccount.blood.ca/en/appointment/cancel", "document", False),
            (True, "GET", "https://host.docker.internal/health", "document", False),
            (True, "GET", "https://myaccount.blood.ca.example/", "document", False),
            (True, "GET", "http://myaccount.blood.ca/", "document", False),
            (True, "GET", "https://myaccount.blood.ca:invalid/", "document", False),
            (True, "GET", "https://cdnjs.cloudflare.com/ajax/libs/jquery.mask/1.14.15/jquery.mask.min.js", "script", True),
            (False, "GET", "https://cdnjs.cloudflare.com/ajax/libs/jquery.mask/1.14.15/jquery.mask.min.js", "script", False),
        ):
            with self.subTest(mode=mode, verb=verb, url=url):
                route = SimpleNamespace(
                    request=SimpleNamespace(method=verb, url=url, resource_type=kind),
                    continue_=AsyncMock(), abort=AsyncMock(),
                )
                await network_filter(route, mode)
                self.assertEqual(route.continue_.await_count, int(allowed))
                self.assertEqual(route.abort.await_count, int(not allowed))

    async def test_portal_rejection_is_distinguished_from_normal_sign_in(self):
        page = SimpleNamespace(url="https://myaccount.blood.ca/en/user/login")
        with patch("donors.worker.read_body", AsyncMock(return_value="Sign in")):
            with self.assertRaises(NeedsSignIn):
                await wait_for_cards(page)
        with patch("donors.worker.read_body", AsyncMock(return_value="The requested URL was rejected.")):
            with self.assertRaises(PortalRejected):
                await wait_for_cards(page)
            with patch("donors.worker.still_active", AsyncMock(return_value=True)):
                with self.assertRaises(PortalRejected):
                    await wait_for_login(page, object())

    async def test_cancelled_login_exits_before_reading_page_contents(self):
        with patch("donors.worker.still_active", AsyncMock(return_value=False)):
            with self.assertRaises(Cancelled):
                await wait_for_login(None, object())


class WorkerStateTests(TransactionTestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user("worker-donor")
        self.other = get_user_model().objects.create_user("worker-other")

    def test_expired_connect_job_fails_and_worker_claims_fresh_donor(self):
        expired = SyncJob.objects.create(owner=self.owner, kind="connect")
        fresh = SyncJob.objects.create(owner=self.other, kind="connect")
        SyncJob.objects.filter(pk=expired.pk).update(created_at=timezone.now() - timedelta(minutes=15))
        job, state, zone = async_to_sync(next_job)()
        expired.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(job.pk, fresh.pk)
        self.assertEqual(expired.status, "failed")
        self.assertEqual(fresh.status, "running")
        self.assertIsNone(state)
        self.assertEqual(zone, "America/Winnipeg")

    def test_worker_restart_recovers_running_job_without_dropping_queued_jobs(self):
        running = SyncJob.objects.create(owner=self.owner, kind="connect", status="running", browser_ready=True)
        queued = SyncJob.objects.create(owner=self.other, kind="sync")
        async_to_sync(recover)()
        running.refresh_from_db()
        queued.refresh_from_db()
        self.assertEqual(running.status, "failed")
        self.assertFalse(running.browser_ready)
        self.assertIsNotNone(running.completed_at)
        self.assertEqual(queued.status, "queued")

    def test_disconnect_wins_over_late_completion(self):
        job = SyncJob.objects.create(owner=self.owner, kind="sync", status="running")
        CbsConnection.objects.create(owner=self.owner, encrypted_state=b"previous-session", status="connected")
        disconnect(self.owner)
        async_to_sync(finish)(job, "connected", "", PortalData(metrics={"hemoglobin": 140}), b"late-session")
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")
        self.assertIsNone(CbsConnection.objects.get(owner=self.owner).encrypted_state)
        self.assertFalse(MetricSnapshot.objects.filter(owner=self.owner).exists())

    def test_expired_session_keeps_existing_data_and_success_timestamp(self):
        job = SyncJob.objects.create(owner=self.owner, kind="sync", status="running")
        last_success = datetime(2024, 5, 1, tzinfo=UTC)
        connection = CbsConnection.objects.create(owner=self.owner, encrypted_state=b"expired-session",
                                                   status="connected", last_success_at=last_success)
        MetricSnapshot.objects.create(owner=self.owner, metric="hemoglobin", value=140)
        async_to_sync(finish)(job, "needs_sign_in", "Sign in again.")
        connection.refresh_from_db()
        self.assertEqual(connection.status, "needs_sign_in")
        self.assertIsNone(connection.encrypted_state)
        self.assertEqual(connection.last_success_at, last_success)
        self.assertEqual(MetricSnapshot.objects.get(owner=self.owner).value, 140)

    def test_success_stores_import_and_encrypted_state_together(self):
        job = SyncJob.objects.create(owner=self.owner, kind="sync", status="running")
        data = PortalData(metrics={"hemoglobin": 143}, eligibility={"blood": date(2030, 5, 1)})
        async_to_sync(finish)(job, "partial", "Fixture import.", data, b"encrypted-fixture")
        job.refresh_from_db()
        connection = CbsConnection.objects.get(owner=self.owner)
        self.assertEqual(job.status, "done")
        self.assertEqual(connection.status, "partial")
        self.assertEqual(connection.encrypted_state, b"encrypted-fixture")
        self.assertIsNotNone(connection.last_success_at)
        self.assertEqual(MetricSnapshot.objects.get(owner=self.owner).value, 143)
