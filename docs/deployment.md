# Deployment

<!-- markdownlint-disable MD046 -->

## Service layout

| Deployment | Services that stay up | Persistent volumes |
| --- | --- | --- |
| Release or portable file | `web`, `firefox` | `dashboard`, `firefox_profile`, `pairing` |
| Repository stack | `db`, `web`, `worker`, `donor-firefox` | `postgres_data`, `firefox_profile`, `firefox_pairing` |

The repository's `migrate` service is a one-shot prerequisite for the web and worker containers. The PostgreSQL server and Chromium bridge have no published host ports. The web app defaults to `127.0.0.1:8080` and the Firefox viewer to `127.0.0.1:6081`.

## Remote access over SSH

Keep the default loopback bindings. Open a tunnel from your workstation using your actual remote login and host in place of `donor@donor-host.example.net`.

```sh
ssh -N -L 8080:127.0.0.1:8080 -L 6081:127.0.0.1:6081 donor@donor-host.example.net
```

While the tunnel runs, open the [dashboard](http://localhost:8080/) and [Firefox viewer](http://localhost:6081/vnc.html) from your workstation.

## HTTPS reverse proxy

Set `APP_ORIGIN=https://donors.example.net` with your own host. Preserve the public Host header and forward WebSocket upgrades for `/ws/cbs/` when using the Chromium browser bridge.

A host-based Caddy proxy can use the existing loopback listener.

```caddyfile title="Caddyfile"
donors.example.net {
    reverse_proxy 127.0.0.1:8080
}
```

A containerized proxy on the same host can join the Compose frontend network and forward to `web:8000`. A proxy on another host needs a private listener and network access restricted to that proxy. Keep the viewer on the SSH tunnel. See [Configuration](./configuration.md) for forwarded client addressing.

## Enable the Chromium connect controls

The repository stack starts both browser services, and its default web configuration selects the paired Firefox interface. To use the per-account Chromium connection on the overview, set the web service's `FIREFOX_PAIRING_DIR` to an empty string and keep its existing bridge URL and key. The standalone deployment has no Chromium worker.

Create this override beside the repository's `compose.yaml`.

```yaml title="compose.override.yaml"
services:
  web:
    environment:
      FIREFOX_PAIRING_DIR: ""
```

```sh
docker compose config --quiet
docker compose up -d --build
```

The overview shows **Connect CBS**, and the paired Firefox controls become unavailable in that web service. The change only controls the web interface. Stop `donor-firefox` with `docker compose stop donor-firefox` if you want to pause the paired capture service.

## Inspect services

```sh
docker compose ps -a
docker compose logs --tail 100 web
```

For repository Compose, use `docker compose logs --tail 100 migrate worker donor-firefox` to inspect migrations and browser processes. A healthy web response verifies the application is serving requests. Check the dashboard's import status separately.

## Upgrade

Back up the deployment before upgrading. Keep the existing `.env` and project name.

=== "Tagged release"

    Replace the Compose file with the version from the new release ZIP. Keep your local settings, then pull and recreate the containers.

    ```sh
    docker compose pull
    docker compose up -d --wait
    ```

=== "Portable file"

    Replace `docker-compose.yml` with the updated portable file.

    ```sh
    docker compose up -d --build --wait
    ```

=== "Repository stack"

    Update your checked-out repository to the revision you plan to run. Rebuild the images and apply migrations through Compose.

    ```sh
    docker compose up -d --build
    ```

Verify the [health response](./installation.md#verify-the-installation) and confirm that your existing donor account and records still load. Check Firefox sign-in if capture has stopped.
