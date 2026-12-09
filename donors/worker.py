import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
import hmac
import json
import logging
import os
import re
import socket
from urllib.parse import urlsplit

from asgiref.sync import sync_to_async
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone
from playwright.async_api import Error as BrowserError, async_playwright
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

from .data import donor_timezone
from .importer import apply_data
from .jobs import CONNECT_TTL, enqueue_due, lock_owner
from .models import CbsConnection, SyncJob
from .portal import (
    APPOINTMENT_LINK, DASHBOARD_URL, HISTORY_LINK, METRIC_LABELS, allowed_cbs_url,
    appointment_history, dashboard_data, donation_history, portal_rejected,
)

log = logging.getLogger(__name__)
CAPTCHA_HOSTS = {
    "www.google.com", "www.gstatic.com", "www.recaptcha.net",
    "challenges.cloudflare.com", "hcaptcha.com", "newassets.hcaptcha.com",
}
BLOCKED_ACTION = re.compile(r"(?:logout|cancel|delete|reschedule|confirm|book|checkout|register)(?:/|$)", re.I)


class NeedsSignIn(Exception):
    pass


class Cancelled(Exception):
    pass


class UnknownPortal(Exception):
    pass


class PortalRejected(Exception):
    pass


def db(function):
    @sync_to_async
    def call(*args):
        close_old_connections()
        try:
            return function(*args)
        finally:
            close_old_connections()
    return call


@db
def recover():
    SyncJob.objects.filter(status="running").update(
        status="failed", browser_ready=False, completed_at=timezone.now(),
    )


@db
def next_job():
    with transaction.atomic():
        expired = timezone.now() - CONNECT_TTL
        SyncJob.objects.filter(kind="connect", status="queued", created_at__lt=expired).update(
            status="failed", completed_at=timezone.now(),
        )
        job = SyncJob.objects.select_for_update().filter(status="queued", owner__is_active=True).first()
        if not job:
            return None
        job.status = "running"
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at"])
        connection, _ = CbsConnection.objects.get_or_create(owner_id=job.owner_id)
        connection.last_attempt_at = job.started_at
        connection.save(update_fields=["last_attempt_at"])
        return job, connection.encrypted_state, donor_timezone(job.owner)


@db
def still_active(job):
    return SyncJob.objects.filter(pk=job.pk, status="running", owner__is_active=True).exists()


@db
def browser_ready(job, ready):
    return SyncJob.objects.filter(pk=job.pk, status="running").update(browser_ready=ready)


@db
def finish(job, status, detail="", data=None, encrypted=None):
    with transaction.atomic():
        from django.contrib.auth import get_user_model

        try:
            owner = lock_owner(job.owner_id)
        except get_user_model().DoesNotExist:
            return
        current = SyncJob.objects.select_for_update().filter(pk=job.pk, status="running").first()
        if not current or not owner.is_active:
            return
        link, _ = CbsConnection.objects.get_or_create(owner_id=job.owner_id)
        if data is not None:
            apply_data(job.owner_id, data)
            link.last_success_at = timezone.now()
        if encrypted is not None:
            link.encrypted_state = encrypted
        if status == "needs_sign_in" and job.kind == "sync":
            link.encrypted_state = None
        if status == "needs_sign_in" and job.kind == "connect" and link.encrypted_state:
            status = link.status
        link.status = status
        link.detail = detail
        link.save()
        current.status = "done" if data is not None else "failed"
        current.browser_ready = False
        current.completed_at = timezone.now()
        current.save(update_fields=["status", "browser_ready", "completed_at"])


def is_login(page):
    return "/user/login" in urlsplit(page.url).path


