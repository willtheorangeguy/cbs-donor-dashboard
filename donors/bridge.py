import asyncio

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .models import SyncJob


@database_sync_to_async
def may_view(user_id, session_key, job_id):
    return SyncJob.objects.filter(
        pk=job_id, owner_id=user_id, owner__is_active=True, kind="connect",
        status="running", browser_ready=True, browser_session=session_key,
    ).exists()


class BrowserViewer(AsyncWebsocketConsumer):
    upstream = None
    receiver = None

    async def connect(self):
        user = self.scope["user"]
        self.job = self.scope["url_route"]["kwargs"]["job_id"]
        self.session_key = self.scope["session"].session_key
        if not user.is_authenticated or not self.session_key or not settings.BROWSER_BRIDGE_URL:
            await self.close(code=4401)
            return
        try:
            permitted = await may_view(user.pk, self.session_key, self.job)
        except (ValueError, TypeError):
            permitted = False
        if not permitted:
            await self.close(code=4403)
            return
        try:
            self.upstream = await connect(
                f"{settings.BROWSER_BRIDGE_URL}/{self.job}",
                additional_headers={"Authorization": f"Bearer {settings.BROWSER_BRIDGE_KEY}"},
                subprotocols=["binary"], open_timeout=5, max_size=16 * 1024 * 1024,
            )
        except (OSError, TimeoutError, WebSocketException):
            await self.close(code=1013)
            return
        await self.accept(subprotocol="binary" if "binary" in self.scope["subprotocols"] else None)
        self.receiver = asyncio.create_task(self.relay())

    async def relay(self):
        try:
            async for message in self.upstream:
                if isinstance(message, bytes):
                    await self.send(bytes_data=message)
        except WebSocketException:
            pass
        finally:
            await self.close()

    async def receive(self, text_data=None, bytes_data=None):
        if self.upstream and bytes_data:
            try:
                await self.upstream.send(bytes_data)
            except WebSocketException:
                await self.close()

    async def disconnect(self, code):
        if self.receiver:
            self.receiver.cancel()
            await asyncio.gather(self.receiver, return_exceptions=True)
        if self.upstream:
            await self.upstream.close()
