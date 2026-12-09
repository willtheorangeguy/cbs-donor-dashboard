from datetime import date, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from donors.models import Donation, MetricSnapshot


class TrendTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_user("trend-donor")
        cls.other = get_user_model().objects.create_user("another-trend-donor")

    def setUp(self):
        self.client.force_login(self.owner)

    def test_dated_trends_keep_gaps_and_effective_values_without_plotting_snapshots(self):
        MetricSnapshot.objects.create(owner=self.owner, metric="hemoglobin", manual_value=155)
        Donation.objects.create(owner=self.other, donated_on=date(2024, 1, 1), kind="blood", hemoglobin=198)
        Donation.objects.create(owner=self.owner, donated_on=date(2024, 1, 5), kind="plasma", collection_volume=0)
        Donation.objects.create(owner=self.owner, donated_on=date(2024, 1, 2), kind="blood",
                                hemoglobin=132, bleed_time=540, manual_values={"hemoglobin": 138})

        metrics = {metric["key"]: metric for metric in self.client.get("/").context["metrics"]}
        hemoglobin = metrics["hemoglobin"]
        self.assertEqual(hemoglobin["display"], "155")
        self.assertEqual(hemoglobin["reading_count"], 1)
        self.assertEqual(hemoglobin["chart"], [
            {"date": "2024-01-02", "type": "Whole blood", "value": 138, "source": "manual"},
            {"date": "2024-01-05", "type": "Plasma", "value": None, "source": None},
        ])
        self.assertEqual(metrics["bleed_time"]["chart"][0]["value"], 540)
        self.assertEqual(metrics["collection_volume"]["chart"][1]["value"], 0)

    def test_date_and_donation_type_filters_apply_to_history_and_trends(self):
        dates = [
            (date(2024, 3, 31), "blood"),
            (date(2024, 4, 1), "blood"),
            (date(2024, 5, 2), "plasma"),
            (date(2024, 6, 29), "blood"),
            (date(2024, 6, 30), "blood"),
        ]
        Donation.objects.bulk_create([
            Donation(owner=self.owner, donated_on=day, kind=kind, hemoglobin=140) for day, kind in dates
        ])
        with patch("donors.views.timezone.localdate", return_value=date(2024, 6, 29)):
            response = self.client.get("/", {"type": "blood", "period": "90d"})
        self.assertEqual(
            [point["date"] for point in response.context["metrics"][0]["chart"]], ["2024-04-01", "2024-06-29"],
        )
        self.assertEqual(
            [item["record"].donated_on for item in response.context["history"]], [date(2024, 6, 29), date(2024, 4, 1)],
        )

    def test_all_time_trend_includes_readings_before_the_first_history_page(self):
        start = date(2018, 1, 1)
        Donation.objects.bulk_create([
            Donation(owner=self.owner, donated_on=start + timedelta(days=day), kind="plasma", hemoglobin=140)
            for day in range(301)
        ])
        response = self.client.get("/", {"period": "all", "page": 2})
        self.assertEqual(len(response.context["history"]), 25)
        self.assertEqual(response.context["metrics"][0]["reading_count"], 301)
        self.assertEqual(response.context["metrics"][0]["chart"][0]["date"], start.isoformat())
        self.assertContains(response, "period=all&amp;page=3")

    def test_undated_value_shows_empty_chart_with_a_path_to_add_a_dated_reading(self):
        MetricSnapshot.objects.create(owner=self.owner, metric="collection_volume", manual_value=470)
        response = self.client.get("/")
        self.assertContains(response, "add a dated donation")
        self.assertNotContains(response, "<canvas")
        self.assertContains(response, "Undated")

    def test_metric_pencils_attach_pasted_readings_to_one_donation(self):
        values = {"hemoglobin": ("151", 151), "bleed_time": ("9:09", 549), "collection_volume": ("472", 472)}
        for metric, (display, value) in values.items():
            MetricSnapshot.objects.create(owner=self.owner, metric=metric, manual_value=value)
            edit = self.client.get(f"/metrics/{metric}/edit/")
            self.assertEqual(edit.context["form"][metric].value(), display)
            self.assertContains(edit, 'type="date"')
            self.assertRedirects(self.client.post(f"/metrics/{metric}/edit/", {
                metric: display, "donated_on": "2024-07-02",
            }), "/")
        row = Donation.objects.get(owner=self.owner)
        self.assertEqual(row.donated_on, date(2024, 7, 2))
        self.assertEqual(row.manual_values, {key: value for key, (_, value) in values.items()})
        self.assertFalse(MetricSnapshot.objects.filter(owner=self.owner).exclude(manual_value=None).exists())
        response = self.client.get("/")
        self.assertTrue(all(metric["reading_count"] == 1 for metric in response.context["metrics"]))

    def test_editing_a_manual_donation_date_moves_all_measurements(self):
        row = Donation.objects.create(owner=self.owner, donated_on=date(2024, 7, 2), kind="blood",
                                      manual_values={"hemoglobin": 143, "collection_volume": 472})
        url = f"/donations/{row.pk}/edit/hemoglobin/"
        self.assertContains(self.client.get(url), 'value="2024-07-02"')
        self.assertRedirects(self.client.post(url, {"hemoglobin": 145, "donated_on": "2024-07-03"}), "/")
        row.refresh_from_db()
        self.assertEqual(row.donated_on, date(2024, 7, 3))
        self.assertEqual(row.manual_values, {"hemoglobin": 145, "collection_volume": 472})

    def test_type_resolves_same_day_donations_without_affecting_other_records(self):
        day = date(2024, 7, 2)
        blood = Donation.objects.create(owner=self.owner, donated_on=day, kind="blood", source_key="original")
        plasma = Donation.objects.create(owner=self.owner, donated_on=day, kind="plasma")
        other = Donation.objects.create(owner=self.other, donated_on=day, kind="blood")
        url = "/metrics/hemoglobin/edit/"
        values = {"hemoglobin": 147, "donated_on": day.isoformat()}
        self.assertContains(self.client.post(url, values), "Several donations match this date.")
        self.assertRedirects(self.client.post(url, {**values, "kind": "blood"}), "/")
        for row in (blood, plasma, other):
            row.refresh_from_db()
        self.assertEqual(blood.manual_values, {"hemoglobin": 147})
        self.assertEqual(plasma.manual_values, {})
        self.assertEqual(other.manual_values, {})
        self.assertNotContains(self.client.get(f"/donations/{blood.pk}/edit/hemoglobin/"), 'type="date"')

    def test_dated_metric_requires_a_value(self):
        response = self.client.post("/metrics/hemoglobin/edit/", {"donated_on": "2024-07-02"})
        self.assertContains(response, "Enter a value to save a dated reading.")
        self.assertFalse(Donation.objects.filter(owner=self.owner).exists())
