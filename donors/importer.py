import hashlib

from django.db import transaction
from django.utils import timezone

from .models import Appointment, Donation, Eligibility, MetricSnapshot


def stable_key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def update_donation(owner_id, record, keys_by_day):
    day = record["day"]
    kind = record["kind"]
    same_day = Donation.objects.filter(owner_id=owner_id, donated_on=day).exclude(source_key="")
    if record["id"]:
        key = f"id:{stable_key(record['id'])}"
        current = Donation.objects.filter(owner_id=owner_id, source_key=key).first()
        if current is None and kind and len(keys_by_day.get((day, kind), ())) == 1:
            fallbacks = list(same_day.filter(source_key__in=[f"day:{day}:{kind}", f"day:{day}:"])[:2])
            if len(fallbacks) == 1:
                current = fallbacks[0]
    else:
        candidates = list((same_day.filter(kind=kind) if kind else same_day)[:2])
        if len(candidates) > 1:
            return
        current = candidates[0] if candidates else None
        key = current.source_key if current else f"day:{day}:{kind}"

    values = {"donated_on": day, **record["readings"]}
    if kind or current is None:
        values["kind"] = kind
    if current:
        values["source_key"] = key
        for name, value in values.items():
            setattr(current, name, value)
        current.save(update_fields=list(values))
    else:
        Donation.objects.create(owner_id=owner_id, source_key=key, **values)


def update_appointment(owner_id, record):
    source_id = record["id"]
    identity = f"{record['starts_at'].isoformat()}|{record['kind']}|{record['location']}"
    fallback_key = "slot:" + stable_key(identity)
    key = "id:" + stable_key(source_id) if source_id else fallback_key
    values = {name: value for name, value in record.items() if name != "id"}
    query = Appointment.objects.filter(owner_id=owner_id)
    current = query.filter(source_key=key).first()
    if not current and source_id:
        current = query.filter(source_key=fallback_key).first()
    if not current and not source_id:
        # Tables may omit the ID even when a more detailed view showed it earlier.
        candidates = list(query.filter(
            starts_at=values["starts_at"], kind=values["kind"], location=values["location"],
        )[:2])
        if len(candidates) == 1:
            current = candidates[0]
            key = current.source_key
    if current:
        values["source_key"] = key
        changed = [name for name, value in values.items() if getattr(current, name) != value]
        if changed:
            for name in changed:
                setattr(current, name, values[name])
            current.save(update_fields=[*changed, "updated_at"])
    else:
        Appointment.objects.create(owner_id=owner_id, source_key=key, **values)


@transaction.atomic
def apply_data(owner_id, data):
    now = timezone.now()
    for metric, value in data.metrics.items():
        MetricSnapshot.objects.update_or_create(
            owner_id=owner_id, metric=metric, defaults={"value": value, "observed_at": now},
        )
    for kind, day in data.eligibility.items():
        Eligibility.objects.update_or_create(
            owner_id=owner_id, kind=kind, defaults={"cbs_date": day, "observed_at": now},
        )

    keys_by_day = {}
    for record in data.donations:
        if record["id"]:
            keys_by_day.setdefault((record["day"], record["kind"]), set()).add(record["id"])
    for record in sorted(data.donations, key=lambda row: (bool(row["id"]), bool(row["kind"])), reverse=True):
        update_donation(owner_id, record, keys_by_day)

    for record in data.appointments:
        update_appointment(owner_id, record)
    if data.no_upcoming_appointments:
        Appointment.objects.filter(owner_id=owner_id, starts_at__gte=now, status="scheduled").update(
            status="removed", updated_at=now,
        )
