from datetime import datetime
from zoneinfo import ZoneInfo

from .models import CbsConnection, DonationType, Eligibility, MetricSnapshot

METRICS = {
    "hemoglobin": ("Hemoglobin", "g/L", "hemoglobin"),
    "bleed_time": ("Bleed time", "seconds", "bleed-time"),
    "collection_volume": ("Collection volume", "mL", "collection-volume"),
}
SCOPES = {
    "hemoglobin": "Hemoglobin",
    "bleed-time": "Bleed time",
    "collection-volume": "Collection volume",
    "donations": "Donation history and measurements",
    "eligibility": "Next donation dates",
    "appointments": "Appointments",
    "sync-status": "Sync status",
}
SYNC_LABELS = {
    "disconnected": "Disconnected",
    "connected": "Connected",
    "needs_sign_in": "Reconnect CBS",
    "portal_rejected": "CBS rejected the request",
    "partial": "Partial import",
    "error": "Sync needs attention",
}


def display_value(metric, value):
    if value is None:
        return "Unavailable"
    if metric == "bleed_time":
        minutes, seconds = divmod(value, 60)
        return f"{minutes}:{seconds:02d}"
    return str(value)


def reading(record, metric):
    raw = getattr(record, metric)
    manual = record.manual_values.get(metric)
    value = manual if manual is not None else raw
    if value is None:
        return None
    return {
        "value": value, "unit": METRICS[metric][1],
        "source": "manual" if manual is not None else "cbs",
        "observed_on": record.donated_on, "observed_at": None,
        "donation_id": record.id,
    }


def observations(query, metric):
    from django.db.models import Q

    return query.filter(Q(**{f"{metric}__isnull": False}) | Q(manual_values__has_key=metric))


def latest_reading(owner, query, metric):
    snapshot = MetricSnapshot.objects.filter(owner=owner, metric=metric).first()
    record = observations(query, metric).first()
    dated = reading(record, metric) if record else None
    if snapshot and snapshot.manual_value is not None:
        value, source = snapshot.manual_value, "manual"
    elif dated and (dated["source"] == "manual" or not snapshot or snapshot.value in (None, dated["value"])):
        return dated
    elif snapshot and snapshot.value is not None:
        value, source = snapshot.value, "cbs"
    else:
        return dated

    return {
        "value": value, "unit": METRICS[metric][1], "source": source,
        "observed_on": None, "observed_at": snapshot.observed_at if source == "cbs" else None,
        "donation_id": None,
    }


def eligibility_for(owner):
    existing = {item.kind: item for item in Eligibility.objects.filter(owner=owner)}
    local_today = datetime.now(ZoneInfo(donor_timezone(owner))).date()
    for kind, label in DonationType.choices:
        item = existing.get(kind)
        date = (item.manual_date or item.cbs_date) if item else None
        yield {
            "type": kind, "label": label, "next_date": date,
            "days_remaining": max(0, (date - local_today).days) if date else None,
            "source": ("manual" if item.manual_date else "cbs") if date else None,
            "observed_at": item.observed_at if item and item.cbs_date and not item.manual_date else None,
        }


def donor_timezone(owner):
    from .models import DonorSettings

    return DonorSettings.objects.filter(owner=owner).values_list("timezone", flat=True).first() or "America/Winnipeg"


def appointment_data(record):
    return {
        "id": record.id, "type": record.kind or None, "type_label": record.get_kind_display() or None,
        "starts_at": record.starts_at.isoformat(),
        "local_start": record.starts_at.astimezone(ZoneInfo(record.timezone)).isoformat(),
        "timezone": record.timezone, "location": record.location or None,
        "status": record.status, "updated_at": record.updated_at, "source": "cbs",
    }


def sync_data(owner, job=None):
    connection = CbsConnection.objects.filter(owner=owner).defer("encrypted_state").first()
    state = connection.status if connection else "disconnected"
    if job is None:
        job = owner.syncjob_set.first()
    return {
        "status": state, "label": SYNC_LABELS[state],
        "last_attempt_at": connection.last_attempt_at if connection else None,
        "last_success_at": connection.last_success_at if connection else None,
        "detail": connection.detail if connection else "",
        "job": job.status if job else None,
        "browser_ready": job.browser_ready if job else False,
    }
