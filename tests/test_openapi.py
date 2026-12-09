from datetime import UTC, date, datetime
from pathlib import Path
from unittest import SkipTest

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from donors.api import token_digest
from donors.data import SCOPES
from donors.models import ApiToken, Appointment, CbsConnection, Donation, Eligibility

try:
    import yaml
    from jsonschema import Draft202012Validator
    from openapi_spec_validator import validate
except ModuleNotFoundError as error:
    if error.name not in {"yaml", "jsonschema", "openapi_spec_validator"}:
        raise
    raise SkipTest("Install requirements-test.txt to validate the OpenAPI contract.") from error


class OpenApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        path = Path(settings.BASE_DIR) / "openapi.yaml"
        cls.spec = yaml.safe_load(path.read_text(encoding="utf-8"))
        cls.owner = get_user_model().objects.create_user("schema-donor")
        cls.token = "cbs_test_openapi"
        cls.api_token = ApiToken.objects.create(
            owner=cls.owner, name="contract", digest=token_digest(cls.token), scopes=list(SCOPES),
        )

    def check_body(self, path, response):
        responses = self.spec["paths"][path]["get"]["responses"]
        contract = responses[str(response.status_code)]
        if "$ref" in contract:
            contract = self.spec["components"]["responses"][contract["$ref"].rsplit("/", 1)[1]]
        validator = Draft202012Validator(
            {"$ref": "#/sample", "sample": contract["content"]["application/json"]["schema"],
             "components": self.spec["components"]},
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )
        validator.validate(response.json())

    def test_spec_is_valid_and_matches_api_scopes(self):
        validate(self.spec)
        self.assertEqual(set(self.spec["paths"]), {f"/api/v1/{name}" for name in SCOPES})
        served = self.client.get("/api/v1/openapi.yaml")
        self.assertEqual(served.status_code, 200)
        self.assertEqual(yaml.safe_load(b"".join(served.streaming_content)), self.spec)

    def test_success_responses_follow_contract_for_empty_and_populated_accounts(self):
        headers = {"Authorization": "Bearer " + self.token}
        for state in ("empty", "populated"):
            if state == "populated":
                Donation.objects.create(owner=self.owner, kind="blood", donated_on=date(2024, 1, 1),
                                        hemoglobin=138, bleed_time=571, collection_volume=488)
                Appointment.objects.create(owner=self.owner, source_key="synthetic", kind="plasma",
                                           starts_at=datetime(2030, 4, 2, 14, tzinfo=UTC),
                                           timezone="America/Winnipeg", status="cancelled")
                Eligibility.objects.create(owner=self.owner, kind="blood", cbs_date=date(2030, 5, 1))
                CbsConnection.objects.create(owner=self.owner, encrypted_state=b"opaque", status="connected")
            for path in self.spec["paths"]:
                with self.subTest(path=path, state=state):
                    response = self.client.get(path, headers=headers)
                    self.assertEqual(response.status_code, 200)
                    self.check_body(path, response)

    def test_error_responses_follow_contract(self):
        for path in self.spec["paths"]:
            with self.subTest(path=path, code=401):
                self.check_body(path, self.client.get(path))
        ApiToken.objects.filter(pk=self.api_token.pk).update(scopes=["appointments"])
        headers = {"Authorization": "Bearer " + self.token}
        self.check_body("/api/v1/hemoglobin", self.client.get("/api/v1/hemoglobin", headers=headers))
        self.check_body("/api/v1/appointments", self.client.get("/api/v1/appointments?limit=-1", headers=headers))
