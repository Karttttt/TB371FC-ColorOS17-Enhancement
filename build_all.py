#!/usr/bin/env python3
"""Package all TB371FC ColorOS 17 enhancement modules from modules/ into dist/."""
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
MODULES_DIR = ROOT / "modules"
DIST_DIR = ROOT / "dist"
DIST_DIR.mkdir(exist_ok=True)

UPDATE_BINARY = """#!/sbin/sh
umask 022
ui_print() { echo "$1"; }
OUTFD=$2
ZIPFILE=$3
if [ -f /data/adb/magisk/util_functions.sh ]; then
  . /data/adb/magisk/util_functions.sh
  install_module
  exit 0
fi
exit 0
"""

UPDATER_SCRIPT = "#MAGISK\n"

TARGETS = [
    ("tb371fc_c17_extreme_perf", "tb371fc-c17-extreme-perf-v1.1.zip"),
    ("tb371fc_dashboard", "tb371fc-dashboard-v2.0.zip"),
    ("tb371fc_bootloop_guard", "tb371fc-bootloop-guard-v1.0.zip"),
]


def build_module(src_dir: Path, out_zip: Path) -> None:
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for meta_name, meta_body, is_exec in [
            ("META-INF/com/google/android/update-binary", UPDATE_BINARY, True),
            ("META-INF/com/google/android/updater-script", UPDATER_SCRIPT, False),
        ]:
            zi = zipfile.ZipInfo(meta_name, date_time=(2026, 12, 26, 22, 45, 0))
            zi.external_attr = (0o755 if is_exec else 0o644) << 16
            zf.writestr(zi, meta_body.encode("utf-8"))

        for path in sorted(src_dir.rglob("*")):
            if path.is_dir():
                continue
            rel = path.relative_to(src_dir).as_posix()
            raw = path.read_bytes().replace(b"\r\n", b"\n")
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 26, 22, 45, 0))
            is_exec = rel.endswith(".sh")
            zi.external_attr = (0o755 if is_exec else 0o644) << 16
            zf.writestr(zi, raw)
    print(f"Built {out_zip.relative_to(ROOT)} ({out_zip.stat().st_size} bytes)")


def main() -> None:
    for folder, zip_name in TARGETS:
        build_module(MODULES_DIR / folder, DIST_DIR / zip_name)


if __name__ == "__main__":
    main()
