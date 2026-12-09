from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from donors.importer import apply_data
from donors.jobs import enqueue, enqueue_due
from donors.models import Appointment, CbsConnection, Donation, Eligibility, MetricSnapshot, SyncJob
from donors.portal import PortalData


class ImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("import-donor")
        cls.other = get_user_model().objects.create_user("other-import-donor")

    def donation(self, source_id="", kind="blood", **values):
        return {"id": source_id, "kind": kind, "day": date(2024, 1, 1), "readings": values}

    def appointment(self, source_id="", starts_at=None, status="scheduled"):
        return {
            "id": source_id, "kind": "plasma", "location": "Synthetic centre",
            "starts_at": starts_at or datetime(2030, 9, 1, 12, tzinfo=UTC),
            "timezone": "America/Winnipeg", "status": status,
        }

    def test_import_rolls_back_all_records_when_a_later_write_fails(self):
        data = PortalData(metrics={"hemoglobin": 150}, eligibility={"blood": date(2024, 2, 1)},
                          appointments=[self.appointment("synthetic")])
        with patch("donors.importer.update_appointment", side_effect=RuntimeError("Test rollback")):
            with self.assertRaisesMessage(RuntimeError, "Test rollback"):
                apply_data(self.owner.pk, data)
        self.assertFalse(MetricSnapshot.objects.filter(owner=self.owner).exists())
        self.assertFalse(Eligibility.objects.filter(owner=self.owner).exists())

    def test_same_day_rows_with_distinct_types_and_ids_do_not_get_merged(self):
        records = [
            self.donation("blood-a", hemoglobin=135),
            self.donation("blood-b", hemoglobin=142),
            self.donation("plasma", kind="plasma", collection_volume=640),
            self.donation(kind="", bleed_time=590),
        ]
        for owner in (self.owner, self.other):
            apply_data(owner.pk, PortalData(donations=records))
            apply_data(owner.pk, PortalData(donations=records))
            rows = Donation.objects.filter(owner=owner)
            self.assertEqual(rows.count(), 3)
            self.assertCountEqual(rows.values_list("hemoglobin", flat=True), [135, 142, None])
            self.assertFalse(rows.exclude(bleed_time=None).exists())

    def test_receiving_a_stable_donation_id_keeps_existing_uuid(self):
        apply_data(self.owner.pk, PortalData(donations=[self.donation(hemoglobin=140)]))
        prior = Donation.objects.get(owner=self.owner)
        apply_data(self.owner.pk, PortalData(donations=[self.donation("stable-id", bleed_time=511)]))
        revised = Donation.objects.get(owner=self.owner)
        self.assertEqual(revised.pk, prior.pk)
        self.assertEqual((revised.hemoglobin, revised.bleed_time), (140, 511))

    def test_identical_appointment_import_preserves_update_timestamp(self):
        data = PortalData(appointments=[self.appointment("id")])
        apply_data(self.owner.pk, data)
        prior = Appointment.objects.get(owner=self.owner)
        apply_data(self.owner.pk, data)
        self.assertEqual(Appointment.objects.get(pk=prior.pk).updated_at, prior.updated_at)

    def test_unchanged_slot_with_new_upstream_id_keeps_appointment_uuid(self):
        apply_data(self.owner.pk, PortalData(appointments=[self.appointment()]))
        prior = Appointment.objects.get(owner=self.owner)
        apply_data(self.owner.pk, PortalData(appointments=[self.appointment("id")]))
        self.assertEqual(Appointment.objects.get(owner=self.owner).pk, prior.pk)

    def test_empty_upcoming_snapshot_preserves_past_and_other_donors_appointments(self):
        now = datetime(2024, 6, 1, tzinfo=UTC)
        for owner in (self.owner, self.other):
            apply_data(owner.pk, PortalData(appointments=[
                self.appointment("past", now - timedelta(days=1)),
                self.appointment("future", now + timedelta(days=1)),
            ]))
        with patch("donors.importer.timezone.now", return_value=now):
            apply_data(self.owner.pk, PortalData(no_upcoming_appointments=True))
        self.assertEqual(Appointment.objects.get(owner=self.owner, starts_at__lt=now).status, "scheduled")
        self.assertEqual(Appointment.objects.get(owner=self.owner, starts_at__gt=now).status, "removed")
        self.assertCountEqual(Appointment.objects.filter(owner=self.other).values_list("status", flat=True),
                              ["scheduled", "scheduled"])


class SchedulingTests(TestCase):
    @override_settings(SYNC_INTERVAL_HOURS=24)
    def test_only_due_connected_active_donors_are_scheduled_once(self):
        now = timezone.now()
        for username, hours, status, active, state in (
            ("due", 25, "connected", True, b"encrypted"),
            ("recent", 23, "connected", True, b"encrypted"),
            ("rejected", 25, "portal_rejected", True, b"encrypted"),
            ("sign-in", 25, "needs_sign_in", True, b"encrypted"),
            ("inactive", 25, "connected", False, b"encrypted"),
            ("missing", 25, "connected", True, None),
        ):
            owner = get_user_model().objects.create_user(username, is_active=active)
            CbsConnection.objects.create(owner=owner, encrypted_state=state, status=status,
                                         last_attempt_at=now - timedelta(hours=hours))
        enqueue_due()
        enqueue_due()
        self.assertEqual(list(SyncJob.objects.values_list("owner__username", "kind", "status")),
                         [("due", "sync", "queued")])

    def test_database_enforces_one_active_job_even_outside_scheduler(self):
        owner = get_user_model().objects.create_user("one-job")
        job, created = enqueue(owner, "connect", "test-session")
        self.assertTrue(created)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SyncJob.objects.create(owner=owner, kind="sync")
        job.status = "done"
        job.save(update_fields=["status"])
        self.assertTrue(enqueue(owner, "connect", "another-session")[1])