async def network_filter(route, interactive):
    request = route.request
    try:
        url = urlsplit(request.url)
        main_domain = allowed_cbs_url(request.url)
        captcha = interactive and url.scheme == "https" and url.hostname in CAPTCHA_HOSTS and url.port in (443, None)
        login_dependency = (
            interactive and request.resource_type == "script" and request.method == "GET"
            and request.url == "https://cdnjs.cloudflare.com/ajax/libs/jquery.mask/1.14.15/jquery.mask.min.js"
        )
        safe_read = request.method in {"GET", "HEAD", "OPTIONS"} and not BLOCKED_ACTION.search(url.path)
        submission = interactive and request.method == "POST" and (
            captcha or main_domain and "/user/login" in url.path
        )
        allowed = login_dependency or (main_domain or captcha) and (safe_read or submission)
        await (route.continue_() if allowed else route.abort())
    except ValueError:
        await route.abort()


async def dashboard_page(context):
    page = await context.new_page()
    await page.goto(DASHBOARD_URL, wait_until="domcontentloaded", timeout=25000)
    return page


async def read_body(page):
    return await page.locator("body").inner_text(timeout=10000)


async def wait_for_login(page, job):
    deadline = asyncio.get_running_loop().time() + CONNECT_TTL.total_seconds()
    while asyncio.get_running_loop().time() < deadline:
        if not await still_active(job):
            raise Cancelled
        try:
            if not allowed_cbs_url(page.url):
                await asyncio.sleep(1)
                continue
            body = await read_body(page)
            if portal_rejected(body):
                raise PortalRejected
            if not is_login(page) and (
                dashboard_data(body).recognized
                or re.search(r"(?im)^\s*(?:log out|sign out)\s*$", body)
                or urlsplit(page.url).path.rstrip("/") == "/en/dashboard"
            ):
                return
        except BrowserError:
            pass
        await asyncio.sleep(1)
    raise NeedsSignIn


async def wait_for_cards(page):
    for _ in range(10):
        body = await read_body(page)
        if portal_rejected(body):
            raise PortalRejected
        if is_login(page):
            raise NeedsSignIn
        data = dashboard_data(body)
        if len(data.metrics) == 3 and len(data.eligibility) == 3:
            return data
        await asyncio.sleep(0.5)
    return data


async def scoped_details(page):
    return await page.evaluate(
        r"""(labels) => {
            const norm = (text) => text.trim().replace(/\s+/g, " ").toLowerCase();
            const links = {};
            for (const label of labels) {
                const element = [...document.querySelectorAll("main *, body *")].find(
                    (node) => node.childElementCount === 0 && norm(node.textContent) === label && node.getClientRects().length
                );
                let parent = element?.parentElement;
                for (let depth = 0; parent && depth < 6; depth++, parent = parent.parentElement) {
                    const details = [...parent.querySelectorAll("a[href]")].filter(
                        (node) => norm(node.innerText).startsWith("view details")
                    );
                    if (details.length > 1) break;
                    if (details.length === 1) {
                        links[label] = details[0].href;
                        break;
                    }
                }
            }
            return links;
        }""",
        list(METRIC_LABELS),
    )


async def portal_links(page):
    return await page.locator("a[href]").evaluate_all(
        """elements => elements.filter(e => e.getClientRects().length).map(e => [e.innerText.trim(), e.href])"""
    )


def safe_link(url):
    return allowed_cbs_url(url) and not BLOCKED_ACTION.search(urlsplit(url).path)


