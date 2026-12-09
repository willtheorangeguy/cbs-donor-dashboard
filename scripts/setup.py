"""Generate deployment secrets once, without printing them."""
import base64
import os
from pathlib import Path
import secrets

target = Path(__file__).resolve().parents[1] / ".env"
settings = {
    "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
    "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
    "BROWSER_BRIDGE_KEY": secrets.token_urlsafe(32),
    "CBS_SESSION_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
}
try:
    with open(target, "x", encoding="utf-8", opener=lambda path, flags: os.open(path, flags, 0o600)) as env:
        env.write("".join(f"{name}={value}\n" for name, value in settings.items()))
        env.write("APP_ORIGIN=http://localhost:8080\n")
except FileExistsError:
    print(".env already exists.")
else:
    print("Created .env.")
