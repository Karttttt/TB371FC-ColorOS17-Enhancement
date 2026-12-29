#!/usr/bin/env python3
"""
Surgical ARM64 binary patch (v2) for TB371FC ColorOS 17 Slate V2.5 ath11k.ko:
Fixes the ar->arvifs self-loop infinite hang in ath11k_mac_txpower_recalc+0x34.

Root cause (verified from live NMI crash dump, ramoops panic dump & V2.5 ath11k.ko disassembly):
  In ath11k_mac_op_add_interface(), Slate V2.5 added a duplicate-arvif guard
  ("TB371FC: skip duplicate arvif %u in ar->arvifs") at +0x484, AFTER
  memset(arvif, 0, 0x710) (+0x0f0) and INIT_LIST_HEAD(&arvif->list) (+0x118/+0x124).
  When add_interface() is called on a vif still linked in ar->arvifs (whose drv_priv
  may already have been zeroed by mac80211 so arvif->list.next == NULL, or still linked):
  INIT_LIST_HEAD overwrites arvif->list.next = &arvif->list while ar->arvifs.next still
  points to &arvif->list. The +0x484 guard then skips list_add(), leaving a 1-node
  self-loop in ar->arvifs. 20 lines later (+0x6d4), ath11k_mac_txpower_recalc() spins
  forever at +0x34 (ldr x9, [x9]) at 100% CPU while holding rtnl_lock.

Fix (v2):
  Hook +0x0ec (add x26, x20, #0x830, immediately before bl memset) with a bl to a
  224-byte helper appended to .text that acquires ar->data_lock, safely walks
  ar->arvifs (bounded to 64 steps), validates every pointer (rejects NULL, LIST_POISON1/2,
  and non-0xffff... kernel addresses via asr #48 + cmn #1), unlinks &arvif->list via
  list_del_init BEFORE memset runs (repairing NULL/poison/self-loop links cleanly to head),
  releases ar->data_lock, restores memset's x0/x1/x2 arguments, and returns to +0x0f0.
"""
import struct
import sys
from pathlib import Path


