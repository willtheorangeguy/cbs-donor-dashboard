# Donor Dashboard — Known issues

Concrete defects found while writing the documentation. See [Roadmap](../roadmap.md) for portal coverage and other limits.

**Open issues** 2 medium, 1 low.

## Revoked Firefox pairing blocks re-pairing

**Severity** Medium

**Where** `donors/views.py:77–87,331–334` and `donors/management/commands/pair_firefox.py:33–41`

**What** Revoking the Homelab Firefox token deletes its database row. The pairing file remains, so the overview hides its pairing action and the command refuses to pair the existing profile again.

**Why it matters** A revoked capture token cannot be replaced through the normal pairing flow. Recovery needs a fresh Firefox profile and pairing volume.

**Suggested fix** Provide a supported unpair or reset operation that clears the pairing file, invalidates the matching API token, and requires a fresh CBS login before the next donor pairs.

## Sync-status returns the oldest job

**Severity** Medium

**Where** `donors/data.py:109–122`; `donors/models.py:111–126`

**What** The sync-status endpoint uses `owner.syncjob_set.first()` under ascending creation-time ordering. After multiple syncs, the job field describes the first job.

**Why it matters** An integration can read a completed job while a newer job is still queued or running.

**Suggested fix** Define whether callers need the active or most recent job, order the query explicitly, and test multiple jobs per owner.

## Repository Compose hides the Chromium connect controls

**Severity** Low

**Where** `compose.yaml:43–47`; `donors/views.py:148–158`

**What** The web service sets `FIREFOX_PAIRING_DIR` and the view requires it to be empty before showing **Connect CBS**. Compose starts the Chromium worker and configures its bridge anyway.

**Why it matters** The default overview gives no path to the running Chromium worker or its history and appointment import flow.

**Suggested fix** Expose an explicit deployment option for choosing or showing the import interfaces. Verify the default and alternate layouts in the Compose browser smoke tests.
