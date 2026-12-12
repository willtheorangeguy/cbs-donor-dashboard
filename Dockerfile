FROM python:3.13-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home dashboard

FROM base AS viewer
RUN apt-get update && apt-get download novnc && dpkg-deb -x novnc_*.deb /novnc

FROM base AS web
RUN install -d -m 700 -o dashboard -g dashboard /pairing
COPY . .
COPY --from=viewer /novnc/usr/share/novnc/core /app/static/vendor/novnc/core
COPY --from=viewer /novnc/usr/share/novnc/vendor /app/static/vendor/novnc/vendor
COPY --from=viewer /novnc/usr/share/doc/novnc/copyright /app/static/vendor/novnc/COPYRIGHT
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput
USER dashboard
EXPOSE 8000
CMD ["uvicorn", "dashboard.asgi:application", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log"]

FROM base AS worker
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/chromium
COPY requirements-worker.txt .
RUN pip install --no-cache-dir -r requirements-worker.txt && \
    python -m playwright install --with-deps --no-shell chromium && \
    apt-get update && apt-get install -y --no-install-recommends x11vnc xvfb && \
    rm -rf /var/lib/apt/lists/*
COPY . .
USER dashboard
CMD ["python", "manage.py", "run_sync_worker"]
