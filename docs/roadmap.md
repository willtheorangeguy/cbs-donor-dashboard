# Roadmap

## Portal coverage

Summary capture covers the English Canadian Blood Services (CBS) MyAccount dashboard. Broader language or layout support depends on recognizable labels and tables. Chromium can read more detail when CBS serves those pages in a recognized format. A partial import preserves records from earlier runs.

## Appointment identity

Where CBS supplies an identifier, the importer can reconcile changes to the same appointment. Where CBS supplies only a slot, the local match depends on time, type, and location. Rescheduling can create a second record until CBS explicitly confirms a cancellation or no upcoming appointments.

## Automated test coverage

The browser smoke tests exercise a synthetic MyAccount page and a userscript-manager adapter. Live sign-in, verification prompts, and installation in a real Tampermonkey profile remain [manual checks](./testing.md#live-portal-check).
