from datetime import timedelta
import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from donors.api import token_digest
from donors.models import Invite


class Command(BaseCommand):
    help = "Print a one-use invitation to create the first app administrator."

    @transaction.atomic
    def handle(self, *args, **options):
        if get_user_model().objects.filter(is_staff=True).exists():
            raise CommandError("An administrator already exists.")
        now = timezone.now()
        Invite.objects.filter(grants_admin=True, used_at=None).update(used_at=now)
        code = secrets.token_urlsafe(32)
        Invite.objects.create(
            digest=token_digest(code), expires_at=now + timedelta(days=1), grants_admin=True,
        )
        self.stdout.write(code)
