"""Build read-only DMGs and check the copied applications after ejecting the volume."""
from pathlib import Path
import os
import platform
import subprocess
import tempfile

ARCHS = {
    "AppleSilicon": {"arm64"},
    "Intel": {"x86_64"},
    "Universal": {"arm64", "x86_64"},
}


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def check_inventory(folder, version):
    expected = {f"Ciallo-Mac-{version}-{label}.{ext}"
                for label in ARCHS for ext in ("pkg", "dmg")}
    actual = {f.name for f in folder.iterdir() if f.suffix in (".pkg", ".dmg") and f.is_file()}
    if actual != expected:
        raise ValueError(f"Unexpected or missing release files: {sorted(actual ^ expected)}")


def create_disk_image(app, image):
    """Copy the final signed app without modifying it or the original package."""
    if image.exists():
        raise FileExistsError(image)
    with tempfile.TemporaryDirectory(dir=image.parent.parent) as folder:
        stage = Path(folder)
        run("/usr/bin/ditto", app, stage / "Ciallo.app")
        (stage / "Applications").symlink_to("/Applications", target_is_directory=True)
        run("hdiutil", "create", "-fs", "HFS+", "-format", "UDZO", "-volname", "Ciallo",
            "-srcfolder", stage, image)
    print(image.name, image.stat().st_size, flush=True)


def verify_disk_image(image, reference, label, destination):
    """Verify the actual on-disk contents. Never overwrite an installed copy."""
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    run("hdiutil", "verify", image)
    with tempfile.TemporaryDirectory() as work:
        mount = Path(work) / "volume"
        run("hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
        try:
            if os.readlink(mount / "Applications") != "/Applications":
                raise ValueError("Unexpected Applications link")
            run("/usr/bin/ditto", mount / "Ciallo.app", destination)
        finally:
            run("hdiutil", "detach", mount)
    run("diff", "-qr", reference, destination)
    run("codesign", "--verify", "--deep", "--strict", destination)
    exe = destination / "Contents/MacOS/CCNN"
    cpus = set(subprocess.check_output(["lipo", "-archs", exe], text=True).split())
    if cpus != ARCHS[label]:
        raise ValueError(f"Wrong architecture for {image.name}: {sorted(cpus)}")
    if platform.machine() in cpus:
        run(exe, "--check-worker", "--browsers", timeout=120)
        print(image.name, "offline checks passed on", platform.machine(), flush=True)
    print(image.name, "verified after copy and eject", flush=True)
