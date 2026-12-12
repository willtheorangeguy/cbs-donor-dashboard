# API

<!-- markdownlint-disable MD046 -->

The Donor Dashboard application programming interface (API) reads the signed-in donor's stored records using a scoped bearer token. See the [OpenAPI contract](https://github.com/willtheorangeguy/cbs-donor-dashboard/blob/HEAD/openapi.yaml) for the full machine-readable schema. A running instance also serves it at `/api/v1/openapi.yaml` without a token.

## Authenticate

Open **API** in Donor Dashboard and create a token with the scope the integration needs. Copy the `cbs_` token when it appears and store it as the integration's `DONOR_API_TOKEN` secret. The application stores its digest and lets you revoke it from the same page. A dashboard session cookie does not authenticate these routes.

The following examples use each endpoint's corresponding scope and a local instance at port `8080`. The readings and appointment examples use synthetic test data.

## Filters and pagination

Metric history and donations accept these query parameters. Appointments accept `limit`, `offset`, and the appointment-specific filter below.

| Parameter | Values | Example |
| --- | --- | --- |
| `type` | `blood`, `plasma`, or `platelets` | `type=blood` |
| `from` | Inclusive donation date in `YYYY-MM-DD` | `from=2024-01-01` |
| `to` | Inclusive donation date in `YYYY-MM-DD` | `to=2024-12-31` |
| `limit` | Integer 1–200, default 50 | `limit=10` |
| `offset` | Integer 0–2,147,483,647, default 0 | `offset=10` |

If the response exposes `next_offset`, use it in the next request with the same filters. A `null` value marks the last page.

## Metrics

Each metric route returns `latest` and paginated `history`. Filters apply to history. The latest value can be an undated summary snapshot with `observed_on` and `donation_id` set to `null`. A dated value includes both fields. A missing latest value is `null`.

| Method and path | Scope | Unit |
| --- | --- | --- |
| `GET /api/v1/hemoglobin` | `hemoglobin` | `g/L` |
| `GET /api/v1/bleed-time` | `bleed-time` | `seconds` |
| `GET /api/v1/collection-volume` | `collection-volume` | `mL` |

=== "Hemoglobin"

    ```bash
    curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/hemoglobin?type=blood&limit=1'
    ```

    ```json
    {
      "latest": {"value": 138, "unit": "g/L", "source": "cbs", "observed_on": "2024-01-01", "observed_at": null, "donation_id": "de305d54-75b4-431b-adb2-eb6b9e546014"},
      "history": {
        "results": [{"value": 138, "unit": "g/L", "source": "cbs", "observed_on": "2024-01-01", "observed_at": null, "donation_id": "de305d54-75b4-431b-adb2-eb6b9e546014"}],
        "next_offset": null
      }
    }
    ```

=== "Bleed time"

    ```bash
    curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/bleed-time?from=2030-01-01'
    ```

    ```json
    {
      "latest": {"value": 571, "unit": "seconds", "source": "cbs", "observed_on": "2024-01-01", "observed_at": null, "donation_id": "de305d54-75b4-431b-adb2-eb6b9e546014"},
      "history": {"results": [], "next_offset": null}
    }
    ```

=== "Collection volume"

    ```bash
    curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/collection-volume?type=plasma'
    ```

    ```json
    {
      "latest": {"value": 488, "unit": "mL", "source": "cbs", "observed_on": "2024-01-01", "observed_at": null, "donation_id": "de305d54-75b4-431b-adb2-eb6b9e546014"},
      "history": {"results": [], "next_offset": null}
    }
    ```

## Donations

`GET /api/v1/donations` requires `donations`. It returns paginated dated records, newest donation date first, with up to three readings per record. A missing reading or unknown donation type appears as `null`.

```bash
curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/donations?limit=1'
```

```json
{
  "results": [
    {
      "id": "de305d54-75b4-431b-adb2-eb6b9e546014",
      "donated_on": "2024-02-03",
      "type": null,
      "hemoglobin": null,
      "bleed_time": null,
      "collection_volume": null
    }
  ],
  "next_offset": null
}
```

## Eligibility

`GET /api/v1/eligibility` requires `eligibility`. The result includes blood, plasma, and platelets, even for an empty account. Days remaining use the donor's local calendar date and have a minimum of zero. Absent dates and their sources appear as `null`.

```bash
curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/eligibility'
```

