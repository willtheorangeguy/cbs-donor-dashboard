"""Start the standalone dashboard using its persistent data directory."""
import os
from pathlib import Path
import secrets
import subprocess
import sys

secret_file = Path("/data/django-secret")
if not secret_file.exists():
    with open(secret_file, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
        stream.write(secrets.token_urlsafe(48))
subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], check=True)
os.execvp("uvicorn", ["uvicorn", "dashboard.asgi:application", "--host", "0.0.0.0",
                      "--port", "8000", "--proxy-headers", "--no-access-log"])
