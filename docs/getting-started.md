# Getting started

Use the release bundle to start a two-container installation and import your first Canadian Blood Services (CBS) dashboard summary.

## Prerequisites

Use a Linux AMD64 Docker host or a desktop Docker installation running Linux AMD64 containers. Use Docker Compose v2.17 or newer and allow the host to reach GitHub Container Registry and CBS MyAccount.

```sh
docker version
docker compose version
```

Check that Docker reports a running server and that Compose reports a v2 version. The examples use host ports `8080` and `6081`. Use the [SSH tunnel](./deployment.md#remote-access-over-ssh) if Docker runs on another machine.

## Install

Download `donor-dashboard-compose.zip` from the [latest release](https://github.com/willtheorangeguy/cbs-donor-dashboard/releases/latest). Extract it and open a shell in the directory containing both `docker-compose.yml` and `.env`.

```sh
docker compose up -d --wait
```

Compose pulls the two tagged images. The `web` service becomes healthy after applying migrations. See [Installation](./installation.md) for source builds and PostgreSQL.

## First run

1. Generate your first administrator invitation. The command prints a code that expires in 24 hours. Open the [registration page](http://localhost:8080/register/), enter the code, and choose a username and password.

    ```sh
    docker compose exec web python manage.py bootstrap_invite
    ```

2. On the overview, select **Pair Firefox with my account**. The page confirms the pairing and displays **Refresh Firefox**. Retrieve the current viewer password.

    ```sh
    docker compose exec firefox cat /tmp/viewer-password
    ```

3. Open the [Firefox viewer](http://localhost:6081/vnc.html), select **Connect**, and enter the password. Inside remote Firefox, open the [Firefox setup page](http://127.0.0.1:8090/), install Tampermonkey, and open the paired userscript link. Confirm the userscript installation.

4. Sign in to CBS inside the viewer and complete any verification CBS requests. Keep the English MyAccount dashboard tab open. Select **Refresh Firefox** on the local overview if you need to request a refresh, then reload the overview after about 30 seconds. A successful import shows **Latest CBS summary import** and the values CBS supplied.

## What happened

The userscript sends recognized summary cards to the app under the paired donor account. Donor Dashboard stores summary readings as snapshots and eligibility dates by donation type. The Firefox profile persists in Docker and continues checking after you close the viewer.

## Next steps

- [Add dated history and adjust readings](./usage.md).
- [Change ports or refresh frequency](./configuration.md).
- [Back up the database, Firefox profile, and pairing](./recovery.md).