def enc_bl(from_off: int, to_off: int) -> int:
    diff = to_off - from_off
    assert diff % 4 == 0
    return 0x94000000 | ((diff // 4) & 0x03FFFFFF)


def enc_b(from_off: int, to_off: int) -> int:
    diff = to_off - from_off
    assert diff % 4 == 0
    return 0x14000000 | ((diff // 4) & 0x03FFFFFF)


def enc_bcond(cond: int, from_off: int, to_off: int) -> int:
    diff = to_off - from_off
    assert diff % 4 == 0
    return 0x54000000 | (((diff // 4) & 0x7FFFF) << 5) | (cond & 0xF)


def enc_cbz_w(reg: int, from_off: int, to_off: int) -> int:
    diff = to_off - from_off
    assert diff % 4 == 0
    return 0x34000000 | (((diff // 4) & 0x7FFFF) << 5) | (reg & 0x1F)


def enc_asr_x(rd: int, rn: int, shift: int) -> int:
    # sbfm xRd, xRn, #shift, #63
    return 0x93400000 | ((shift & 63) << 16) | (63 << 10) | ((rn & 31) << 5) | (rd & 31)


def enc_cmn_x_imm(rn: int, imm12: int) -> int:
    # adds xzr, xRn, #imm12
    return 0xB100001F | ((imm12 & 0xFFF) << 10) | ((rn & 31) << 5)


def build_stub(stub_base: int):
    """Build exact ARM64 machine code for tb371fc_pre_memset_unlink_arvif (v2)."""
    EQ, NE = 0, 1
    # Label layout (each instruction = 4 bytes):
    # 0x00: paciasp
    # 0x04: stp x29, x30, [sp, #-16]!
    # 0x08: mov x29, sp
    # 0x0c: add x26, x20, #0x830
    # 0x10: movz w8, #0x39c8
    # 0x14: add x0, x19, x8
    # 0x18: bl _raw_spin_lock_bh          (RELA at +0x18)
    # 0x1c: movz w8, #0x39d0
    # 0x20: add x8, x19, x8               (x8 = head = &ar->arvifs)
    # 0x24: add x13, x20, #0x8b0          (x13 = target = &arvif->list)
    # 0x28: mov x12, x8                   (x12 = prev_walk = head)
    # 0x2c: ldr x9, [x8, #0]              (x9 = cur = head->next)
    # 0x30: movz w14, #64                 (w14 = guard)
    # loop (0x34):
    # 0x34: cmp x9, x8                    (cur == head?)
    # 0x38: b.eq done (0xb4)
    # 0x3c: cbz w14, done (0xb4)
    # 0x40: sub w14, w14, #1
    # Validate cur (x9) is a valid 0xffff... kernel address (rejects NULL & LIST_POISON):
    # 0x44: asr x15, x9, #48
    # 0x48: cmn x15, #1                   (top16(x9) == 0xffff?)
    # 0x4c: b.ne fix_cur_bad (0xa8)       (if cur is NULL/poison -> terminate prev_walk at head)
    # 0x50: ldr x10, [x9, #0]             (x10 = next = cur->next)
    # 0x54: cmp x9, x13                   (cur == target?)
    # 0x58: b.eq found (0x78)
    # Not target: validate next (x10) != cur and top16(x10) == 0xffff:
    # 0x5c: cmp x10, x9
    # 0x60: b.eq fix_other (0x9c)
    # 0x64: asr x15, x10, #48
    # 0x68: cmn x15, #1
    # 0x6c: b.ne fix_other (0x9c)
    # 0x70: mov x12, x9                   (prev_walk = cur)
    # 0x74: mov x9, x10                   (cur = next)
    # 0x78: <-- wait, shift found to 0x7c!
    # Let's place b loop at 0x78, found at 0x7c:
    # 0x78: b loop (0x34)
    # found (0x7c): cur == target!
    #   If x10 == x9 OR top16(x10) != 0xffff (e.g. NULL from mac80211 memset, or LIST_POISON),
    #   replace x10 with x8 (head) before unlinking!
    # 0x7c: asr x15, x10, #48
    # 0x80: cmn x15, #1
    # 0x84: csel x10, x10, x8, eq         (if top16 != 0xffff -> x10 = head)
    # 0x88: cmp x10, x9
    # 0x8c: csel x10, x8, x10, eq         (if x10 == cur -> x10 = head)
    # 0x90: str x10, [x12, #0]            (prev_walk->next = next)
    # 0x94: str x12, [x10, #8]            (next->prev = prev_walk)
    # 0x98: str x9, [x9, #0]              (cur->next = cur)
    # 0x9c: str x9, [x9, #8]              (cur->prev = cur)
    # 0xa0: b done (0xbc)
    # fix_other (0xa4): cur is valid non-target, but cur->next is NULL/poison/self-loop
    # 0xa4: str x8, [x9, #0]              (cur->next = head)
    # 0xa8: str x12, [x9, #8]             (cur->prev = prev_walk)
    # 0xac: str x9, [x8, #8]              (head->prev = cur)
    # 0xb0: b done (0xbc)
    # fix_cur_bad (0xb4): cur itself is NULL/poison -> close list at prev_walk
    # 0xb4: str x8, [x12, #0]             (prev_walk->next = head)
    # 0xb8: str x12, [x8, #8]             (head->prev = prev_walk)
    # done (0xbc):
    # 0xbc: movz w8, #0x39c8
    # 0xc0: add x0, x19, x8
    # 0xc4: bl _raw_spin_unlock_bh        (RELA at +0xc4)
    # 0xc8: mov x0, x26                   (x0 = arvif)
    # 0xcc: mov w1, wzr                   (w1 = 0)
    # 0xd0: movz w2, #0x710               (w2 = 0x710)
    # 0xd4: ldp x29, x30, [sp], #16
    # 0xd8: autiasp
    # 0xdc: ret                           (total = 0xe0 = 224 bytes, 16-byte aligned)

    insns = [
        0xD503233F,                         # 0x00: paciasp
        0xA9BF7BFD,                         # 0x04: stp x29, x30, [sp, #-16]!
        0x910003FD,                         # 0x08: mov x29, sp
        0x9120C29A,                         # 0x0c: add x26, x20, #0x830
        0x52873908,                         # 0x10: movz w8, #0x39c8
        0x8B080260,                         # 0x14: add x0, x19, x8
        0x94000000,                         # 0x18: bl _raw_spin_lock_bh (RELA)
        0x52873A08,                         # 0x1c: movz w8, #0x39d0
        0x8B080268,                         # 0x20: add x8, x19, x8
        0x9122C28D,                         # 0x24: add x13, x20, #0x8b0
        0xAA0803EC,                         # 0x28: mov x12, x8
        0xF9400109,                         # 0x2c: ldr x9, [x8, #0]
        0x5280080E,                         # 0x30: movz w14, #64
        # loop (0x34):
        0xEB08013F,                         # 0x34: cmp x9, x8
        enc_bcond(EQ, 0x38, 0xBC),          # 0x38: b.eq done
        enc_cbz_w(14, 0x3C, 0xBC),          # 0x3c: cbz w14, done
        0x510005CE,                         # 0x40: sub w14, w14, #1
        enc_asr_x(15, 9, 48),               # 0x44: asr x15, x9, #48
        enc_cmn_x_imm(15, 1),               # 0x48: cmn x15, #1
        enc_bcond(NE, 0x4C, 0xB4),          # 0x4c: b.ne fix_cur_bad
        0xF940012A,                         # 0x50: ldr x10, [x9, #0]
        0xEB0D013F,                         # 0x54: cmp x9, x13
        enc_bcond(EQ, 0x58, 0x7C),          # 0x58: b.eq found
        0xEB09015F,                         # 0x5c: cmp x10, x9
        enc_bcond(EQ, 0x60, 0xA4),          # 0x60: b.eq fix_other
        enc_asr_x(15, 10, 48),              # 0x64: asr x15, x10, #48
        enc_cmn_x_imm(15, 1),               # 0x68: cmn x15, #1
        enc_bcond(NE, 0x6C, 0xA4),          # 0x6c: b.ne fix_other
        0xAA0903EC,                         # 0x70: mov x12, x9
        0xAA0A03E9,                         # 0x74: mov x9, x10
        enc_b(0x78, 0x34),                  # 0x78: b loop
        # found (0x7c):
        enc_asr_x(15, 10, 48),              # 0x7c: asr x15, x10, #48
        enc_cmn_x_imm(15, 1),               # 0x80: cmn x15, #1
        0x9A88014A,                         # 0x84: csel x10, x10, x8, eq (Rd=10, Rn=10, Rm=8, eq)
        0xEB09015F,                         # 0x88: cmp x10, x9
        0x9A8A010A,                         # 0x8c: csel x10, x8, x10, eq (Rd=10, Rn=8, Rm=10, eq)
        0xF900018A,                         # 0x90: str x10, [x12, #0]
        0xF900054C,                         # 0x94: str x12, [x10, #8]
        0xF9000129,                         # 0x98: str x9, [x9, #0]
        0xF9000529,                         # 0x9c: str x9, [x9, #8]
        enc_b(0xA0, 0xBC),                  # 0xa0: b done
        # fix_other (0xa4):
        0xF9000128,                         # 0xa4: str x8, [x9, #0]
        0xF900052C,                         # 0xa8: str x12, [x9, #8]
        0xF9000509,                         # 0xac: str x9, [x8, #8]
        enc_b(0xB0, 0xBC),                  # 0xb0: b done
        # fix_cur_bad (0xb4):
        0xF9000188,                         # 0xb4: str x8, [x12, #0]
        0xF900050C,                         # 0xb8: str x12, [x8, #8]
        # done (0xbc):
        0x52873908,                         # 0xbc: movz w8, #0x39c8
        0x8B080260,                         # 0xc0: add x0, x19, x8
        0x94000000,                         # 0xc4: bl _raw_spin_unlock_bh (RELA)
        0xAA1A03E0,                         # 0xc8: mov x0, x26
        0x2A1F03E1,                         # 0xcc: mov w1, wzr
        0x5280E202,                         # 0xd0: movz w2, #0x710
        0xA8C17BFD,                         # 0xd4: ldp x29, x30, [sp], #16
        0xD50323BF,                         # 0xd8: autiasp
        0xD65F03C0,                         # 0xdc: ret
    ]
    assert len(insns) * 4 == 0xE0
    code = b"".join(struct.pack("<I", w) for w in insns)
    rela_offsets = (stub_base + 0x18, stub_base + 0xC4)
    return code, rela_offsets


def simulate_stub(code: bytes, scenario: str):
    """Exact ARM64 instruction-level emulator for our 56-instruction v2 stub."""
    mem = {}
    ar = 0xFFFF00008D5921A0
    head = ar + 0x39D0
    lock_addr = ar + 0x39C8
    vif = 0xFFFF00008193DDD8
    target = vif + 0x8B0
    other = 0xFFFF000081940000
    POISON1 = 0xDEAD000000000100
    POISON2 = 0xDEAD000000000122

    def set_node(addr, nxt, prv):
        mem[addr] = nxt
        mem[addr + 8] = prv

    if scenario == "empty":
        set_node(head, head, head)
        set_node(target, 0, 0)
    elif scenario == "other_only":
        set_node(head, other, other)
        set_node(other, head, head)
        set_node(target, 0, 0)
    elif scenario == "dup_single":
        set_node(head, target, target)
        set_node(target, head, head)
    elif scenario == "dup_second":
        set_node(head, other, target)
        set_node(other, target, head)
        set_node(target, head, other)
    elif scenario == "self_loop_target":
        set_node(head, target, target)
        set_node(target, target, target)
    elif scenario == "self_loop_other":
        set_node(head, other, other)
        set_node(other, other, other)
        set_node(target, 0, 0)
    elif scenario == "null_next_target":
        # Exact crash observed in ramoops (mac80211 zeroed drv_priv while still linked!)
        set_node(head, target, target)
        set_node(target, 0, 0)
    elif scenario == "poison_next_target":
        set_node(head, target, target)
        set_node(target, POISON1, POISON2)
    elif scenario == "null_head_next":
        set_node(head, 0, 0)
        set_node(target, 0, 0)
    elif scenario == "null_next_other":
        set_node(head, other, other)
        set_node(other, 0, 0)
        set_node(target, 0, 0)

    regs = [0] * 32
    regs[19] = ar
    regs[20] = vif
    regs[21] = 0xCAFEBABE11111111
    regs[22] = 0xCAFEBABE22222222
    regs[23] = 0x8C88
    regs[24] = ar + 0x5920
    regs[30] = 0xDEAD00001992C
    regs[31] = 0xFFFF800090BAB900
    sp_init = regs[31]

    pc = 0
    z_flag = False
    locks = []
    pac_signed = False
    steps = 0

    while steps < 500:
        steps += 1
        w, = struct.unpack_from("<I", code, pc)
        nxt_pc = pc + 4
        if w == 0xD503233F:  # paciasp
            pac_signed = True
        elif w == 0xD50323BF:  # autiasp
            assert pac_signed
            pac_signed = False
        elif w == 0xD65F03C0:  # ret
            assert not pac_signed
            assert regs[31] == sp_init
            break
        elif w == 0xA9BF7BFD:  # stp x29, x30, [sp, #-16]!
            regs[31] -= 16
            mem[regs[31]] = regs[29]
            mem[regs[31] + 8] = regs[30]
        elif w == 0xA8C17BFD:  # ldp x29, x30, [sp], #16
            regs[29] = mem[regs[31]]
            regs[30] = mem[regs[31] + 8]
            regs[31] += 16
        elif pc == 0x18 and w == 0x94000000:
            assert regs[0] == lock_addr
            locks.append("lock")
            for r in range(19):
                regs[r] = 0xBAD0000000000000 | r
        elif pc == 0xC4 and w == 0x94000000:
            assert regs[0] == lock_addr
            locks.append("unlock")
            for r in range(19):
                regs[r] = 0xBAD0000000000000 | r
        elif (w & 0x7F800000) == 0x52800000:  # movz wRd, #imm16
            regs[w & 31] = (w >> 5) & 0xFFFF
        elif (w & 0xFF000000) == 0x91000000:  # add xRd, xRn, #imm12
            regs[w & 31] = (regs[(w >> 5) & 31] + ((w >> 10) & 0xFFF)) & 0xFFFFFFFFFFFFFFFF
        elif (w & 0xFF00001F) == 0xB100001F:  # cmn xRn, #imm12 (adds xzr, xRn, #imm12)
            res = (regs[(w >> 5) & 31] + ((w >> 10) & 0xFFF)) & 0xFFFFFFFFFFFFFFFF
            z_flag = (res == 0)
        elif (w & 0xFF000000) == 0x51000000:  # sub wRd, wRn, #imm12
            regs[w & 31] = (regs[(w >> 5) & 31] - ((w >> 10) & 0xFFF)) & 0xFFFFFFFF
        elif (w & 0xFFE0FC00) == 0x8B000000:  # add xRd, xRn, xRm
            regs[w & 31] = (regs[(w >> 5) & 31] + regs[(w >> 16) & 31]) & 0xFFFFFFFFFFFFFFFF
        elif (w & 0xFFC0FC00) == 0x9340FC00:  # asr xRd, xRn, #immr (sbfm xRd, xRn, #immr, #63)
            shift = (w >> 16) & 63
            val = regs[(w >> 5) & 31]
            if val & (1 << 63):
                val -= (1 << 64)
            regs[w & 31] = (val >> shift) & 0xFFFFFFFFFFFFFFFF
        elif (w & 0xFFE0FFE0) == 0xAA0003E0:  # mov xRd, xRm
            regs[w & 31] = regs[(w >> 16) & 31]
        elif (w & 0xFFE0FFE0) == 0x2A0003E0:  # mov wRd, wRm
            rm = (w >> 16) & 31
            regs[w & 31] = 0 if rm == 31 else (regs[rm] & 0xFFFFFFFF)
        elif (w & 0xFFC00000) == 0xF9400000:  # ldr xRt, [xRn, #imm]
            addr = regs[(w >> 5) & 31] + ((w >> 10) & 0xFFF) * 8
            assert addr >= 0xFFFF000000000000, f"Invalid read addr {addr:#x} at pc={pc:#x}"
            regs[w & 31] = mem[addr]
        elif (w & 0xFFC00000) == 0xF9000000:  # str xRt, [xRn, #imm]
            addr = regs[(w >> 5) & 31] + ((w >> 10) & 0xFFF) * 8
            assert addr >= 0xFFFF000000000000, f"Invalid write addr {addr:#x} at pc={pc:#x}"
            mem[addr] = regs[w & 31]
        elif (w & 0xFFE0FC1F) == 0xEB00001F:  # cmp xRn, xRm
            z_flag = (regs[(w >> 5) & 31] == regs[(w >> 16) & 31])
        elif (w & 0xFF00001E) == 0x54000000:  # b.eq / b.ne
            cond = w & 0xF
            imm = (w >> 5) & 0x7FFFF
            if imm & 0x40000:
                imm -= 0x80000
            if (cond == 0 and z_flag) or (cond == 1 and not z_flag):
                nxt_pc = pc + imm * 4
        elif (w & 0xFF000000) == 0x34000000:  # cbz wRt
            imm = (w >> 5) & 0x7FFFF
            if imm & 0x40000:
                imm -= 0x80000
            if (regs[w & 31] & 0xFFFFFFFF) == 0:
                nxt_pc = pc + imm * 4
        elif (w & 0xFC000000) == 0x14000000:  # b
            imm = w & 0x03FFFFFF
            if imm & 0x02000000:
                imm -= 0x04000000
            nxt_pc = pc + imm * 4
        elif (w & 0xFFE0FC00) == 0x9A800000:  # csel xRd, xRn, xRm, eq
            regs[w & 31] = regs[(w >> 5) & 31] if z_flag else regs[(w >> 16) & 31]
        else:
            raise AssertionError(f"Unhandled instruction at {pc:#x}: {w:08x}")
        pc = nxt_pc

    assert locks == ["lock", "unlock"], f"Lock imbalance: {locks}"
    assert regs[0] == vif + 0x830 and regs[1] == 0 and regs[2] == 0x710 and regs[26] == vif + 0x830
    assert regs[19] == ar and regs[20] == vif
    assert regs[21] == 0xCAFEBABE11111111 and regs[22] == 0xCAFEBABE22222222
    assert regs[23] == 0x8C88 and regs[24] == ar + 0x5920

    if scenario in ("empty", "dup_single", "self_loop_target", "null_next_target", "poison_next_target", "null_head_next"):
        assert mem[head] == head and mem[head + 8] == head, f"{scenario}: head broken"
        if scenario not in ("empty", "null_head_next"):
            assert mem[target] == target and mem[target + 8] == target
    elif scenario in ("other_only", "dup_second", "self_loop_other", "null_next_other"):
        assert mem[head] == other and mem[head + 8] == other, f"{scenario}: head broken"
        assert mem[other] == head and mem[other + 8] == head, f"{scenario}: other broken"
        if scenario == "dup_second":
            assert mem[target] == target and mem[target + 8] == target
    print(f"  [PASS] emulate scenario={scenario:20s} steps={steps:2d} locks={locks}")


def patch_ko(in_path: Path, out_path: Path):
    data = bytearray(in_path.read_bytes())
    e_shoff, = struct.unpack_from("<Q", data, 40)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    secs = [list(struct.unpack_from("<IIQQQQIIQQ", data, e_shoff + i * e_shentsize)) for i in range(e_shnum)]
    shstr = bytes(data[secs[e_shstrndx][4]:secs[e_shstrndx][4] + secs[e_shstrndx][5]])

    def getstr(buf, idx):
        return buf[idx:buf.find(b"\0", idx)].decode("utf-8", "ignore")

    by_name = {getstr(shstr, s[0]): (i, s) for i, s in enumerate(secs)}
    text_idx, text_sec = by_name[".text"]
    rela_idx, rela_sec = by_name[".rela.text"]
    sym_idx, sym_sec = by_name[".symtab"]
    str_idx, str_sec = by_name[".strtab"]
    strbuf = bytes(data[str_sec[4]:str_sec[4] + str_sec[5]])

    sym_lock = sym_unlock = add_if_val = None
    for idx in range(sym_sec[5] // sym_sec[9]):
        st_name, st_info, st_other, st_shndx, st_value, st_size = struct.unpack_from(
            "<IBBHQQ", data, sym_sec[4] + idx * sym_sec[9]
        )
        nm = getstr(strbuf, st_name)
        if nm == "_raw_spin_lock_bh":
            sym_lock = idx
        elif nm == "_raw_spin_unlock_bh":
            sym_unlock = idx
        elif nm == "ath11k_mac_op_add_interface":
            add_if_val = st_value

    assert sym_lock is not None and sym_unlock is not None and add_if_val is not None
    hook_off = add_if_val + 0xEC
    orig_text = bytearray(data[text_sec[4]:text_sec[4] + text_sec[5]])
    orig_insn, = struct.unpack_from("<I", orig_text, hook_off)
    assert orig_insn == 0x9120C29A, f"Unexpected insn at {hook_off:#x}: {orig_insn:#x}"

    orig_rela = bytearray(data[rela_sec[4]:rela_sec[4] + rela_sec[5]])
    for j in range(0, len(orig_rela), 24):
        r_off, _, _ = struct.unpack_from("<QQq", orig_rela, j)
        assert r_off != hook_off, f"Relocation exists at hook_off {hook_off:#x}!"

    stub_base = (len(orig_text) + 15) & ~15
    orig_text.extend(b"\x1f\x20\x03\xd5" * ((stub_base - len(orig_text)) // 4))
    stub_code, (rela_lock_off, rela_unlock_off) = build_stub(stub_base)

    print("Running 10 ARM64 instruction-level emulation tests on v2 stub...")
    for sc in (
        "empty", "other_only", "dup_single", "dup_second",
        "self_loop_target", "self_loop_other",
        "null_next_target", "poison_next_target", "null_head_next", "null_next_other",
    ):
        simulate_stub(stub_code, sc)

    bl_insn = enc_bl(hook_off, stub_base)
    struct.pack_into("<I", orig_text, hook_off, bl_insn)
    new_text = bytes(orig_text) + stub_code

    R_AARCH64_CALL26 = 283
    new_rela = bytes(orig_rela) + struct.pack(
        "<QQqQQq",
        rela_lock_off, (sym_lock << 32) | R_AARCH64_CALL26, 0,
        rela_unlock_off, (sym_unlock << 32) | R_AARCH64_CALL26, 0,
    )

    out = bytearray(data[:e_shoff])
    while len(out) % 16:
        out.append(0)
    new_text_file_off = len(out)
    out.extend(new_text)

    while len(out) % 8:
        out.append(0)
    new_rela_file_off = len(out)
    out.extend(new_rela)

    while len(out) % 8:
        out.append(0)
    new_shoff = len(out)

    secs[text_idx][4] = new_text_file_off
    secs[text_idx][5] = len(new_text)
    secs[rela_idx][4] = new_rela_file_off
    secs[rela_idx][5] = len(new_rela)

    for s in secs:
        out.extend(struct.pack("<IIQQQQIIQQ", *s))
    struct.pack_into("<Q", out, 40, new_shoff)

    out_path.write_bytes(out)
    print(f"Patched ELF (v2) written: {out_path} ({len(out)} bytes)")
    print(f"  hook: .text+{hook_off:#x} (0x9120c29a -> {bl_insn:#010x} = bl .text+{stub_base:#x})")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(f"Usage: python {Path(__file__).name} <input_ath11k.ko> <output_ath11k_fixed.ko>")
        sys.exit(1)
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    dst.parent.mkdir(parents=True, exist_ok=True)
    patch_ko(src, dst)
