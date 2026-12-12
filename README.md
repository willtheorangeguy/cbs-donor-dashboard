<h1 align="center">Donor Dashboard</h1>

<h4 align="center">A private, self-hosted dashboard for Canadian Blood Services donors.</h4>

<p align="center">
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/issues"><img alt="Issues" src="https://img.shields.io/github/issues/willtheorangeguy/cbs-donor-dashboard"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/pulls"><img alt="Pull requests" src="https://img.shields.io/github/issues-pr/willtheorangeguy/cbs-donor-dashboard"></a>
  <a href="LICENSE.md"><img alt="MIT license" src="https://img.shields.io/github/license/willtheorangeguy/cbs-donor-dashboard"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/willtheorangeguy/cbs-donor-dashboard"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/tests.yml/badge.svg"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/release.yml"><img alt="Publish release" src="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/release.yml/badge.svg"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/docs.yml"><img alt="Docs build" src="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/docs.yml/badge.svg"></a>
  <a href="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/docs-lint.yml"><img alt="Docs lint" src="https://github.com/willtheorangeguy/cbs-donor-dashboard/actions/workflows/docs-lint.yml/badge.svg"></a>
</p>

<p align="center">
  <a href="#key-features">Key Features</a> •
  <a href="#installation">Installation</a> •
  <a href="#usage">Usage</a> •
  <a href="#documentation">Documentation</a> •
  <a href="#support">Support</a> •
  <a href="#contributing">Contributing</a> •
  <a href="#license">License</a>
</p>

The project is independent of Canadian Blood Services (CBS). Each donor signs in to their own app account.

## Key Features

- Track hemoglobin, bleed time, collection volume, and next-donation dates.
- Chart dated readings by donation type and time range.
- Import CBS summary cards through a paired Firefox profile.
- Add dated donations and override readings or dates with manual entries.
- Keep accounts separate through single-use invitations.
- Read local records and appointments through scoped application programming interface (API) tokens.

## Installation

Download `donor-dashboard-compose.zip` from the [latest release](https://github.com/willtheorangeguy/cbs-donor-dashboard/releases/latest) on a Linux AMD64 Docker host. Extract `docker-compose.yml` and `.env` together, then run this command in that directory.

```sh
docker compose up -d --wait
```

See [Installation](docs/installation.md) for the source-built single-file option and the PostgreSQL stack.

## Usage

```sh
docker compose exec web python manage.py bootstrap_invite
```

Use the code on the [registration page](http://localhost:8080/register/) to create your administrator account. Select **Pair Firefox with my account**, then follow the [first-import walkthrough](docs/getting-started.md).

## Documentation

Read the [documentation site](https://williamvdg.me/cbs-donor-dashboard/) or the [source pages](docs/index.md).

[Getting started](docs/getting-started.md) · [Installation](docs/installation.md) · [Usage](docs/usage.md) · [Configuration](docs/configuration.md) · [Troubleshooting](docs/troubleshooting.md)

## Support

File an [issue](https://github.com/willtheorangeguy/cbs-donor-dashboard/issues/new/choose). Share your deployment type, release tag, and redacted error output.

## Contributing

Contributions welcome. See the org-wide [Contributing Guide](https://github.com/willtheorangeguy/.github/blob/main/CONTRIBUTING.md) and [Code of Conduct](https://github.com/willtheorangeguy/.github/blob/main/CODE_OF_CONDUCT.md).

## License

MIT — see [`LICENSE.md`](LICENSE.md).

## Credits

The Chromium seccomp profile comes from [Playwright](https://github.com/microsoft/playwright/blob/v1.64.1/utils/docker/seccomp_profile.json). See its [license](docker/Playwright-LICENSE.txt) and [notice](docker/Playwright-NOTICE.txt).
