# Usage

Sign in to your local Donor Dashboard account to import Canadian Blood Services (CBS) summaries, enter dated donations, and view trends.

## Choose an import method

| Method | What it imports | How it runs |
| --- | --- | --- |
| Paired container Firefox | Summary measurements and eligibility dates | One persistent Firefox profile per installation. Leave the English MyAccount dashboard tab open. |
| Personal Firefox userscript | The same summary fields | Runs in your own local browser while the CBS dashboard tab is open. Each donor uses a separate profile and token. |
| Chromium worker | Summary cards, dated history, and appointments when the pages are recognized | Runs when the browser bridge is configured and Firefox pairing is disabled for the web service. |
| Paste card text | Missing summary measurements and eligibility dates as manual values | Use **Import dashboard text** on the overview. The app discards the input text after processing. |

## Paired container Firefox

Follow the [first-run walkthrough](./getting-started.md#first-run). The app shows **Latest CBS summary import** when it has a captured reading or date. Select **Refresh Firefox** to request a page reload between scheduled checks. If CBS expires the session, reopen the viewer, sign in again, and return to the English dashboard.

## Personal Firefox

Use a personal Firefox profile on the same machine as the default loopback dashboard and install Tampermonkey. Open the [dashboard userscript](http://localhost:8080/static/cbs-capture.user.js) and install it.

1. In Donor Dashboard, open **API** and create a token with **Import CBS dashboard cards** as its only scope.
2. Sign in to CBS in that Firefox profile and open the English MyAccount dashboard.
3. In Tampermonkey, select **Connect this donor profile** and enter the token.
4. Reload the local overview to check the import. Refresh the CBS tab for new readings, or use **Toggle daily CBS page refresh** to enable its 24-hour timer after a successful import.

The script submits to `http://localhost:8080/cbs/capture/`. Revoke its token under **API** to stop accepting captures from that profile. Closing Firefox stops capture.

## Chromium worker

Use **Connect CBS** when your [deployment enables it](./deployment.md#enable-the-chromium-connect-controls). Complete sign-in inside the private browser and wait for the overview to report the import status. The worker saves encrypted browser state for scheduled imports. **Sync now** queues a refresh, **Reconnect CBS** starts a new sign-in when the session expires, and **Disconnect** clears the saved session and cancels active jobs. Imported records remain available.

## Enter and review records

- Select **Add donation** to record a dated donation. Enter the date and donation type, then fill in the readings you have. For example, enter a bleed time of `8:15` for eight minutes and fifteen seconds.
- Select the pencil beside a measurement or eligibility date to add or edit a manual value. Clear the manual field and save to return to the CBS value if one exists.
- Use **Import dashboard text** to fill missing values from visible CBS card labels and values. For example, include `My hemoglobin level` and the value on the card. Use **Add donation** if you know its date and want it in history.
- Use the donation type filter and **All time**, **Last 90 days**, or **Last 365 days** to narrow the chart and donation history. The summary cards still show the latest effective value across all records.
- Set **Preferences** to your time zone to align the date range and days remaining with your local day. CBS determines final eligibility.

## Invite another donor

Sign in as an administrator and open **Access** to issue a single-use donor invitation. It expires after three days. Each donor signs in to a separate local account and owns their records and tokens. Deactivating an account cancels its Chromium jobs, clears its session, and revokes its tokens.
