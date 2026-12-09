from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from donors.portal import (
    allowed_cbs_url, appointment_history, dashboard_data, donation_history,
    parse_date, parse_metric, parse_start,
)
from donors.tests import APPOINTMENTS, DASHBOARD, DETAILS


class PortalTests(SimpleTestCase):
    def test_display_date_formats_and_invalid_dates(self):
        expected = date(2024, 2, 29)
        for text in ("Thursday February 29, 2024", "29 Feb. 2024", "2024-02-29"):
            with self.subTest(text=text):
                self.assertEqual(parse_date(text), expected)
        for text in ("February 29, 2025", "03/04/2024", "2024-13-01", "Next Thursday"):
            with self.subTest(text=text):
                self.assertIsNone(parse_date(text))

    def test_metric_units_zero_and_invalid_values(self):
        for metric, text, expected in (
            ("hemoglobin", "139 grams / litre", 139),
            ("hemoglobin", "0", None),
            ("collection_volume", "0 mL", 0),
            ("collection_volume", "15 g/L", None),
            ("collection_volume", "-5", None),
            ("bleed_time", "7:07 minutes", 427),
            ("bleed_time", "427 seconds", 427),
            ("bleed_time", "7:60", None),
        ):
            with self.subTest(metric=metric, text=text):
                self.assertEqual(parse_metric(metric, text), expected)

    def test_partial_dashboard_does_not_take_values_from_next_card(self):
        body = "My hemoglobin level\nOut of range\nView Details\nMy bleed time\n08:42\nView Details"
        data = dashboard_data(body)
        self.assertTrue(data.recognized)
        self.assertTrue(data.partial)
        self.assertEqual(data.metrics, {"bleed_time": 522})
        self.assertEqual(data.eligibility, {})

    def test_dashboard_reports_complete_cards_even_with_explicit_unavailability(self):
        data = dashboard_data(DASHBOARD.replace("My hemoglobin level\n139", "My hemoglobin level\n—"))
        self.assertEqual(len(data.metrics), 3)
        self.assertIsNone(data.metrics["hemoglobin"])
        self.assertIsNone(data.eligibility["platelets"])
        self.assertFalse(dashboard_data("<h1>Temporary maintenance</h1>").recognized)

    def test_metric_detail_table_accepts_generic_measurement_column(self):
        html = "<table><thead><tr><th>Date</th><th>Result</th></tr></thead><tbody><tr><td>2024-06-04</td><td>18:01</td></tr></tbody></table>"
        valid, rows = donation_history(html, "bleed_time")
        self.assertTrue(valid)
        self.assertEqual(rows[0]["readings"], {"bleed_time": 1081})
        self.assertEqual(rows[0]["day"], date(2024, 6, 4))
        self.assertFalse(donation_history(html)[0])

    def test_hidden_and_unrecognized_history_tables_do_not_count(self):
        self.assertEqual(donation_history(f"<div hidden>{DETAILS}</div>"), (False, []))
        self.assertEqual(donation_history(DETAILS.replace("December 2, 2026", "malformed")), (False, []))

    def test_appointment_time_handles_offset_and_avoids_guessing_during_dst(self):
        zone = ZoneInfo("America/Winnipeg")
        result = parse_start("2024-11-03T01:30:00-06:00", "", zone)
        self.assertEqual(result.astimezone(UTC), datetime(2024, 11, 3, 7, 30, tzinfo=UTC))
        self.assertIsNone(parse_start("2024-11-03", "1:30 a.m.", zone))
        self.assertIsNone(parse_start("2024-03-10", "2:30 a.m.", zone))
        self.assertEqual(parse_start("2024-02-02", "12:00 p.m.", zone).hour, 12)

    def test_appointment_empty_and_cancellation_signals_are_distinct(self):
        valid, rows, empty = appointment_history(APPOINTMENTS.replace("Confirmed", "Cancelled"), "America/Winnipeg")
        self.assertTrue(valid)
        self.assertFalse(empty)
        self.assertEqual(rows[0]["status"], "cancelled")
        self.assertEqual(appointment_history("Unavailable due to maintenance", "America/Winnipeg"), (False, [], False))
        self.assertEqual(appointment_history("You have no upcoming appointments.", "America/Winnipeg"), (True, [], True))

    def test_portal_urls_are_exact_https_hosts_and_ports(self):
        self.assertTrue(allowed_cbs_url("https://myaccount.blood.ca:443/en/dashboard"))
        for url in ("http://myaccount.blood.ca/", "https://myaccount.blood.ca:444/", "https://myaccount.blood.ca.example/", "https://myaccount.blood.ca@127.0.0.1/", "file:///etc/hosts"):
            with self.subTest(url=url):
                self.assertFalse(allowed_cbs_url(url))
