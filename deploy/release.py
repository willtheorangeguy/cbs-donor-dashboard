"""Prepare a release Compose file and a ZIP containing the Compose file and .env."""
import argparse
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent


def prepare(repository, tag, output):
    repository = repository.lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9._-]*", repository):
        raise ValueError("Expected a GitHub owner/repository")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise ValueError("The release tag must be a valid Docker image tag")

    prefix = f"ghcr.io/{repository}"
    compose = (HERE / "standalone.template").read_text(encoding="utf-8")
    for placeholder, service in (("WEB", "web"), ("FIREFOX", "firefox")):
        recipe = f"    build:\n      dockerfile_inline: |\n@{placeholder}@"
        compose = compose.replace(recipe, f"    image: {prefix}-{service}:{tag}")
    if "@WEB@" in compose or "@FIREFOX@" in compose:
        raise ValueError("Could not replace the Compose build recipes")

    output.mkdir(parents=True, exist_ok=True)
    (output / "docker-compose.yml").write_bytes(compose.encode("utf-8"))
    with ZipFile(output / "donor-dashboard-compose.zip", "w", compression=ZIP_DEFLATED) as bundle:
        bundle.writestr("docker-compose.yml", compose)
        bundle.writestr(".env", (HERE / "env.example").read_text(encoding="utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", help="GitHub owner/repository")
    parser.add_argument("tag", help="Release tag")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.repository, args.tag, args.output)