async def collect(context, page, job, donor_zone):
    data = await wait_for_cards(page)
    details = await scoped_details(page)
    links = await portal_links(page)
    targets = [(METRIC_LABELS[label], url) for label, url in details.items()]
    for label, target in (("history", HISTORY_LINK), ("appointments", APPOINTMENT_LINK)):
        match = next((url for name, url in links if target.fullmatch(name)), None)
        if match:
            targets.append((label, match))

    seen = set()
    for section, url in targets:
        if not safe_link(url) or url.rstrip("/") == DASHBOARD_URL or (section, url) in seen:
            continue
        if not await still_active(job):
            raise Cancelled
        seen.add((section, url))
        child = await context.new_page()
        try:
            response = await child.goto(url, wait_until="domcontentloaded", timeout=11000)
            if is_login(child):
                if portal_rejected(await read_body(child)):
                    raise PortalRejected
                raise NeedsSignIn
            if portal_rejected(await read_body(child)):
                raise PortalRejected
            if not response or not response.ok:
                continue
            if section == "appointments":
                for _ in range(8):
                    valid, records, empty = appointment_history(await child.content(), donor_zone)
                    if valid:
                        data.appointments_valid = True
                        data.appointments.extend(records)
                        data.no_upcoming_appointments |= empty
                        break
                    await asyncio.sleep(0.35)
            else:
                for _ in range(8):
                    valid, records = donation_history(await child.content(), None if section == "history" else section)
                    if valid:
                        data.history_valid = True
                        data.donations.extend(records)
                        break
                    await asyncio.sleep(0.35)
        except BrowserError:
            continue
        finally:
            await child.close()
    if any(row['status'] == 'scheduled' for row in data.appointments):
        data.no_upcoming_appointments = False
    if not data.recognized:
        raise UnknownPortal
    return data


async def terminate(process):
    if process and process.returncode is None:
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 3)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


@asynccontextmanager
async def virtual_display():
    flags = {"stdout": asyncio.subprocess.DEVNULL, "stderr": asyncio.subprocess.DEVNULL}
    reader, writer = os.pipe()
    display = None
    vnc = None
    try:
        try:
            display = await asyncio.create_subprocess_exec(
                "Xvfb", "-displayfd", str(writer), "-screen", "0", "1240x820x24", "-nolisten", "tcp",
                "-noreset", pass_fds=(writer,), **flags,
            )
        finally:
            os.close(writer)
        with os.fdopen(reader, "rb", closefd=False) as stream:
            number = await asyncio.wait_for(asyncio.to_thread(stream.readline, 12), 6)
        if not number.strip().isdigit():
            raise RuntimeError("Virtual display did not start.")
        display_name = ":" + number.decode().strip()
        with socket.socket() as port_socket:
            port_socket.bind(("127.0.0.1", 0))
            port = port_socket.getsockname()[1]
        vnc = await asyncio.create_subprocess_exec(
            "x11vnc", "-display", display_name, "-rfbport", str(port), "-listen", "127.0.0.1",
            "-forever", "-nosel", "-nopw", "-quiet", "-noxdamage", "-no6", **flags,
        )
        for _ in range(30):
            try:
                connection, writer_probe = await asyncio.open_connection("127.0.0.1", port)
                writer_probe.close()
                await writer_probe.wait_closed()
                break
            except OSError:
                if vnc.returncode is not None:
                    raise RuntimeError("Private browser viewer did not start.")
                await asyncio.sleep(0.2)
        else:
            raise RuntimeError("Private browser viewer timed out.")
        yield display_name, port
    finally:
        os.close(reader)
        await terminate(vnc)
        await terminate(display)


