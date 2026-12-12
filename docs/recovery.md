# Backup and restore

Back up the data store and the credentials needed to read it. Back up the Firefox profile and pairing volume together when you use paired capture.

## Standalone SQLite

Stop the stack before copying its three volumes so the database, profile, and pairing agree. These commands use the default Compose project name `donor-homelab`. If you used another project name, replace that prefix after checking the volume names.

```sh
docker compose stop
docker volume ls --filter label=com.docker.compose.project=donor-homelab
docker run --rm -v donor-homelab_dashboard:/data:ro alpine tar -C /data -czf - . > dashboard.tar.gz
docker run --rm -v donor-homelab_firefox_profile:/data:ro alpine tar -C /data -czf - . > firefox-profile.tar.gz
docker run --rm -v donor-homelab_pairing:/data:ro alpine tar -C /data -czf - . > pairing.tar.gz
docker compose up -d --wait
```

Run the archive commands in a POSIX shell, or in PowerShell 7.4 or newer with native byte-preserving redirection. Copy the matching Compose file and `.env` separately to a private backup location.

### Restore into a fresh standalone project

With the matching Compose file and settings in place, create the containers and volumes with `docker compose create`. Check the names, then extract into the empty volumes before starting the stack. Run these commands from the backup directory.

```sh
docker run --rm -i -v donor-homelab_dashboard:/data alpine tar -C /data -xzf - < dashboard.tar.gz
docker run --rm -i -v donor-homelab_firefox_profile:/data alpine tar -C /data -xzf - < firefox-profile.tar.gz
docker run --rm -i -v donor-homelab_pairing:/data alpine tar -C /data -xzf - < pairing.tar.gz
docker compose up -d --wait
```

## Repository PostgreSQL

Save the original `.env` in a protected location. Its `CBS_SESSION_KEY` is needed to reuse restored Chromium sessions. Use `pg_dump` inside the database container and copy the binary output out through Compose. This works on Linux and Windows PowerShell.

```sh
docker compose exec -T db pg_dump -Fc -U dashboard -f /tmp/donor-dashboard.dump donor_dashboard
docker compose cp db:/tmp/donor-dashboard.dump ./donor-dashboard.dump
docker compose exec -T db rm /tmp/donor-dashboard.dump
```

If you use paired Firefox, pause imports and archive `firefox_profile` and `firefox_pairing` with the same volume-copy method as standalone. Use the repository stack's actual project-scoped volume names. For a coordinated backup, stop `web`, `worker`, and `donor-firefox` while you copy the profile and pairing volumes and dump the database.

### Restore into a fresh PostgreSQL deployment

Restore the original `.env` and use a fresh project with an empty database. Start only `db` and wait for its health check before restoring. Restore any Firefox volumes before starting the web and browser services.

```sh
docker compose up -d --wait db
docker compose cp ./donor-dashboard.dump db:/tmp/donor-dashboard.dump
docker compose exec -T db pg_restore --exit-on-error -U dashboard -d donor_dashboard /tmp/donor-dashboard.dump
docker compose exec -T db rm /tmp/donor-dashboard.dump
docker compose up -d --build
```

## Verify recovery

Sign in with an existing account and check a dated donation, the latest reading, and any expected appointments. Confirm the paired browser can submit a new summary or the restored Chromium session can sync. A session may still require a new CBS sign-in if it expired upstream.
