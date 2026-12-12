from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from donors.api import token_digest
from donors.models import ApiToken, CbsConnection, MetricSnapshot


class BrowserCaptureTests(TestCase):
    def test_capture_requires_write_scope_and_updates_the_token_owner(self):
        owner = get_user_model().objects.create_user("capture-test")
        token = ApiToken.objects.create(owner=owner, digest=token_digest("cbs_example"), scopes=["hemoglobin"])
        def submit(value):
            return self.client.post("/cbs/capture/", f"My hemoglobin level\n{value} g/L",
                                    content_type="text/plain", HTTP_AUTHORIZATION="Bearer cbs_example")
        self.assertEqual(submit(140).status_code, 403)
        token.scopes = ["capture"]
        token.save()
        self.assertEqual(submit(140).json(), {"imported": 1})
        self.assertEqual(submit(145).status_code, 200)
        self.assertEqual(MetricSnapshot.objects.get(owner=owner).value, 145)
        token.delete()
        self.assertEqual(submit(150).status_code, 401)

class FirefoxOverviewTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.pairing = Path(directory)
        self.enterContext(self.settings(
            FIREFOX_PAIRING_DIR=directory, BROWSER_BRIDGE_URL="ws://worker:8765",
            BROWSER_BRIDGE_KEY="fixture",
        ))
        self.enterContext(patch.dict("os.environ", {"FIREFOX_PAIRING_DIR": directory}))
        users = get_user_model().objects
        self.owner = users.create_user("paired", is_staff=True)
        self.other = users.create_user("other", is_staff=True)
        self.client.force_login(self.owner)

    def test_pairing_is_idempotent_and_cannot_assign_existing_profile_to_someone_else(self):
        self.assertContains(self.client.get("/"), "Pair Firefox with my account")
        self.assertRedirects(self.client.post("/cbs/pair-firefox/"), "/")
        secret = (self.pairing / "token").read_text()
        self.assertRedirects(self.client.post("/cbs/pair-firefox/"), "/")
        self.client.force_login(self.other)
        self.assertRedirects(self.client.post("/cbs/pair-firefox/"), "/")
        self.assertEqual((self.pairing / "token").read_text(), secret)
        self.assertEqual(ApiToken.objects.get(digest=token_digest(secret)).owner, self.owner)
        self.assertEqual(ApiToken.objects.count(), 1)
        self.assertEqual(self.client.post("/cbs/firefox-refresh/").status_code, 404)

    def test_firefox_status_and_refresh_are_visible_only_to_paired_owner(self):
        CbsConnection.objects.create(owner=self.owner, status="error", detail="Old Chromium error")
        self.client.post("/cbs/pair-firefox/")
        secret = (self.pairing / "token").read_text()
        status = self.client.post("/cbs/firefox-status/", "rejected", content_type="text/plain",
                                  headers={"Authorization": f"Bearer {secret}"})
        self.assertEqual(status.status_code, 200)
        overview = self.client.get("/")
        self.assertContains(overview, "CBS rejected the Firefox request")
        self.assertContains(overview, "Refresh Firefox")
        self.assertNotContains(overview, "Old Chromium error")
        self.assertNotContains(overview, 'action="/cbs/connect/"')
        self.assertEqual(self.client.get("/cbs/firefox-refresh/").status_code, 405)
        self.assertRedirects(self.client.post("/cbs/firefox-refresh/"), "/")
        self.assertTrue((self.pairing / "refresh").is_file())
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get("/"), "CBS rejected the Firefox request")

    def test_browser_bridge_controls_are_available_on_chromium_only_installs(self):
        with self.settings(FIREFOX_PAIRING_DIR=""):
            self.assertContains(self.client.get("/"), 'action="/cbs/connect/"')
