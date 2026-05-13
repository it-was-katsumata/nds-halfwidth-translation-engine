"""Minimal ARM disassembler for inspecting arm9.bin code windows.

Supports the instruction subset needed to read renderer/table-lookup code:
  - Data processing (ADD/SUB/AND/OR/EOR/MOV/MVN/CMP/CMN/TST/TEQ/BIC/RSB/RSC/ADC/SBC)
    with register or immediate operand
  - LDR/STR (immediate, register, pre/post-index)
  - LDRH/STRH/LDRSB/LDRSH
  - Branch (B/BL)
  - Block LDM/STM
  - BX, BLX (register)
  - MUL/MLA
  - MSR/MRS (partial)

Only enough to read code by eye; not exhaustive.
"""

import struct
import sys
from pathlib import Path

COND = ["EQ","NE","CS","CC","MI","PL","VS","VC","HI","LS","GE","LT","GT","LE","","NV"]
REG = [f"R{i}" for i in range(13)] + ["SP","LR","PC"]

SHIFT_TYPES = ["LSL", "LSR", "ASR", "ROR"]

DP_OP = ["AND","EOR","SUB","RSB","ADD","ADC","SBC","RSC","TST","TEQ","CMP","CMN","ORR","MOV","BIC","MVN"]


def decode_imm12(word: int) -> int:
    rot = (word >> 8) & 0xF
    imm8 = word & 0xFF
    r = 2 * rot
    if r == 0:
        return imm8
    return ((imm8 >> r) | (imm8 << (32 - r))) & 0xFFFFFFFF


def format_shifted_reg(word: int) -> str:
    """Format a register shifted operand from bits [11:0]."""
    rm = word & 0xF
    shift_type = (word >> 5) & 0x3
    is_reg_shift = (word >> 4) & 0x1
    if is_reg_shift:
        rs = (word >> 8) & 0xF
        return f"{REG[rm]}, {SHIFT_TYPES[shift_type]} {REG[rs]}"
    shift_amt = (word >> 7) & 0x1F
    if shift_amt == 0 and shift_type == 0:
        return REG[rm]
    if shift_amt == 0 and shift_type == 3:
        return f"{REG[rm]}, RRX"
    if shift_amt == 0 and shift_type in (1, 2):
        shift_amt = 32
    return f"{REG[rm]}, {SHIFT_TYPES[shift_type]} #{shift_amt}"


