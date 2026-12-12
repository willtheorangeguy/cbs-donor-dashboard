# Donor Dashboard

Donor Dashboard is a private, self-hosted dashboard for Canadian Blood Services (CBS) donors. It brings summary readings, dated trends, next-donation dates, and appointments into a local account. You can run it on a home server and read your records from other tools through scoped application programming interface (API) tokens. The project is independent of CBS.

## Key features

- Track hemoglobin, bleed time, and collection volume.
- Filter dated donation trends by date range and donation type.
- Import summary cards from a paired Firefox profile on a schedule.
- Record donations manually and override readings or eligibility dates.
- Invite additional donors to accounts with their own data and API tokens.

## Quick start

Extract `donor-dashboard-compose.zip` from the [latest release](https://github.com/willtheorangeguy/cbs-donor-dashboard/releases/latest) on a Linux AMD64 Docker host. Keep `docker-compose.yml` and `.env` in the same directory.

```sh
docker compose up -d --wait
docker compose exec web python manage.py bootstrap_invite
```

Use the printed code on the [registration page](http://localhost:8080/register/). The [getting started guide](./getting-started.md) walks through pairing Firefox and verifying the first import.

## Where to next

<div class="grid cards" markdown>

- **[Install](./installation.md)**

    Choose an image-only release, a source-built single file, or the PostgreSQL stack.

- **[Use the dashboard](./usage.md)**

    Import CBS cards, enter dated donations, and read charts.

- **[Operate your deployment](./deployment.md)**

    Manage access, inspect services, and connect from another machine.

- **[Integrate with the API](./api.md)**

    Create scoped tokens and read measurements or poll appointments.

</div>

## Support

File an [issue](https://github.com/willtheorangeguy/cbs-donor-dashboard/issues/new/choose) with your release tag, deployment method, and redacted symptoms. Keep donor data, login details, tokens, and browser session files private.
