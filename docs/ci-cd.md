# CI/CD

GitHub Actions verifies source changes, publishes versioned homelab images, and deploys the documentation site.

## Tests

**Tests** runs on pushes to `main`, pull requests, and manual dispatches. It verifies migrations, checks JavaScript syntax and the generated standalone file, and runs Django tests on SQLite with Python 3.13 and 3.14. Separate jobs run the PostgreSQL and Chromium smoke tests and the standalone Firefox capture smoke test.

## Application releases

**Publish release** runs when a GitHub release is published. It checks out the release tag, verifies the portable Compose file, builds the web and Firefox images, and starts the image-only Compose stack before publishing. The pipeline pushes two Linux AMD64 images to GitHub Container Registry (GHCR), then uploads `docker-compose.yml` and `donor-dashboard-compose.zip` to the release.

Use **Run workflow** with an existing published tag to retry packaging and publishing for that release. To generate the Compose and ZIP assets locally without publishing, run the same packaging script.

```sh
python deploy/release.py willtheorangeguy/cbs-donor-dashboard v0.3.0 release-assets
```

This creates `release-assets/docker-compose.yml` and `release-assets/donor-dashboard-compose.zip`. Both reference the existing `v0.3.0` image tags.

## Documentation

**Docs Lint** checks Markdown style, builds in strict mode, and verifies external links on documentation pull requests. **Docs** builds and publishes to GitHub Pages when documentation changes reach `main`. Both callers use the [shared MkDocs workflows](https://github.com/willtheorangeguy/mkdocs/tree/main/.github/workflows). See [Development setup](./development.md#preview-the-documentation) for the same strict build on your machine.
