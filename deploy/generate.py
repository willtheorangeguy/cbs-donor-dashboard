"""Generate the portable Compose file from the audited application and Firefox sources."""
import base64
import gzip
import io
from pathlib import Path
import tarfile
import textwrap

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "deploy"


def application_archive():
    names = ["manage.py", "openapi.yaml", "deploy/start_web.py"]
    for pattern in ("dashboard/**/*.py", "donors/**/*.py", "templates/**/*.html", "static/*.js", "static/*.css"):
        names.extend(str(p.relative_to(ROOT)) for p in ROOT.glob(pattern))
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w") as tar:
        for path in sorted((ROOT / name for name in names), key=lambda p: p.as_posix()):
            content = path.read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(path.relative_to(ROOT).as_posix())
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    encoded = base64.b64encode(gzip.compress(archive.getvalue(), mtime=0)).decode()
    return "\n".join(textwrap.wrap(encoded, 100))


def inline_file(source, path, destination, mode="644"):
    return f"COPY --chmod={mode} <<'END_FILE' {destination}\n{(source / path).read_text(encoding='utf-8').rstrip()}\nEND_FILE"


def generate():
    web = """FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
""" + inline_file(ROOT, "requirements.txt", "/tmp/requirements.txt") + """
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd -m -u 1000 dashboard && install -d -m 700 -o dashboard -g dashboard /data /pairing
COPY <<'END_SOURCE' /tmp/app.b64
""" + application_archive() + """
END_SOURCE
RUN base64 -d /tmp/app.b64 | tar -xz && rm /tmp/app.b64 && DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput
USER dashboard
CMD ["python","deploy/start_web.py"]
"""
    source = ROOT / "docker" / "firefox-check"
    firefox = (source / "Dockerfile").read_text()
    firefox = firefox.replace("COPY --chmod=755 start.sh /usr/local/bin/start-check",
                              inline_file(source, "start.sh", "/usr/local/bin/start-check", "755"))
    firefox = firefox.replace("COPY capture.py cards.js import.user.js /opt/capture/", "\n".join(
        inline_file(source, name, f"/opt/capture/{name}") for name in ("capture.py", "cards.js", "import.user.js")))
    template = (HERE / "standalone.template").read_text()
    for name, recipe in (("WEB", web), ("FIREFOX", firefox)):
        template = template.replace("@" + name + "@", textwrap.indent(recipe.replace("$", "$$").rstrip(), "        "))
    (HERE / "docker-compose.yml").write_bytes(template.encode())


if __name__ == "__main__":
    generate()