def disasm_arm(word: int, addr: int) -> str:
    cond_n = (word >> 28) & 0xF
    cond = COND[cond_n]
    # Branch B/BL
    if (word >> 25) & 0x7 == 0x5:
        link = (word >> 24) & 0x1
        offset = word & 0xFFFFFF
        if offset & 0x800000:
            offset |= 0xFF000000
        offset = struct.unpack("<i", struct.pack("<I", offset))[0]
        target = (addr + 8 + offset * 4) & 0xFFFFFFFF
        mnem = "BL" if link else "B"
        return f"{mnem}{cond} 0x{target:08X}"
    # BX / BLX (register)
    if (word & 0x0FFFFFF0) == 0x012FFF10:
        rm = word & 0xF
        return f"BX{cond} {REG[rm]}"
    if (word & 0x0FFFFFF0) == 0x012FFF30:
        rm = word & 0xF
        return f"BLX{cond} {REG[rm]}"
    # Block data transfer (LDM/STM)
    if (word >> 25) & 0x7 == 0x4:
        p = (word >> 24) & 1
        u = (word >> 23) & 1
        s = (word >> 22) & 1
        w = (word >> 21) & 1
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        mnem = "LDM" if l else "STM"
        # Addressing mode
        if p == 0 and u == 1:
            am = "IA"
        elif p == 1 and u == 1:
            am = "IB"
        elif p == 0 and u == 0:
            am = "DA"
        else:
            am = "DB"
        reg_list = []
        for i in range(16):
            if word & (1 << i):
                reg_list.append(REG[i])
        wb = "!" if w else ""
        s_s = "^" if s else ""
        return f"{mnem}{cond}{am} {REG[rn]}{wb}, {{{','.join(reg_list)}}}{s_s}"
    # LDR/STR (single data transfer)
    if (word >> 26) & 0x3 == 0x1:
        i_bit = (word >> 25) & 1
        p = (word >> 24) & 1
        u = (word >> 23) & 1
        b = (word >> 22) & 1
        w = (word >> 21) & 1
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        mnem = "LDR" if l else "STR"
        size = "B" if b else ""
        sign = "" if u else "-"
        if i_bit == 0:
            imm = word & 0xFFF
            if rn == 15 and p == 1 and w == 0:
                # PC-relative: resolve target
                if u:
                    target = (addr + 8 + imm) & 0xFFFFFFFF
                else:
                    target = (addr + 8 - imm) & 0xFFFFFFFF
                return f"{mnem}{cond}{size} {REG[rd]}, [PC, #{sign}0x{imm:X}]  ; =[0x{target:08X}]"
            if p == 1 and w == 0:
                return f"{mnem}{cond}{size} {REG[rd]}, [{REG[rn]}, #{sign}0x{imm:X}]"
            if p == 1 and w == 1:
                return f"{mnem}{cond}{size} {REG[rd]}, [{REG[rn]}, #{sign}0x{imm:X}]!"
            if p == 0:
                return f"{mnem}{cond}{size} {REG[rd]}, [{REG[rn]}], #{sign}0x{imm:X}"
        else:
            shifted = format_shifted_reg(word)
            return f"{mnem}{cond}{size} {REG[rd]}, [{REG[rn]}, {sign}{shifted}]"
    # Halfword / signed-byte: LDRH/STRH/LDRSB/LDRSH
    if (word & 0x0E000090) == 0x00000090 and ((word >> 25) & 0x7) == 0:
        p = (word >> 24) & 1
        u = (word >> 23) & 1
        i_bit = (word >> 22) & 1
        w = (word >> 21) & 1
        l = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        s = (word >> 6) & 1
        h = (word >> 5) & 1
        if h == 1 and s == 0:
            op_name = "LDRH" if l else "STRH"
        elif h == 0 and s == 1:
            op_name = "LDRSB"
        elif h == 1 and s == 1:
            op_name = "LDRSH"
        else:
            op_name = "?"
        sign = "" if u else "-"
        if i_bit:
            imm = ((word >> 4) & 0xF0) | (word & 0xF)
            if p == 1 and w == 0:
                return f"{op_name}{cond} {REG[rd]}, [{REG[rn]}, #{sign}0x{imm:X}]"
            if p == 1 and w == 1:
                return f"{op_name}{cond} {REG[rd]}, [{REG[rn]}, #{sign}0x{imm:X}]!"
            if p == 0:
                return f"{op_name}{cond} {REG[rd]}, [{REG[rn]}], #{sign}0x{imm:X}"
        else:
            rm = word & 0xF
            if p == 1 and w == 0:
                return f"{op_name}{cond} {REG[rd]}, [{REG[rn]}, {sign}{REG[rm]}]"
            if p == 0:
                return f"{op_name}{cond} {REG[rd]}, [{REG[rn]}], {sign}{REG[rm]}"
    # MUL/MLA
    if (word & 0x0FC000F0) == 0x00000090:
        a = (word >> 21) & 1
        s = (word >> 20) & 1
        rd = (word >> 16) & 0xF
        rn = (word >> 12) & 0xF
        rs = (word >> 8) & 0xF
        rm = word & 0xF
        if a:
            return f"MLA{cond}{'S' if s else ''} {REG[rd]}, {REG[rm]}, {REG[rs]}, {REG[rn]}"
        return f"MUL{cond}{'S' if s else ''} {REG[rd]}, {REG[rm]}, {REG[rs]}"
    # Data processing
    if (word >> 26) & 0x3 == 0x0:
        i_bit = (word >> 25) & 1
        op = (word >> 21) & 0xF
        s = (word >> 20) & 1
        rn = (word >> 16) & 0xF
        rd = (word >> 12) & 0xF
        mnem = DP_OP[op]
        s_suf = "S" if s else ""
        # TST/TEQ/CMP/CMN always set S, skip printing S
        if op in (0x8, 0x9, 0xA, 0xB):
            s_suf = ""
        if i_bit:
            imm = decode_imm12(word)
            op2 = f"#0x{imm:X}"
        else:
            op2 = format_shifted_reg(word)
        # MOV/MVN: no Rn
        if op in (0xD, 0xF):
            return f"{mnem}{cond}{s_suf} {REG[rd]}, {op2}"
        # TST/TEQ/CMP/CMN: no Rd
        if op in (0x8, 0x9, 0xA, 0xB):
            return f"{mnem}{cond} {REG[rn]}, {op2}"
        return f"{mnem}{cond}{s_suf} {REG[rd]}, {REG[rn]}, {op2}"
    return f"?0x{word:08X}"


def disasm_window(arm9: bytes, start_va: int, count: int = 32, load_base: int = 0x02000000) -> None:
    off = start_va - load_base
    for i in range(count):
        va = start_va + i * 4
        o = off + i * 4
        if o < 0 or o + 4 > len(arm9):
            print(f"  0x{va:08X}  [out of bounds]")
            continue
        w = struct.unpack_from("<I", arm9, o)[0]
        mnem = disasm_arm(w, va)
        print(f"  0x{va:08X}  {w:08X}  {mnem}")


def main() -> int:
    arm9 = Path("binaries/arm9.bin").read_bytes()
    if len(sys.argv) < 2:
        print("Usage: disasm_arm.py <VA> [count]")
        return 2
    va = int(sys.argv[1], 0)
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 32
    # Show 4 insns before for context
    start_va = va - 16
    print(f"Disassembly around 0x{va:08X}:")
    disasm_window(arm9, start_va, count + 4)
    return 0


if __name__ == "__main__":
    sys.exit(main())
