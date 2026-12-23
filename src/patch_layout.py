"""RAM layout of the text-engine patch: the one place these addresses live.

Everything sits above the game's heap, which step 6 caps at HEAP_END (the
heap guard). Imported by relocate_script, build_boot_hook, build_patched_rom
and verify_patched_rom.

    0x02300000  EN text bank   (/sou/script_en.bin, loaded on first use)
    0x023A0000  remap table    (/sou/script_remap.bin, loaded on first use)
    0x023C0000  hook code and data (boot_hook.bin, third autoload entry)
    0x023C4800  Hook 8 composition buffer (1 KB)
    0x023D0000  trace buffer   (only in `build_boot_hook.py --trace` builds)
"""
from __future__ import annotations

from typing import NamedTuple

SCRIPT_REGION_BASE = 0x02300000
REMAP_BASE         = 0x023A0000
HOOK_ADDR          = 0x023C0000
TRACE_BASE         = 0x023D0000
HEAP_END           = SCRIPT_REGION_BASE

SCRIPT_MAX_BYTES   = REMAP_BASE - SCRIPT_REGION_BASE    # 640 KB
REMAP_MAX_BYTES    = HOOK_ADDR - REMAP_BASE             # 128 KB

# Shared loader / lookup routine used by Hooks 1-4, and the info block at its
# start: magic, then the two file sizes the hook was assembled for.
XLAT_ADDR          = 0x023C0600
HOOK_INFO_MAGIC    = b"NANAHOOK"
HOOK_INFO_SIZE     = 16


def padded_size(n: int) -> int:
    """File sizes are rounded up to 4 bytes in the ROM and in the hook."""
    return (n + 3) & ~3


def check_sizes(script_size: int, remap_size: int) -> str | None:
    """Return an error message when a file does not fit its RAM region."""
    if padded_size(script_size) > SCRIPT_MAX_BYTES:
        return (f"script_en.bin is {script_size:,} bytes; the text bank holds "
                f"{SCRIPT_MAX_BYTES:,} (0x{SCRIPT_REGION_BASE:08x}..0x{REMAP_BASE:08x})")
    if padded_size(remap_size) > REMAP_MAX_BYTES:
        return (f"script_msg_remap.bin is {remap_size:,} bytes; the remap region holds "
                f"{REMAP_MAX_BYTES:,} (0x{REMAP_BASE:08x}..0x{HOOK_ADDR:08x})")
    return None


class HookSite(NamedTuple):
    """One instruction of the game that is replaced by a branch to a hook."""
    what: str
    site: int           # address of the replaced instruction
    orig_word: int      # the instruction that must be there
    hook: int           # where the hook starts (inside boot_hook.bin)
    link: bool = False  # BL instead of B

    @property
    def branch_word(self) -> int:
        rel = (self.hook - (self.site + 8)) >> 2
        if not -(1 << 23) <= rel < (1 << 23):
            raise ValueError(f"0x{self.hook:08x} is out of branch range of 0x{self.site:08x}")
        return (0xEB000000 if self.link else 0xEA000000) | (rel & 0x00FFFFFF)


# What each hook does is described in build_boot_hook.py.
HOOK_SITES: dict[int, HookSite] = {
    1:  HookSite("Script_Launch[0]",                   0x0203FFE8, 0xE92D4070, HOOK_ADDR),
    2:  HookSite("Translate_Script_To_TileIndices[0]", 0x02029CB4, 0xE92D4FF8, 0x023C0400),
    3:  HookSite("FUN_0202603c[0] (text renderer)",    0x0202603C, 0xE92D4FF0, 0x023C0800),
    4:  HookSite("FUN_02022688[0] (Sevens)",           0x02022688, 0xE92D4008, 0x023C0C00),
    5:  HookSite("name copy loop",                     0x02029DC8, 0xE3A02000, 0x023C0E00),
    6:  HookSite("speaker name tag call",              0x02029B64, 0xEBFFF134, 0x023C0F00, True),
    7:  HookSite("Schedule tab update",                0x020386BC, 0xE0451001, 0x023C1100),
    8:  HookSite("date box update",                    0x02034414, 0xE18010B2, 0x023C1300),
    9:  HookSite("item price",                         0x020356E4, 0xE5C84000, 0x023C15A0),
    10: HookSite("profile page date",                  0x02053178, 0xE1C017B4, 0x023C4C00),
}
