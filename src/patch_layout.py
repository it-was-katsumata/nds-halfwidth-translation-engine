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