```json
{
  "results": [
    {"type": "blood", "label": "Whole blood", "next_date": null, "days_remaining": null, "source": null, "observed_at": null},
    {"type": "plasma", "label": "Plasma", "next_date": null, "days_remaining": null, "source": null, "observed_at": null},
    {"type": "platelets", "label": "Platelets", "next_date": null, "days_remaining": null, "source": null, "observed_at": null}
  ]
}
```

## Appointments

`GET /api/v1/appointments` requires `appointments`. By default, it orders results by start time, then local identifier. With `changed_since`, it returns rows updated strictly after the supplied timestamp, ordered by `updated_at` then `id`. Use an International Organization for Standardization (ISO) 8601 timestamp that includes a UTC offset or `Z`. Status values include `scheduled`, `cancelled`, and `removed`.

```bash
curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/appointments?changed_since=2024-06-02T11:59:00Z&limit=10'
```

```json
{
  "results": [
    {
      "id": "de305d54-75b4-431b-adb2-eb6b9e546014",
      "type": "blood",
      "type_label": "Whole blood",
      "starts_at": "2024-06-02T12:00:00+00:00",
      "local_start": "2024-06-02T07:00:00-05:00",
      "timezone": "America/Winnipeg",
      "location": null,
      "status": "removed",
      "updated_at": "2024-06-02T12:00:00Z",
      "source": "cbs"
    }
  ],
  "next_offset": null
}
```

Use the local `id` as your integration key and process all pages before persisting the poll's checkpoint. Upsert returned rows by `id`, including cancelled and removed rows. Plan for retries and overlapping polls because offset pagination is evaluated against live data.

## Sync status

`GET /api/v1/sync-status` requires `sync-status`. It returns the Chromium connection state and timestamps along with a recorded job status. For Firefox capture, use **Latest CBS summary import** in the overview.

```bash
curl --fail -H "Authorization: Bearer $DONOR_API_TOKEN" 'http://localhost:8080/api/v1/sync-status'
```

```json
{
  "status": "disconnected",
  "label": "Disconnected",
  "last_attempt_at": null,
  "last_success_at": null,
  "detail": "",
  "job": null
}
```

`status` can be `disconnected`, `connected`, `needs_sign_in`, `portal_rejected`, `partial`, or `error`. Job states include `queued`, `running`, `done`, `failed`, and `cancelled`. With multiple jobs, the current implementation reports the earliest created job in this field.

## Browser capture endpoints

These app routes use the separate `capture` scope and support the bundled scripts. Use a token created with **Import CBS dashboard cards** as `DONOR_CAPTURE_TOKEN`.

`POST /cbs/capture/` accepts up to 4,096 bytes of UTF-8 `text/plain` with recognized summary card labels and values. This sample writes a summary to the token owner's account. Use it on a local test instance.

```bash
printf 'My hemoglobin level\n146 g/L\n' | curl --fail \
  -H "Authorization: Bearer $DONOR_CAPTURE_TOKEN" \
  -H 'Content-Type: text/plain' --data-binary @- http://localhost:8080/cbs/capture/
```

```json
{"imported": 1}
```

`POST /cbs/firefox-status/` accepts a raw state of `rejected`, `sign_in`, `missing_tab`, `empty`, `ready`, or `error`. It updates the Firefox status message for 90 seconds.

```bash
curl --fail -H "Authorization: Bearer $DONOR_CAPTURE_TOKEN" --data-binary ready http://localhost:8080/cbs/firefox-status/
```

```json
{"ok": true}
```

## Status codes

| Status | Routes | Meaning |
| --- | --- | --- |
| `200` | All routes above | Successful request. The read routes also accept `HEAD`. |
| `400` | Metrics, donations, appointments, and capture routes | Invalid filter, date range, pagination, capture body, or Firefox state. |
| `401` | Token-authenticated routes | Missing or invalid token, including a token for an inactive donor. Includes `WWW-Authenticate: Bearer`. |
| `403` | Token-authenticated routes | The valid token lacks the required scope. |
| `405` | Token-authenticated routes | Method rejected. Read routes accept `GET` and `HEAD`, and capture routes accept `POST`. |
| `422` | `/cbs/capture/` | Well-formed request with no readable summary cards. |

For example, a request without a bearer token returns `401`.

```bash
curl -i http://localhost:8080/api/v1/donations
```

```json
{"error": "A valid bearer token is required."}
```
