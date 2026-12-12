# Troubleshooting

## The dashboard does not open

Run these checks from the deployment directory.

```sh
docker compose ps -a
docker compose logs --tail 100 web
curl --fail http://localhost:8080/health/
```

For the repository stack, check `docker compose logs --tail 100 db migrate`. A missing secret error points to a missing or incomplete `.env`. Run `python scripts/setup.py` on a fresh deployment. If a PostgreSQL volume already exists, recover the original deployment secrets.

If the shell reports a host port conflict, set a free `APP_PORT` and update `APP_ORIGIN` for direct browser access. See [Configuration](./configuration.md).

## The invitation is invalid, expired, or already used

The bootstrap invitation expires after 24 hours and can be used once. If the first administrator has yet to register, run `docker compose exec web python manage.py bootstrap_invite` again to replace the old invitation.

If the command says `An administrator already exists.`, use that account to open **Access** and issue a regular invitation. Invitations from **Access** expire after three days.

## Latest CBS summary import is missing

Check that the overview shows **Refresh Firefox**, then verify both the current viewer password and the Tampermonkey installation inside the container browser. Retrieve the password with `docker compose exec firefox cat /tmp/viewer-password` or use `donor-firefox` in the repository stack. The password changes when the container starts.

Keep the English MyAccount dashboard tab open and signed in. Select **Refresh Firefox** and reload the overview after about 30 seconds. If the viewer shows a request rejection, keep the displayed support ID for CBS support. Use [manual card import](./usage.md#enter-and-review-records) to fill missing values from a working browser.

## Firefox was paired before and cannot pair again

The `pair_firefox` command can report that the profile already has a pairing after the **Homelab Firefox** token has been revoked. The pairing file still exists in the volume. To change donors or recover a revoked pairing, back up the deployment and provision a fresh Firefox profile and pairing volume while retaining the database volume. Sign in to the intended CBS account in the fresh profile.

## Connect CBS is missing

Standalone Compose provides paired Firefox. The default repository stack also selects the Firefox interface. To expose the interactive Chromium controls in the repository stack, apply the [Compose override](./deployment.md#enable-the-chromium-connect-controls).

## The Chromium viewer works locally but breaks through a proxy

Check that the scheme, host, and port in `APP_ORIGIN` match the browser's address. Forward WebSocket upgrades for `/ws/cbs/` and preserve the public Host header. The application also verifies that the current dashboard session owns the interactive browser job.

If Chromium itself fails to start, inspect `docker compose logs --tail 100 worker`. Verify host user namespace support and that the bundled Chromium seccomp profile is applied. The worker launches Chromium with its sandbox enabled.

## The portal shows cards but the app has no dated history

Paired Firefox and personal Firefox import summary measurements and dates. Use **Add donation** to enter dated history, or use the Chromium worker for detail pages it recognizes. If a detail layout causes **Partial import**, provide a redacted sample of the visible labels and rows in an issue.

## Check live sign-in from a headless Debian host

Use the optional diagnostic viewer to test interactive CBS login from a Debian host. It starts a disposable private Firefox window and prints a temporary viewer password.

```sh
docker build -t donor-firefox-check ./docker/firefox-check
docker run --rm --init --name donor-firefox-check --shm-size=512m -p 127.0.0.1:6080:6080 donor-firefox-check
```

From your workstation, create a tunnel to the host. Replace the example login with your own.

```sh
ssh -N -L 16080:127.0.0.1:6080 donor@debian-lxc.example.net
```

Open the [diagnostic viewer](http://127.0.0.1:16080/vnc.html), connect with the temporary password, and sign in. Reaching MyAccount confirms that interactive login works from that host. Stop the diagnostic container when you finish.
