"""Build the Firefox sign-in check on a Docker host and forward its viewer over SSH."""
import argparse
from pathlib import Path
import subprocess
import tarfile
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", help="SSH destination, such as user@debian-lxc")
    destination = parser.parse_args().destination
    context = Path(__file__).resolve().parents[1] / "docker" / "firefox-check"
    with tempfile.TemporaryFile() as archive:
        with tarfile.open(fileobj=archive, mode="w:gz") as files:
            for name in ("Dockerfile", "start.sh", "capture.py", "cards.js", "import.user.js"):
                files.add(context / name, arcname=name)
        archive.seek(0)
        print("When the viewer password appears, open http://127.0.0.1:16080/vnc.html", flush=True)
        return subprocess.run([
            "ssh", "-T", "-o", "ExitOnForwardFailure=yes",
            "-L", "127.0.0.1:16080:127.0.0.1:6080", "--", destination,
            "docker build -t donor-firefox-check - && "
            "docker run --rm --init --name donor-firefox-check --shm-size=512m "
            "-p 127.0.0.1:6080:6080 donor-firefox-check",
        ], stdin=archive).returncode


if __name__ == "__main__":
    raise SystemExit(main())
