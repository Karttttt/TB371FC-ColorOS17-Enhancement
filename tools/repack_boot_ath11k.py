#!/usr/bin/env python3
"""
Repack TB371FC ColorOS 17 Slate V2.5 boot_a.img replacing ONLY
lib/modules/wlan/ath11k.ko inside the gzipped cpio ramdisk, preserving
kernel, DTB, header, and every other ramdisk entry bit-for-bit.
"""
import gzip
import hashlib
import struct
import sys
from pathlib import Path


def align_up(v: int, a: int) -> int:
    return (v + a - 1) // a * a


def parse_cpio(raw: bytes):
    entries = []
    pos = 0
    while pos < len(raw):
        assert raw[pos:pos + 6] == b"070701", f"Bad cpio magic at {pos}: {raw[pos:pos+6]!r}"
        hdr = raw[pos:pos + 110]
        filesize = int(hdr[54:62], 16)
        namesize = int(hdr[94:102], 16)
        name_start = pos + 110
        name_raw = raw[name_start:name_start + namesize]
        name = name_raw[:-1].decode("utf-8", "ignore")
        data_start = align_up(name_start + namesize, 4)
        fdata = raw[data_start:data_start + filesize]
        entries.append((hdr, name_raw, fdata))
        pos = align_up(data_start + filesize, 4)
        if name == "TRAILER!!!":
            break
    trailing = raw[pos:]
    return entries, trailing


def build_cpio(entries, trailing: bytes) -> bytes:
    out = bytearray()
    for hdr, name_raw, fdata in entries:
        new_hdr = bytearray(hdr)
        new_hdr[54:62] = f"{len(fdata):08x}".encode("ascii")
        out.extend(new_hdr)
        out.extend(name_raw)
        while len(out) % 4:
            out.append(0)
        out.extend(fdata)
        while len(out) % 4:
            out.append(0)
    out.extend(trailing)
    return bytes(out)


def repack_boot(orig_boot_path: Path, patched_ko_path: Path, out_boot_path: Path):
    boot = orig_boot_path.read_bytes()
    patched_ko = patched_ko_path.read_bytes()

    magic, ksize, kaddr, rsize, raddr, ssize, saddr, tags_addr, pagesize, hdrver, os_ver = struct.unpack_from(
        "<8sIIIIIIIIII", boot, 0
    )
    assert magic == b"ANDROID!" and hdrver == 2 and ssize == 0
    rec_dtbo_size, rec_dtbo_off, hdr_size, dtb_size, dtb_addr = struct.unpack_from("<IQIIQ", boot, 1632)
    assert rec_dtbo_size == 0

    k_off = pagesize
    r_off = k_off + align_up(ksize, pagesize)
    dtb_off = r_off + align_up(rsize, pagesize)

    hdr_page = bytearray(boot[:pagesize])
    kernel_bytes = boot[k_off:k_off + ksize]
    orig_rd_gz = boot[r_off:r_off + rsize]
    dtb_bytes = boot[dtb_off:dtb_off + dtb_size]

    orig_rd = gzip.decompress(orig_rd_gz)
    entries, trailing = parse_cpio(orig_rd)

    replaced = 0
    new_entries = []
    for hdr, name_raw, fdata in entries:
        name = name_raw[:-1].decode("utf-8", "ignore")
        if name == "lib/modules/wlan/ath11k.ko":
            print(f"Replacing {name}: {len(fdata)} -> {len(patched_ko)} bytes")
            new_entries.append((hdr, name_raw, patched_ko))
            replaced += 1
        else:
            new_entries.append((hdr, name_raw, fdata))
    assert replaced == 1, f"Expected 1 ath11k.ko, found {replaced}"

    new_rd = build_cpio(new_entries, trailing)
    new_rd_gz = gzip.compress(new_rd, compresslevel=9, mtime=0)
    new_rsize = len(new_rd_gz)
    print(f"Ramdisk gz size: {rsize} -> {new_rsize} bytes (delta {new_rsize - rsize:+d} bytes)")

    # Update ramdisk_size and SHA1 id in header page
    struct.pack_into("<I", hdr_page, 16, new_rsize)
    h = hashlib.sha1()
    h.update(kernel_bytes); h.update(struct.pack("<I", ksize))
    h.update(new_rd_gz); h.update(struct.pack("<I", new_rsize))
    h.update(b""); h.update(struct.pack("<I", 0))
    h.update(b""); h.update(struct.pack("<I", 0))
    h.update(dtb_bytes); h.update(struct.pack("<I", dtb_size))
    hdr_page[576:596] = h.digest()
    hdr_page[596:608] = b"\x00" * 12

    out = bytearray()
    out.extend(hdr_page)
    out.extend(kernel_bytes)
    out.extend(b"\x00" * (align_up(len(out), pagesize) - len(out)))
    out.extend(new_rd_gz)
    out.extend(b"\x00" * (align_up(len(out), pagesize) - len(out)))
    out.extend(dtb_bytes)
    out.extend(b"\x00" * (align_up(len(out), pagesize) - len(out)))

    out_boot_path.write_bytes(out)
    print(f"Wrote {out_boot_path} ({len(out)} bytes, SHA256={hashlib.sha256(out).hexdigest()})")

    # Round-trip verification!
    verify = out_boot_path.read_bytes()
    v_ksize, _, v_rsize = struct.unpack_from("<III", verify, 8)
    v_k = verify[pagesize:pagesize + v_ksize]
    v_r_off = pagesize + align_up(v_ksize, pagesize)
    v_rd = gzip.decompress(verify[v_r_off:v_r_off + v_rsize])
    v_dtb_off = v_r_off + align_up(v_rsize, pagesize)
    v_dtb = verify[v_dtb_off:v_dtb_off + dtb_size]
    assert v_k == kernel_bytes, "Kernel mismatch!"
    assert v_dtb == dtb_bytes, "DTB mismatch!"
    v_entries, v_trailing = parse_cpio(v_rd)
    assert len(v_entries) == len(entries) and v_trailing == trailing
    for (oh, on, od), (vh, vn, vd) in zip(entries, v_entries):
        assert on == vn
        nm = on[:-1].decode("utf-8", "ignore")
        if nm == "lib/modules/wlan/ath11k.ko":
            assert vd == patched_ko, "Patched ath11k.ko mismatch!"
        else:
            assert oh == vh and od == vd, f"Entry {nm} altered!"
    print(f"Round-trip verification 100% PASS! ({len(v_entries)} cpio entries intact, kernel & DTB bit-exact)")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(f"Usage: python {Path(__file__).name} <orig_boot_a.img> <patched_ath11k.ko> <out_boot_a_fixed.img>")
        sys.exit(1)
    repack_boot(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
