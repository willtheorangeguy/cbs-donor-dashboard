from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from asgiref.testing import ApplicationCommunicator
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TransactionTestCase, override_settings

from dashboard.asgi import application
from donors.models import SyncJob


@override_settings(BROWSER_BRIDGE_URL="ws://worker:8765", BROWSER_BRIDGE_KEY="fixture-bridge-key")
class BrowserBridgeTests(TransactionTestCase):
    def setUp(self):
        accounts = get_user_model()
        self.owner = accounts.objects.create_user("viewer-owner")
        self.other = accounts.objects.create_user("other-viewer")
        self.owner_session = self.session_for(self.owner)
        self.job = SyncJob.objects.create(
            owner=self.owner, kind="connect", status="running", browser_ready=True,
            browser_session=self.owner_session,
        )

    def session_for(self, user):
        client = Client()
        client.force_login(user)
        return client.session.session_key

    async def handshake(self, session=None, origin=None):
        headers = [(b"origin", (origin or settings.APP_ORIGIN).encode())]
        if session:
            headers.append((b"cookie", f"{settings.SESSION_COOKIE_NAME}={session}".encode()))
        connection = ApplicationCommunicator(application, {
            "type": "websocket", "path": f"/ws/cbs/{self.job.pk}/",
            "scheme": "ws", "headers": headers, "subprotocols": ["binary"],
        })
        await connection.send_input({"type": "websocket.connect"})
        try:
            return await connection.receive_output(timeout=5)
        finally:
            await connection.send_input({"type": "websocket.disconnect", "code": 1000})
            await connection.wait(timeout=5)

    def test_only_exact_donor_session_can_open_the_bridge(self):
        for session, code in (
            (None, 4401), (self.session_for(self.other), 4403), (self.session_for(self.owner), 4403),
        ):
            with self.subTest(code=code), patch("donors.bridge.connect", new_callable=AsyncMock) as upstream:
                result = async_to_sync(self.handshake)(session)
                self.assertEqual(result, {"type": "websocket.close", "code": code})
                upstream.assert_not_awaited()

    def test_cross_origin_request_is_rejected_before_opening_upstream(self):
        with patch("donors.bridge.connect", new_callable=AsyncMock) as upstream:
            result = async_to_sync(self.handshake)(self.owner_session, "https://untrusted.example")
        self.assertEqual(result["type"], "websocket.close")
        upstream.assert_not_awaited()

    def test_completed_job_cannot_open_the_bridge(self):
        SyncJob.objects.filter(pk=self.job.pk).update(status="done")
        with patch("donors.bridge.connect", new_callable=AsyncMock) as upstream:
            result = async_to_sync(self.handshake)(self.owner_session)
        self.assertEqual(result.get("code"), 4403)
        upstream.assert_not_awaited()

    def test_valid_session_uses_binary_protocol_and_internal_bridge_key(self):
        with patch("donors.bridge.connect", new_callable=AsyncMock) as upstream:
            result = async_to_sync(self.handshake)(self.owner_session)
        self.assertEqual(result["type"], "websocket.accept")
        self.assertEqual(result["subprotocol"], "binary")
        upstream.assert_awaited_once()
        args, kwargs = upstream.await_args
        self.assertEqual(args[0], f"ws://worker:8765/{self.job.pk}")
        self.assertEqual(kwargs["additional_headers"]["Authorization"], "Bearer fixture-bridge-key")
