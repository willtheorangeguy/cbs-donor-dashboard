from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import CbsConnection, SyncJob

ACTIVE = ("queued", "running")
CONNECT_TTL = timedelta(minutes=10)


def lock_owner(owner_id):
    return get_user_model().objects.select_for_update().get(pk=owner_id)


@transaction.atomic
def enqueue(owner, kind, browser_session=""):
    lock_owner(owner.pk)
    current = SyncJob.objects.filter(owner=owner, status__in=ACTIVE).first()
    if current:
        return current, False
    connection = CbsConnection.objects.filter(owner=owner).first()
    if kind == "sync" and (
        not connection or not connection.encrypted_state or connection.status in {"needs_sign_in", "portal_rejected"}
    ):
        return None, False
    return SyncJob.objects.create(owner=owner, kind=kind, browser_session=browser_session), True


@transaction.atomic
def disconnect(owner):
    lock_owner(owner.pk)
    SyncJob.objects.filter(owner=owner, status__in=ACTIVE).update(
        status="cancelled", browser_ready=False, completed_at=timezone.now(),
    )
    CbsConnection.objects.filter(owner=owner).update(
        encrypted_state=None, status="disconnected", detail="",
    )


def enqueue_due():
    due = timezone.now() - timedelta(hours=settings.SYNC_INTERVAL_HOURS)
    owners = CbsConnection.objects.filter(
        last_attempt_at__lte=due, encrypted_state__isnull=False, owner__is_active=True,
    ).exclude(status__in=["needs_sign_in", "portal_rejected"]).select_related("owner").defer("encrypted_state")
    for link in owners:
        enqueue(link.owner, "sync")
