# Architecture

## Overview

Donor Dashboard is a Django web application and local data store. Browser processes read Canadian Blood Services (CBS) pages under each donor's own sign-in. The two deployment layouts share Django models, parsing code, and the read-only application programming interface (API).

```mermaid
flowchart LR
    Donor[Donor or integration] -->|opens dashboard or calls API| Web[Django web service]
    Donor -->|signs in through viewer| Firefox[Paired Firefox]
    Donor -->|uses authenticated WebSocket viewer| Web
    Firefox -->|reads visible summary cards| CBS[CBS MyAccount]
    Firefox -->|posts parsed card text| Web
    Web -->|reads and writes owner-scoped records| DB[(SQLite or PostgreSQL)]
    Web -->|proxies interactive browser frames| Worker[Chromium worker]
    Worker -->|reads MyAccount pages| CBS
    Worker -->|claims jobs and persists imports| DB
```

## Components

### Web service

`dashboard/` loads settings, routes requests, and validates WebSocket origins. Django serves the overview, account and invitation flows, manual forms, scoped API, and the Firefox capture endpoints. The interactive Chromium viewer also checks that the job belongs to the signed-in account and its current browser session.

### Firefox capture

The container uses a persistent Firefox profile and a local receiver. A userscript on the English MyAccount dashboard reads visible summary cards and hands them to the receiver. The receiver uses a scoped token from the shared pairing volume to post to Django. The personal userscript sends to the localhost app directly.

### Chromium worker

The repository's worker polls Django's job table, claims eligible jobs, and runs Playwright Chromium. Interactive sign-in uses a private display through the authenticated viewer. Later runs use encrypted browser state to collect the recognized summary cards, donation details, and appointments.

### Parser and importer

`donors/portal.py` translates known card labels, dates, and table rows into structured data. `donors/importer.py` applies the recognized records in a transaction. Missing sections leave earlier records in place. Manual values stay in separate fields and take precedence in the effective readings.

## Data flow

1. A donor signs in locally and selects a CBS import method.
2. Firefox posts summary card text, or a Chromium job collects the summary and recognized detail pages.
3. The importer stores owner-scoped records. Upstream identifiers support matching across imports. Donated date and type serve as a fallback where possible.
4. The dashboard and API derive effective readings from imported values and manual overrides. Only dated donation records contribute to trends.

For example, a summary card reporting hemoglobin of `146` with no donation date is stored as a snapshot. A dated donation with hemoglobin of `138` appears as a separate history entry.

## Data model

| Model | Purpose |
| --- | --- |
| `DonorSettings` | One preference record per donor, including time zone |
| `Invite` | Digested, expiring one-use registration code with an optional administrator grant |
| `Donation` | Dated donation with a local UUID, optional source key, and per-metric manual values |
| `MetricSnapshot` | One undated current reading per owner and metric, plus its retrieval timestamp and manual value |
| `Eligibility` | One row per owner and donation type, with imported and manual dates |
| `Appointment` | Local UUID, owner-scoped source key, start time, time zone, location, status, and update time |
| `ApiToken` | Owner, name, token digest, and selected scopes |
| `CbsConnection` | Connection status, timestamps, and encrypted Chromium state per owner |
| `SyncJob` | Queued connection or refresh work, with at most one active job for an owner |

## Directory layout

```text
dashboard/            Django settings, URLs, middleware, and ASGI routing
donors/               Accounts, models, forms, imports, API, and worker
templates/            Sign-in, overview, access, token, and viewer pages
static/               Styles, chart code, viewer code, and personal userscript
docker/firefox-check/ Container viewer, receiver, and paired userscript
deploy/               Standalone Compose generator and release bundle
scripts/              Secret initialization and browser smoke tests
tests/                Django, OpenAPI, and JavaScript tests
openapi.yaml           Machine-readable contract for the read API
```
