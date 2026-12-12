from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.test import SimpleTestCase

from deploy.release import prepare


class ReleaseAssetTests(SimpleTestCase):
    def test_archive_contains_versioned_image_only_compose_and_public_settings(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            prepare("Example/Donor-Dashboard", "v1.2.3", output)
            with ZipFile(output / "donor-dashboard-compose.zip") as archive:
                self.assertCountEqual(archive.namelist(), ["docker-compose.yml", ".env"])
                compose = archive.read("docker-compose.yml")
                settings = archive.read(".env")
            self.assertEqual(compose, (output / "docker-compose.yml").read_bytes())
            self.assertIn(b"ghcr.io/example/donor-dashboard-web:v1.2.3", compose)
            self.assertIn(b"ghcr.io/example/donor-dashboard-firefox:v1.2.3", compose)
            self.assertNotIn(b"dockerfile_inline:", compose)
            self.assertIn(b"BIND_ADDRESS=127.0.0.1", settings)
            self.assertNotIn(b"SECRET", settings)
            self.assertNotIn(b"PASSWORD", settings)

    def test_invalid_docker_tag_does_not_create_release_assets(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "release"
            with self.assertRaisesMessage(ValueError, "valid Docker image tag"):
                prepare("example/donor-dashboard", "release/1.2.3", output)
            self.assertFalse(output.exists())
