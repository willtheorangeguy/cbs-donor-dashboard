"""Run only against a disposable Compose project configured with APP_ORIGIN=http://web:8000."""
import asyncio
import json
import os
import secrets
import unittest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dashboard.settings")

import django

django.setup()

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from playwright.async_api import async_playwright, expect

from donors.models import Appointment, CbsConnection, Donation, SyncJob
from donors.portal import DASHBOARD_URL
from donors.tests import APPOINTMENTS, DASHBOARD, DETAILS
from donors.worker import Worker, collect, dashboard_page, finish, virtual_display

APP = "http://web:8000"
PORTAL = "https://myaccount.blood.ca/en"


async def prohibit_external_requests(route):
    await route.abort()


def respond_with(body):
    async def respond(route):
        await route.fulfill(status=200, content_type="text/html", body=body)

    return respond


class ComposeBrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.worker = Worker()
        playwright = await self.enterAsyncContext(async_playwright())
        self.browser = await self.worker.create_browser(playwright)
        self.addAsyncCleanup(self.browser.close)

    async def make_donor(self):
        accounts = get_user_model().objects
        password = secrets.token_urlsafe(24)
        owner = await sync_to_async(accounts.create_user)(
            username=f"browser-smoke-{secrets.token_hex(8)}", password=password,
        )
        self.addAsyncCleanup(owner.adelete)
        return owner, password

    async def test_dashboard_forms_charts_login_and_token_lifecycle(self):
        owner, password = await self.make_donor()
        context = await self.browser.new_context()
        self.addAsyncCleanup(context.close)
        await context.route("**/*", prohibit_external_requests)

        async def allow_app(route):
            await route.continue_()

        await context.route(f"{APP}/**", allow_app)
        page = await context.new_page()
        await page.goto(APP)
        await expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
        await page.get_by_label("Username").fill(owner.username)
        await page.get_by_label("Password").fill(password)
        await page.get_by_role("button", name="Sign in").click()
        await expect(page.get_by_role("heading", name="Donation overview")).to_be_visible()

        await page.get_by_role("link", name="Import dashboard text").click()
        await page.get_by_label("CBS dashboard text").fill(DASHBOARD)
        await page.get_by_role("button", name="Save").click()
        await expect(page.get_by_role("status")).to_contain_text("Imported 5 missing dashboard values")
        await page.get_by_role("link", name="Add donation").click()
        await page.get_by_label("Donation date").fill("2024-04-03")
        await page.get_by_label("Hemoglobin").fill("133")
        await page.get_by_label("Bleed time").fill("10:07")
        await page.get_by_label("Collection volume").fill("480")
        await page.get_by_role("button", name="Save").click()
        await expect(page.locator("[data-chart].has-data")).to_have_count(3)
        await expect(page.get_by_role("row", name="Apr 3, 2024", exact=False)).to_have_count(1)
        await page.get_by_role("link", name="Add donation").click()
        await page.get_by_label("Donation date").fill("2024-05-04")
        await page.get_by_label("Hemoglobin").fill("142")
        await page.get_by_label("Bleed time").fill("11:04")
        await page.get_by_label("Collection volume").fill("491")
        await page.get_by_role("button", name="Save").click()
        for title, latest, prior in (
            ("hemoglobin", "142 g/L", "133 g/L"),
            ("bleed time", "11:04", "10:07"),
            ("collection volume", "491 mL", "480 mL"),
        ):
            chart = page.get_by_role("article", name=title, exact=False)
            await expect(chart.locator(".chart-reading")).to_contain_text(latest)
            await chart.get_by_role("button", name=f"Earlier {title} reading").press("Enter")
            await expect(chart.locator(".chart-reading")).to_contain_text(prior)
            await chart.get_by_role("button", name=f"Later {title} reading").click()
            await expect(chart.locator(".chart-reading")).to_contain_text(latest)
        await page.get_by_label("Date range").select_option("90d")
        await page.get_by_role("button", name="Apply").click()
        await expect(page.locator("[data-chart].has-data")).to_have_count(0)
        await page.get_by_label("Date range").select_option("all")
        await page.get_by_label("History and charts").select_option("platelets")
        await page.get_by_role("button", name="Apply").click()
        await expect(page.locator("[data-chart].has-data")).to_have_count(0)

        await page.get_by_role("link", name="API", exact=True).click()
        await page.get_by_label("Name").fill("Browser smoke")
        await page.get_by_label("Collection volume").check()
        await page.get_by_role("button", name="Create token").click()
        token = (await page.locator(".secret").inner_text()).strip()
        headers = {"Authorization": f"Bearer {token}"}
        response = await context.request.get(f"{APP}/api/v1/collection-volume", headers=headers)
        self.assertEqual(response.status, 200)
        body = await response.json()
        self.assertEqual(body["latest"]["value"], 465)
        self.assertEqual([item["value"] for item in body["history"]["results"]], [491, 480])
        forbidden = await context.request.get(f"{APP}/api/v1/hemoglobin", headers=headers)
        self.assertEqual(forbidden.status, 403)
        await page.get_by_role("button", name="Revoke").click()
        revoked = await context.request.get(f"{APP}/api/v1/collection-volume", headers=headers)
        self.assertEqual(revoked.status, 401)
        await page.get_by_role("link", name="Overview").click()
        await page.get_by_role("link", name="Edit collection volume", exact=True).click()
        await expect(page.get_by_label("Collection volume")).to_have_value("465")
        await page.get_by_label("Donation date").fill("2024-06-05")
        await page.get_by_role("button", name="Save").click()
        await expect(page.get_by_role("article", name="Collection volume").locator(".chart-reading")).to_contain_text("465 mL")
        await page.get_by_role("button", name="Sign out").click()
        await expect(page.get_by_role("heading", name="Sign in")).to_be_visible()

    async def test_docker_display_serves_rfb_without_a_public_interface(self):
        async with virtual_display() as (_, port):
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            try:
                header = await asyncio.wait_for(reader.readexactly(12), timeout=5)
                self.assertRegex(header, rb"^RFB [0-9]{3}\.[0-9]{3}\n$")
            finally:
                writer.close()
                await writer.wait_closed()

    async def load_portal(self, job, history, storage_state=None):
        context = await self.worker.context(self.browser, storage_state)
        try:
            await context.route("**/*", prohibit_external_requests)
            markup = (
                '<main><a href="/en/fixture-history">Donation history</a>'
                '<a href="/en/fixture-appointments">Appointments</a>'
                + "".join(f"<div>{line}</div>" for line in DASHBOARD.splitlines())
                + "</main>"
            )
            await context.route(DASHBOARD_URL, respond_with(markup))
            await context.route(f"{PORTAL}/fixture-history", respond_with(history))
            await context.route(f"{PORTAL}/fixture-appointments", respond_with(APPOINTMENTS))
            if storage_state is None:
                await context.add_cookies([{"name": "fixture", "value": "synthetic", "url": PORTAL}])
            self.assertEqual([cookie["name"] for cookie in await context.cookies()], ["fixture"])
            page = await dashboard_page(context)
            data = await collect(context, page, job, "America/Winnipeg")
            self.assertFalse(data.partial)
            state = self.worker.fernet.encrypt(json.dumps(await context.storage_state()).encode())
            await finish(job, "connected", "", data, state)
        finally:
            await context.close()

    async def test_synthetic_cbs_sync_and_repeat_import_with_saved_session(self):
        owner, _ = await self.make_donor()
        job = await SyncJob.objects.acreate(owner=owner, kind="sync", status="running")
        await self.load_portal(job, DETAILS)
        first = await Donation.objects.aget(owner=owner)
        appointment = await Appointment.objects.aget(owner=owner)
        connection = await CbsConnection.objects.aget(owner=owner)
        saved = bytes(connection.encrypted_state)
        self.assertNotIn(b"synthetic", saved)
        state = json.loads(self.worker.fernet.decrypt(saved))
        next_job = await SyncJob.objects.acreate(owner=owner, kind="sync", status="running")
        await self.load_portal(next_job, DETAILS.replace("137", "144"), state)
        final = await Donation.objects.aget(owner=owner)
        self.assertEqual(final.pk, first.pk)
        self.assertEqual(final.hemoglobin, 144)
        self.assertEqual((await Appointment.objects.aget(owner=owner)).pk, appointment.pk)


if __name__ == "__main__":
    if os.environ.get("DONOR_SMOKE_TEST") != "1" or settings.APP_ORIGIN != APP:
        raise SystemExit("Run with DONOR_SMOKE_TEST=1 in a disposable Compose project using APP_ORIGIN=http://web:8000.")
    unittest.main(verbosity=2)
