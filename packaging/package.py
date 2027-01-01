"""Build the universal DMG from the signed dual-architecture application."""
from pathlib import Path
import plistlib
import sys

from disk_image import create_disk_image, image_name


def build(folder):
    app = folder / "stage" / "Ciallo.app"
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    release = folder / "release"
    release.mkdir()
    create_disk_image(app, release / image_name(info["CFBundleShortVersionString"]))


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
