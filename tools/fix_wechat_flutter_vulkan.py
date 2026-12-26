#!/usr/bin/env python3
"""
Fix WeChat Official Account (BizFlutterTLFlutterViewActivity) freeze on
TB371FC ColorOS 17 · Slate V2.4 (Linux 6.18.65 + Mesa Turnip vulkan.freedreno.so).

Root cause:
  WeChat detects Turnip Vulkan and writes `vulkan_test_result = 1` into
  /data/data/com.tencent.mm/files/mmkv/flutter_vulkan_config. When opening
  Flutter pages (e.g. Official Accounts), `1.raster` calls vkQueueSubmit in
  vulkan.freedreno.so and deadlocks permanently inside kernel
  `drm_syncobj_timeline_wait_ioctl`.

What this script does (via ADB + Root):
  1. Backs up `flutter_vulkan_config` and `.crc` to /data/local/tmp/wechat_vk_bak/.
  2. Flips `vulkan_test_result` from 1 -> 0 in-place (preserving uid/gid/SELinux)
     and recomputes the exact MMKV CRC32 header in `flutter_vulkan_config.crc`.
  3. Compiles WeChat's primary APK, XWeb, and secondary Tinker DEX (`speed-profile`)
     to eliminate interpreter stutter.
  4. Restarts WeChat and verifies `vulkan.freedreno.so` is no longer mapped.
"""
import argparse
import shutil
import struct
import subprocess
import sys
import time
import zlib

MMKV_PATH = "/data/data/com.tencent.mm/files/mmkv/flutter_vulkan_config"
CRC_PATH = MMKV_PATH + ".crc"


def adb_su(adb: str, cmd: str, check: bool = True) -> bytes:
    res = subprocess.run([adb, "shell", "su", "-c", cmd], capture_output=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"adb su failed ({res.returncode}): {res.stderr.decode(errors='ignore')}")
    return res.stdout


def main():
    parser = argparse.ArgumentParser(description="Fix WeChat Flutter Turnip Vulkan deadlock on TB371FC ColorOS 17")
    parser.add_argument("--adb", default=shutil.which("adb") or "adb", help="Path to adb executable")
    parser.add_argument("--skip-aot", action="store_true", help="Skip cmd package compile step")
    args = parser.parse_args()

    print("[1/5] Checking ADB + Root access...")
    uid = adb_su(args.adb, "id -u").decode().strip()
    if uid != "0":
        sys.exit(f"ERROR: Root required (got uid={uid}). Enable Shell root in SukiSU first.")

    print("[2/5] Stopping WeChat and backing up flutter_vulkan_config...")
    adb_su(args.adb, "am force-stop com.tencent.mm")
    adb_su(
        args.adb,
        f"mkdir -p /data/local/tmp/wechat_vk_bak && "
        f"cp -a {MMKV_PATH} /data/local/tmp/wechat_vk_bak/ && "
        f"cp -a {CRC_PATH} /data/local/tmp/wechat_vk_bak/",
    )

    raw_hex = adb_su(args.adb, f"od -tx1 -An -N 256 {MMKV_PATH}").decode()
    crc_hex = adb_su(args.adb, f"od -tx1 -An -N 64 {CRC_PATH}").decode()
    data = bytearray(bytes.fromhex(raw_hex))
    crc_data = bytearray(bytes.fromhex(crc_hex))

    actual_size = struct.unpack_from("<I", crc_data, 24)[0]
    if actual_size <= 0 or actual_size + 4 > len(data):
        sys.exit(f"ERROR: Unexpected MMKV actualSize={actual_size} in {CRC_PATH}")

    old_crc = struct.unpack_from("<I", crc_data, 0)[0]
    calc_crc = zlib.crc32(data[4 : 4 + actual_size]) & 0xFFFFFFFF
    if old_crc != calc_crc:
        sys.exit(f"ERROR: Existing CRC mismatch (file=0x{old_crc:08x}, calc=0x{calc_crc:08x}); aborting safely.")

    marker = b"\x12vulkan_test_result\x01"
    idx = data.find(marker, 0, 4 + actual_size)
    if idx < 0:
        sys.exit("ERROR: Could not locate 'vulkan_test_result' entry inside flutter_vulkan_config.")
    val_off = idx + len(marker)

    if data[val_off] == 0:
        print(f"    vulkan_test_result at offset {val_off} is already 0 (Vulkan already disabled).")
    else:
        print(f"[3/5] Patching vulkan_test_result (offset {val_off}: {data[val_off]} -> 0) and updating CRC32...")
        data[val_off] = 0
        new_crc = zlib.crc32(data[4 : 4 + actual_size]) & 0xFFFFFFFF
        crc_oct = "".join(f"\\{b:03o}" for b in struct.pack("<I", new_crc))
        adb_su(
            args.adb,
            f"printf '\\000' | dd of={MMKV_PATH} bs=1 seek={val_off} count=1 conv=notrunc 2>/dev/null && "
            f"printf '{crc_oct}' | dd of={CRC_PATH} bs=1 seek=0 count=4 conv=notrunc 2>/dev/null",
        )
        print(f"    Updated CRC32: 0x{old_crc:08x} -> 0x{new_crc:08x}")

    if not args.skip_aot:
        print("[4/5] Running speed-profile AOT compilation for WeChat primary + Tinker secondary DEX...")
        adb_su(args.adb, "cmd package compile -m speed-profile -f com.tencent.mm")
        adb_su(args.adb, "cmd package compile -m speed-profile --secondary-dex -f com.tencent.mm")

    print("[5/5] Relaunching WeChat and verifying vulkan.freedreno.so is NOT loaded...")
    adb_su(args.adb, "am start -n com.tencent.mm/.ui.LauncherUI")
    time.sleep(4)
    pid = adb_su(args.adb, "pidof com.tencent.mm", check=False).decode().strip().split()
    if pid:
        maps = adb_su(args.adb, f"grep -i freedreno /proc/{pid[0]}/maps || true").decode().strip()
        if maps:
            print("WARNING: vulkan.freedreno.so is still mapped:\n" + maps)
        else:
            print(f"SUCCESS: WeChat (PID {pid[0]}) is running cleanly on Mesa OpenGL ES without vulkan.freedreno.so!")
    else:
        print("WeChat started; please open Official Accounts on tablet to verify.")


if __name__ == "__main__":
    main()
