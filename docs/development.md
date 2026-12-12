# Development setup

<!-- markdownlint-disable MD046 -->

Use Python 3.13 or 3.14, which the test workflow covers. Use Node.js for the userscript tests. The development server uses SQLite unless you set `POSTGRES_HOST`.

## Run the app locally

=== "Windows PowerShell"

    ```powershell
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
    $env:DJANGO_SECRET_KEY = 'dev-only-django-secret'
    $env:DJANGO_DEBUG = '1'
    $env:APP_ORIGIN = 'http://localhost:8000'
    .\.venv\Scripts\python.exe manage.py migrate
    .\.venv\Scripts\python.exe manage.py bootstrap_invite
    .\.venv\Scripts\python.exe manage.py runserver
    ```

=== "Linux and macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements-test.txt
    export DJANGO_SECRET_KEY=dev-only-django-secret
    export DJANGO_DEBUG=1
    export APP_ORIGIN=http://localhost:8000
    python manage.py migrate
    python manage.py bootstrap_invite
    python manage.py runserver
    ```

Use the printed code on the [local registration page](http://localhost:8000/register/). Add a synthetic donation to see the overview with populated history. Use Docker Compose for the browser services.

## Check and regenerate the portable bundle

When you change application or Firefox code embedded in the standalone distribution, regenerate its Compose file and verify it matches the source. Commit the generated change with the source.

```sh
python deploy/generate.py
python deploy/generate.py --check
```

## Preview the documentation

From the Donor Dashboard repository root, use the scripts in the [shared MkDocs repository](https://github.com/willtheorangeguy/mkdocs). They stage the theme and install the shared dependencies if MkDocs is unavailable.

=== "Windows PowerShell"

    ```powershell
    git clone https://github.com/willtheorangeguy/mkdocs.git ../donor-mkdocs-template
    & ../donor-mkdocs-template/scripts/docs-serve.ps1 -Build
    & ../donor-mkdocs-template/scripts/docs-serve.ps1
    ```

=== "Linux and macOS"

    ```bash
    git clone https://github.com/willtheorangeguy/mkdocs.git ../donor-mkdocs-template
    bash ../donor-mkdocs-template/scripts/docs-serve.sh --build
    bash ../donor-mkdocs-template/scripts/docs-serve.sh
    ```

Open the [site preview](http://127.0.0.1:8000/) while the documentation server is running. Read the [writing standard](https://github.com/willtheorangeguy/mkdocs/blob/main/docs.instructions.md) before editing site pages.

## Submit changes

Run the checks in [Testing](./testing.md) before opening a pull request. Follow the [contributing guide](https://github.com/willtheorangeguy/.github/blob/main/CONTRIBUTING.md) and keep real donor records out of fixtures.