class Worker:
    def __init__(self):
        self.fernet = Fernet(os.environ["CBS_SESSION_KEY"].encode())
        if not settings.BROWSER_BRIDGE_KEY:
            raise RuntimeError("BROWSER_BRIDGE_KEY is required.")
        self.view_port = None
        self.view_job = None
        self.viewer = None

    async def bridge(self, websocket):
        auth = websocket.request.headers.get("Authorization", "")
        if not hmac.compare_digest(auth, f"Bearer {settings.BROWSER_BRIDGE_KEY}"):
            await websocket.close(code=4401)
            return
        if websocket.request.path != f"/{self.view_job}" or not self.view_port or self.viewer:
            await websocket.close(code=4403)
            return
        self.viewer = websocket
        writer = None
        tasks = []
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", self.view_port)

            async def to_web():
                while chunk := await reader.read(65536):
                    await websocket.send(chunk)

            async def to_browser():
                async for chunk in websocket:
                    if isinstance(chunk, bytes):
                        writer.write(chunk)
                        await writer.drain()

            tasks = [asyncio.create_task(to_web()), asyncio.create_task(to_browser())]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        except (OSError, ConnectionClosed):
            pass
        finally:
            if self.viewer is websocket:
                self.viewer = None
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if writer:
                writer.close()
                with suppress(OSError):
                    await writer.wait_closed()

    async def create_browser(self, playwright, display_name=None):
        environment = dict(os.environ)
        for key in ("DJANGO_SECRET_KEY", "CBS_SESSION_KEY", "BROWSER_BRIDGE_KEY", "POSTGRES_PASSWORD"):
            environment.pop(key, None)
        if display_name:
            environment["DISPLAY"] = display_name
        return await playwright.chromium.launch(
            headless=display_name is None, channel="chromium", chromium_sandbox=True, env=environment,
            args=["--disable-extensions", "--no-default-browser-check", "--disable-sync",
                  "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                  *(["--kiosk", "--window-size=1240,820"] if display_name else [])],
        )

    async def context(self, browser, state=None, interactive=False):
        context = await browser.new_context(
            storage_state=state, locale="en-CA", viewport={"width": 1240, "height": 820},
            accept_downloads=False, service_workers="block",
        )
        async def filter_request(route):
            await network_filter(route, interactive)

        async def block_socket(route):
            await route.close()

        await context.route("**/*", filter_request)
        await context.route_web_socket("**/*", block_socket)
        return context

    async def connect(self, playwright, job):
        async with virtual_display() as (display, port):
            browser = await self.create_browser(playwright, display)
            try:
                context = await self.context(browser, interactive=True)
                page = await dashboard_page(context)
                self.view_job, self.view_port = job.pk, port
                if not await browser_ready(job, True):
                    raise Cancelled
                await wait_for_login(page, job)
                if page.url.rstrip("/") != DASHBOARD_URL:
                    await page.goto(DASHBOARD_URL, wait_until="domcontentloaded", timeout=25000)
                return await context.storage_state(indexed_db=True)
            finally:
                self.view_job, self.view_port = None, None
                await browser_ready(job, False)
                try:
                    if self.viewer:
                        await self.viewer.close()
                finally:
                    await browser.close()

    async def run_job(self, playwright, job, encrypted, zone):
        try:
            if job.kind == "connect":
                state = await self.connect(playwright, job)
            elif encrypted:
                state = json.loads(self.fernet.decrypt(bytes(encrypted)))
            else:
                raise NeedsSignIn
            browser = await self.create_browser(playwright)
            try:
                context = await self.context(browser, state)
                page = await dashboard_page(context)
                data = await collect(context, page, job, zone)
                updated = self.fernet.encrypt(json.dumps(await context.storage_state(indexed_db=True)).encode())
            finally:
                await browser.close()
            detail = ""
            if data.partial:
                detail = "Some CBS fields or detail pages could not be read. Previous data was kept wherever a section was unavailable."
            await finish(job, "partial" if data.partial else "connected", detail, data, updated)
        except Cancelled:
            return
        except NeedsSignIn:
            await finish(job, "needs_sign_in", "CBS sign-in is required to refresh your data.")
        except UnknownPortal:
            await finish(job, "error", "CBS did not show a recognized donor dashboard.")
        except PortalRejected:
            await finish(
                job, "portal_rejected",
                "CBS rejected this browser request. You can import dashboard values from your signed-in browser.",
            )
        except Exception as error:
            log.warning("CBS operation stopped (%s).", type(error).__name__)
            await finish(job, "error", "The browser could not complete the CBS refresh. Try again or reconnect.")

    async def run(self):
        await recover()
        async with async_playwright() as playwright, serve(
            self.bridge, "0.0.0.0", 8765, subprotocols=["binary"], max_size=16 * 1024 * 1024,
        ):
            log.info("CBS worker is ready.")
            scheduled_at = 0
            while True:
                try:
                    now = asyncio.get_running_loop().time()
                    if now >= scheduled_at:
                        await db(enqueue_due)()
                        scheduled_at = now + 60
                    job = await next_job()
                    if job:
                        await self.run_job(playwright, *job)
                except Exception as error:
                    log.warning("Worker will retry (%s).", type(error).__name__)
                await asyncio.sleep(1)
