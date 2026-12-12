import os
from pathlib import Path
import secrets
from tempfile import NamedTemporaryFile

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from donors.api import token_digest
from donors.models import ApiToken


class Command(BaseCommand):
    help = "Pair this deployment's Firefox profile with an existing dashboard account."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, *args, username, **options):
        path = os.getenv("FIREFOX_PAIRING_DIR")
        if not path:
            raise CommandError("The Firefox pairing volume is not configured.")
        owner = get_user_model().objects.filter(username=username, is_active=True).first()
        if owner is None:
            raise CommandError("Unknown or inactive dashboard account.")
        token = secrets.token_urlsafe(32)
        secret = "cbs_" + token
        target = Path(path) / "token"
        with NamedTemporaryFile(mode="w", dir=path, delete=False) as temp:
            temp.write(secret)
        try:
            with transaction.atomic():
                if target.exists():
                    existing = ApiToken.objects.filter(digest=token_digest(target.read_text().strip())).first()
                    if existing and existing.owner_id == owner.pk:
                        self.stdout.write("Firefox is already paired with this account.")
                        return
                    raise CommandError("This profile already has a pairing. Use a fresh profile and pairing volume to change donors.")
                ApiToken.objects.create(owner=owner, name="Homelab Firefox", digest=token_digest(secret), scopes=["capture"])
                os.link(temp.name, target)
        finally:
            Path(temp.name).unlink(missing_ok=True)
        self.stdout.write("Firefox is paired. Sign in to CBS in the deployment's Firefox viewer.")
