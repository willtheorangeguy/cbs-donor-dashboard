# Installation

<!-- markdownlint-disable MD046 -->

Choose the tagged release for a prebuilt homelab install, the portable file for a local image build, or the repository stack for PostgreSQL.

## Requirements

| Method | Requirements | Storage |
| --- | --- | --- |
| Tagged release | Docker Engine with Linux AMD64 containers and Docker Compose v2.17 or newer | SQLite and two Firefox-related volumes |
| Portable file | Docker Compose v2.17 or newer, BuildKit, and internet access for the first image build | Same volumes as the tagged release |
| Repository stack | Git, Python 3, Docker with Compose and BuildKit, and host support for the Chromium sandbox | PostgreSQL 17 and two Firefox-related volumes |
| Local development | Python 3.13 or 3.14 as tested in continuous integration, plus Node.js for the userscript tests | SQLite by default |

## Install

=== "Tagged release"

    Extract `donor-dashboard-compose.zip` from the [latest release](https://github.com/willtheorangeguy/cbs-donor-dashboard/releases/latest). The ZIP includes an image-only Compose file and a defaults-only `.env`. Run this command from the extracted directory.

    ```sh
    docker compose up -d --wait
    ```

    If the registry requires authentication, use `docker login ghcr.io` with credentials that have read access to the images.

=== "Portable file"

    Save the [portable Compose file](https://github.com/willtheorangeguy/cbs-donor-dashboard/blob/HEAD/deploy/docker-compose.yml) as `docker-compose.yml` in a dedicated directory. Use **Raw** on GitHub when saving it. The file contains the application source and both build recipes.

    ```sh
    docker compose up -d --build --wait
    ```

=== "Repository stack"

    Clone the repository. The setup script creates `.env` with generated deployment secrets and keeps any existing file.

    ```sh
    git clone https://github.com/willtheorangeguy/cbs-donor-dashboard.git
    cd cbs-donor-dashboard
    python scripts/setup.py
    docker compose up -d --build
    ```

    The migration service exits after applying migrations. The other services continue running. In the repository stack, the integrated Firefox service is named `donor-firefox`.

## Verify the installation

Check the Compose service list and the web health response.

```sh
docker compose ps -a
curl --fail http://localhost:8080/health/
```

```json
{"status": "ok"}
```

Use [Getting started](./getting-started.md#first-run) to create the administrator and pair Firefox. For the repository stack, replace `firefox` with `donor-firefox` when retrieving the viewer password.

## Upgrading

Back up the deployment first. Keep the project directory, Compose project name, and local `.env` so the new containers use the existing volumes and settings. Follow the [commands for your deployment](./deployment.md#upgrade).

## Uninstalling

Run `docker compose down` from the deployment directory to remove its containers and networks. The named volumes remain. To remove stored data, first confirm you have a usable [backup](./recovery.md) and identify the volumes for that Compose project.

!!! danger
    `docker compose down --volumes` deletes the project's database, browser profile, and pairing volumes.
