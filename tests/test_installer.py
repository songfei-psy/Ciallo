"""Guard the single universal Mac download and its release notes."""
from pathlib import Path
import importlib.util
import plistlib
import tempfile
from unittest.mock import patch
import unittest
import re

ROOT = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def test_release_identity_and_links(self):
        info=plistlib.loads((ROOT/"mac/Info.plist").read_bytes())
        version=info["CFBundleShortVersionString"]
        self.assertRegex(version,r"^[0-9]+[.][0-9]+[.][0-9]+$")
        self.assertEqual(info["CFBundleIdentifier"],"org.ccnn.meeting.assistant")
        self.assertEqual(info["CFBundleDisplayName"],"Ciallo ～(∠・ω< )⌒★!")
        self.assertIn(f'VERSION = "{version}"',(ROOT/"ccnn/gui.py").read_text())
        self.assertTrue((ROOT/"packaging/Notices/Components.txt").read_text().startswith(f"Ciallo {version} "))
        base=f"https://github.com/songfei-psy/Ciallo/releases/download/v{version}/"
        files={f"Ciallo-Mac-{version}-Universal.dmg", "SHA256SUMS.txt"}
        for path in ("README.md","docs/release.md"):
            page=(ROOT/path).read_text()
            links=re.findall(r"https://github[.]com/songfei-psy/Ciallo/releases/download/[^)\s]+",page)
            self.assertCountEqual(links,[base+name for name in files])
            self.assertIn("WebKit",page)
            self.assertNotIn(".pkg",page)

    def test_workflow_only_publishes_the_selected_disk_image_and_checksum(self):
        workflow=(ROOT/".github/workflows/release.yml").read_text()
        publish=next(line for line in workflow.splitlines() if "gh release create" in line)
        self.assertIn('"$image" SHA256SUMS.txt --repo',publish)
        self.assertNotIn("*",publish)
        self.assertNotIn(".pkg",publish)


class DiskImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("disk_image", ROOT / "packaging/disk_image.py")
        cls.image = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.image)

    def test_universal_requires_both_architectures(self):
        self.assertEqual(self.image.ARCHS, {"x86_64","arm64"})

    def test_inventory_requires_image_and_checksum_only(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)
            image=out/"Ciallo-Mac-2.0.0-Universal.dmg"
            image.touch()
            with self.assertRaises(ValueError):
                self.image.check_inventory(out,"2.0.0")
            (out/"SHA256SUMS.txt").touch()
            self.image.check_inventory(out,"2.0.0")
            for name in ("Ciallo-Mac-2.0.0-Intel.dmg","old.pkg","extra.txt"):
                extra=out/name
                extra.touch()
                with self.assertRaises(ValueError):
                    self.image.check_inventory(out,"2.0.0")
                extra.unlink()
            with self.assertRaises(ValueError):
                self.image.check_inventory(out,"2.1.0")

    def test_image_has_app_and_applications_link(self):
        def simulate(*args, **kwargs):
            if args[0] == "/usr/bin/ditto":
                Path(args[2]).mkdir()
            elif args[0:2] == ("hdiutil", "create"):
                stage = Path(args[args.index("-srcfolder") + 1])
                self.assertEqual({f.name for f in stage.iterdir()}, {"Applications", "Ciallo.app"})
                self.assertEqual((stage / "Applications").readlink(), Path("/Applications"))
                self.assertIn("UDZO", args)
                Path(args[-1]).touch()
        with tempfile.TemporaryDirectory() as folder, patch.object(self.image, "run", simulate):
            out = Path(folder)
            (out / "Ciallo.app").mkdir()
            self.image.create_disk_image(out / "Ciallo.app", out / "test.dmg")
            self.assertTrue((out / "test.dmg").is_file())
