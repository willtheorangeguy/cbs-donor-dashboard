import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class DonationType(models.TextChoices):
    BLOOD = "blood", "Whole blood"
    PLASMA = "plasma", "Plasma"
    PLATELETS = "platelets", "Platelets"


class DonorSettings(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    timezone = models.CharField(max_length=64, default="America/Winnipeg")


class Invite(models.Model):
    digest = models.CharField(max_length=64, unique=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True)
    grants_admin = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["grants_admin"], condition=Q(grants_admin=True, used_at__isnull=True),
            name="one_unused_admin_invite",
        )]


class Donation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    donated_on = models.DateField()
    kind = models.CharField(max_length=12, choices=DonationType)
    source_key = models.CharField(max_length=200, blank=True)
    hemoglobin = models.PositiveIntegerField(null=True)
    bleed_time = models.PositiveIntegerField(null=True)
    collection_volume = models.PositiveIntegerField(null=True)
    manual_values = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-donated_on", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "source_key"], condition=~Q(source_key=""),
                name="unique_cbs_donation",
            ),
        ]


class MetricSnapshot(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    metric = models.CharField(max_length=20)
    value = models.PositiveIntegerField(null=True)
    observed_at = models.DateTimeField(null=True)
    manual_value = models.PositiveIntegerField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "metric"], name="unique_metric_snapshot")]


class Eligibility(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=12, choices=DonationType)
    cbs_date = models.DateField(null=True)
    manual_date = models.DateField(null=True)
    observed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "kind"], name="unique_eligibility_type")]


class Appointment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    source_key = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=DonationType)
    starts_at = models.DateTimeField()
    timezone = models.CharField(max_length=64)
    location = models.CharField(max_length=250, blank=True)
    status = models.CharField(max_length=12, choices=[
        ("scheduled", "Scheduled"), ("cancelled", "Cancelled"), ("removed", "Removed"),
    ], default="scheduled")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["starts_at", "id"]
        constraints = [models.UniqueConstraint(fields=["owner", "source_key"], name="unique_cbs_appointment")]


class ApiToken(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    digest = models.CharField(max_length=64, unique=True)
    scopes = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class CbsConnection(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    encrypted_state = models.BinaryField(null=True)
    status = models.CharField(max_length=20, default="disconnected")
    last_attempt_at = models.DateTimeField(null=True)
    last_success_at = models.DateTimeField(null=True)
    detail = models.CharField(max_length=255, blank=True)


class SyncJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=10, choices=[("connect", "Connect"), ("sync", "Sync")])
    status = models.CharField(max_length=12, default="queued")
    browser_ready = models.BooleanField(default=False)
    browser_session = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(
            fields=["owner"], condition=Q(status__in=["queued", "running"]),
            name="one_active_job_per_donor",
        )]
