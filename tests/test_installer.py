"""The graphical installer should never require external welcome documents."""
from pathlib import Path
import importlib.util
import plistlib
import tempfile
from unittest.mock import patch
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.dist = ET.parse(ROOT / "packaging/Distribution.xml")

    def test_release_identity_and_links(self):
        info=plistlib.loads((ROOT/"mac/Info.plist").read_bytes())
        version=info["CFBundleShortVersionString"]
        self.assertRegex(version,r"^[0-9]+[.][0-9]+[.][0-9]+$")
        self.assertEqual(info["CFBundleIdentifier"],"org.ccnn.meeting.assistant")
        self.assertEqual(info["CFBundleDisplayName"],"Ciallo ～(∠・ω< )⌒★!")
        self.assertIn(f'VERSION = "{version}"',(ROOT/"ccnn/gui.py").read_text())
        self.assertTrue((ROOT/"packaging/Notices/Components.txt").read_text().startswith(f"Ciallo {version} "))
        base=f"https://github.com/songfei-psy/Ciallo/releases/download/v{version}/"
        files={f"Ciallo-Mac-{version}-{name}.{ext}" for name in ("AppleSilicon","Intel","Universal")
               for ext in ("dmg","pkg")} | {"SHA256SUMS.txt","SHA256SUMS-DMG.txt"}
        for path in ("README.md","docs/release.md"):
            page=(ROOT/path).read_text()
            for asset in files:
                self.assertIn(f"({base}{asset})",page)
            self.assertLess(page.index(".dmg)"),page.index(".pkg)"))
            self.assertIn("WebKit",page)

    def test_uses_system_installer_pages(self):
        for tag in ("welcome", "conclusion"):
            with self.subTest(tag=tag):
                self.assertIsNone(self.dist.find(tag))

    def test_selected_component_is_the_application(self):
        choice = self.dist.find("choices-outline/line").attrib["choice"]
        ref = self.dist.find(f"choice[@id='{choice}']/pkg-ref").attrib["id"]
        self.assertEqual(self.dist.find(f"pkg-ref[@id='{ref}']").text, "Ciallo-core.pkg")
        self.assertEqual(self.dist.find("options").attrib["require-scripts"], "false")

    def test_installer_minimum_matches_drag_and_drop_app(self):
        info = plistlib.loads((ROOT / "mac/Info.plist").read_bytes())
        self.assertEqual(self.dist.find(".//os-version").attrib["min"], info["LSMinimumSystemVersion"])


class DiskImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("disk_image", ROOT / "packaging/disk_image.py")
        cls.image = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.image)

    def test_native_checks_run_for_both_universal_architectures(self):
        for arch, expected in (("arm64", {"AppleSilicon", "Universal"}),
                               ("x86_64", {"Intel", "Universal"})):
            with self.subTest(arch=arch):
                self.assertEqual({label for label, cpus in self.image.ARCHS.items() if arch in cpus}, expected)

    def test_release_requires_matching_pairs(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            for label in ("AppleSilicon", "Intel", "Universal"):
                for suffix in ("pkg", "dmg"):
                    (out / f"Ciallo-Mac-2.0-{label}.{suffix}").touch()
            self.image.check_inventory(out, "2.0")
            (out / "Ciallo-Mac-2.0-Intel.dmg").rename(out / "Ciallo-Mac-1.9-Intel.dmg")
            with self.assertRaises(ValueError):
                self.image.check_inventory(out, "2.0")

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
