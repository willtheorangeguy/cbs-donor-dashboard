# Donor Dashboard

A private, self-hosted dashboard for Canadian Blood Services donors. It tracks hemoglobin, bleed time, collection volume, next-donation dates, and appointments. Each donor signs in to their own app account and connects their own CBS account. The project is independent of Canadian Blood Services.

## Run on a homelab

With Docker and Docker Compose installed, run these commands from this directory. The setup script requires Python 3 and creates the deployment secrets in `.env` once.

```sh
python scripts/setup.py
docker compose up -d --build
docker compose exec web python manage.py bootstrap_invite
```

Open [Donor Dashboard](http://localhost:8080) and use **Create an account with an invitation** with the bootstrap code to choose your administrator username and password. The bootstrap code can be used once and expires in 24 hours. Sign in and open **Access** to make single-use donor invitations.

The default listener is localhost only. For access from other devices, set `APP_ORIGIN=https://donors.example.net` and put the app behind your HTTPS reverse proxy. Forward the public Host header and WebSocket upgrades for `/ws/cbs/`. For a host-based reverse proxy, the existing loopback binding is sufficient. For a proxy on a different host, bind to a private interface and limit access to the proxy. For a containerized proxy on the same host, connect it to the Compose frontend network and target `web:8000`. Keep the database and browser bridge private. Set `FORWARDED_ALLOW_IPS` to your trusted proxy's address when you want forwarded client addressing.

Example Caddy configuration for a proxy running directly on the Docker host:

```caddy
donors.example.net {
    reverse_proxy 127.0.0.1:8080
}
```

## Connect CBS

1. Open **Connect CBS** and enter your CBS credentials into the CBS sign-in screen inside the private browser. Complete any verification shown by CBS.
2. The sign-in browser closes and the worker imports the donor-facing pages. The dashboard reports the result and remembers a reusable encrypted browser session. The app does not store your CBS password.
3. The worker refreshes daily by default. Use **Sync now** for an immediate refresh, **Reconnect CBS** when the web session expires, or **Disconnect** to clear the saved CBS session. Set `SYNC_INTERVAL_HOURS` in `.env` to adjust the interval.

CBS MyAccount screenshots confirm summary cards for all three measurements and all three eligibility dates. Dated measurements and appointments depend on the detail pages and the formats CBS exposes to your account. The importer keeps dashboard-only measurements as undated snapshots. A partial import keeps prior records and reports the outcome in the overview. Appointments with upstream IDs can be reconciled across changes. When the source omits IDs, the app keys records by appointment time, type, and location. When CBS supplies a local time without a time zone, the app uses your configured time zone. A newly reported time can then appear as a separate record until CBS explicitly confirms a cancellation or shows there are no upcoming appointments.

If CBS does not provide a value, the dashboard shows **Unavailable**. The pencil controls let you fill it in or override it locally. Clear the manual field to return to the CBS value. Final donation eligibility is determined by CBS.

If CBS rejects the sign-in in the Docker browser, open the CBS dashboard in your regular, signed-in browser. Copy the visible metric and eligibility card text, then use **Import dashboard text**. The app fills missing values and dates as manual entries, and discards the pasted text after processing.

### Troubleshooting

- Verify the database, web, and worker services with `docker compose ps` and inspect startup errors with `docker compose logs web worker`.
- If the browser view works on localhost but fails through the proxy, check that the public origin matches `APP_ORIGIN` exactly and that the proxy forwards the WebSocket upgrade.
- If Chromium fails to start, verify the Docker host supports user namespaces and the bundled Chromium seccomp profile. The worker starts Chromium with its sandbox enabled.
- If signed-in detail pages use an unrecognized layout, use manual entries and provide a redacted example of the visible labels and rows for parser work. Keep cookies, CBS credentials, and unredacted records private.

## API

Create a scoped token under **API** and store the displayed token in your integration's secrets. View the [OpenAPI contract](openapi.yaml) in the repository or at `/api/v1/openapi.yaml`.

```sh
curl -H "Authorization: Bearer $DONOR_API_TOKEN" \
  'http://localhost:8080/api/v1/collection-volume?type=blood&limit=10'
```

| Route | Scope |
| --- | --- |
| `/api/v1/hemoglobin` | `hemoglobin` |
| `/api/v1/bleed-time` | `bleed-time` |
| `/api/v1/collection-volume` | `collection-volume` |
| `/api/v1/donations` | `donations` |
| `/api/v1/eligibility` | `eligibility` |
| `/api/v1/appointments` | `appointments` |
| `/api/v1/sync-status` | `sync-status` |

For appointment reminders, use an appointments-only token. The appointment endpoint includes stable local IDs, start times, time zones, status, update timestamps, and an optional `changed_since` filter. Follow `next_offset` until it is null to finish a page sequence. If an integration polls incrementally, persist its checkpoint after receiving all pages for that poll.

## Back up and upgrade

- Back up `.env` and PostgreSQL separately in a private location. The browser session encryption key lives in `.env` and is needed to reuse any restored sessions.
- On a Linux host, save a database archive with `docker compose exec -T db pg_dump -Fc -U dashboard donor_dashboard > backup.dump`. On Windows PowerShell, give `pg_dump` a file inside the container, then copy it out with `docker compose cp` so the binary data is preserved.
- To restore to a fresh deployment, restore the original `.env` and start `db`. Copy the archive to the database container and run `docker compose exec db pg_restore -U dashboard -d donor_dashboard /tmp/backup.dump` before starting the app.
- To upgrade, back up the deployment, update the project files, then run `docker compose up -d --build`. Compose runs Django migrations before starting the web and worker services.

## Development

Install `requirements-test.txt` in a Python virtual environment, set `DJANGO_SECRET_KEY` to a development value, and run `python manage.py test`. This runs the Django, OpenAPI contract, parser, import, scheduling, and browser authorization tests. Without `POSTGRES_HOST`, Django uses SQLite.

The [Tests workflow](.github/workflows/tests.yml) runs on pushes to `main`, pull requests, and manual dispatches. It checks migrations and JavaScript, tests Python 3.13 and 3.14 on SQLite, and runs the same Django suite against PostgreSQL in a disposable Docker Compose project. The Compose job also runs Chromium smoke tests for login, manual import, charts, API tokens, the private browser display, and repeated CBS imports from synthetic pages. These jobs require no CBS account or repository secrets.

The Chromium seccomp profile in `docker/` comes from the [Playwright project](https://github.com/microsoft/playwright/blob/v1.64.1/utils/docker/seccomp_profile.json). Its upstream [license](docker/Playwright-LICENSE.txt) and [notice](docker/Playwright-NOTICE.txt) are included.
