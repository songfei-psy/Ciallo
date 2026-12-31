"""The graphical installer should never require external welcome documents."""
from pathlib import Path
import plistlib
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.dist = ET.parse(ROOT / "packaging/Distribution.xml")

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
