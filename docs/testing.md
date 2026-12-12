# Testing

Run Django and contract tests with test dependencies installed and a development `DJANGO_SECRET_KEY`, as described in [Development setup](./development.md).

## Django and OpenAPI

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --noinput
```

These tests cover login and invitations, account isolation, browser authorization, parser and import behavior, scheduling, charts, and responses validated against the OpenAPI contract. Django creates a separate test database. By default it uses SQLite.

## Firefox userscript

```sh
node --test tests/firefox_capture.test.cjs
node --check static/cbs-capture.user.js
```

The Node.js tests cover card parsing, duplicate imports, rejected pages, timeouts, and scheduled or requested refreshes.

## Docker smoke checks

The [Tests workflow](https://github.com/willtheorangeguy/cbs-donor-dashboard/blob/HEAD/.github/workflows/tests.yml) uses disposable stacks. Its PostgreSQL job starts repository Compose with `APP_ORIGIN=http://web:8000`, installs the test dependencies in the worker, and runs the Django tests and Chromium smoke test. Run the Chromium check from that disposable stack only.

```sh
docker compose exec -T -e DONOR_SMOKE_TEST=1 worker python -m scripts.browser_smoke
```

The standalone job loads a synthetic MyAccount page in Firefox using a userscript-manager adapter. It checks the paired user's database for the expected readings and eligibility date. The automated suite uses synthetic data and needs no CBS credentials.

## Live portal check

For changes affecting real CBS sign-in, follow [Getting started](./getting-started.md) in a test deployment. Verify that Tampermonkey installs in the viewer, complete CBS verification if prompted, and check for **Latest CBS summary import** afterward. Use the [disposable viewer](./troubleshooting.md#check-live-sign-in-from-a-headless-debian-host) when you only need to check whether interactive sign-in succeeds from a host.
