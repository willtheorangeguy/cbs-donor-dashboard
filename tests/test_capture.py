from django.contrib.auth import get_user_model
from django.test import TestCase

from donors.api import token_digest
from donors.models import ApiToken, MetricSnapshot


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
