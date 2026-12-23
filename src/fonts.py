"""Find the Windows fonts step 7 draws with, on any system.

The label art was laid out and approved with the font files hashed below.
Another version still builds, but the glyphs may differ by a pixel, so
find_font() prints a warning. Set NANA_FONT_DIR to use your own copies (the
fonts are not redistributable, so they are not in the repository).
"""
from __future__ import annotations

import hashlib
import os
import sys
from functools import lru_cache
from pathlib import Path

# file name -> (other names for the same font, SHA-256 of the approved file)
FONTS = {
    "arial.ttf":    (("Arial.ttf",),
                     "edfbd22a3d088fc2f5d7c79b8c9c732df6dc878a60f0a80be0f92a3c7a634404"),
    "arialbd.ttf":  (("Arial Bold.ttf", "Arial_Bold.ttf"),
                     "4d59199834e7439c67ea4949407639961060b21b173833f566eb60ac6fd8f5af"),
    "arialnb.ttf":  (("Arial Narrow Bold.ttf",),
                     "6c4a4b643461def5411e0217b74a625dcf2fb681252ef5da1db0af4eae80aa7e"),
    "verdanab.ttf": (("Verdana Bold.ttf", "Verdana_Bold.ttf"),
                     "f3245f5f38f61bd1ceefb0f1338a5b88a21e6220832c2f43a38bbc7e1547c36f"),
    "verdanaz.ttf": (("Verdana Bold Italic.ttf", "Verdana_Bold_Italic.ttf"),
                     "d71f81c83ec63eaa32d36d5df7be1d9e71d3ea9150f47cebda2924923cbbf18a"),
    "seguisym.ttf": (("Segoe UI Symbol.ttf",),      # only for ★ (the career jobs)
                     "a4a35dcc62cd30e1a6c97b695ecef83e59d2b149e3af834f6a49f11851d56b37"),
}


def font_dirs() -> list[Path]:
    dirs = [os.environ.get("NANA_FONT_DIR"),
            os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")]
    if os.environ.get("LOCALAPPDATA"):
        dirs.append(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft/Windows/Fonts"))
    dirs += ["/System/Library/Fonts/Supplemental", "/Library/Fonts",
             os.path.expanduser("~/Library/Fonts"),
             "/usr/share/fonts/truetype/msttcorefonts", "/usr/share/fonts/msttcorefonts",
             os.path.expanduser("~/.local/share/fonts"), os.path.expanduser("~/.fonts")]
    return [Path(d) for d in dirs if d]


@lru_cache(maxsize=None)
def find_font(name: str) -> str:
    """Path of a FONTS entry (names are matched without regard to case)."""
    aliases, sha = FONTS[name]
    wanted = {name.lower(), *(a.lower() for a in aliases)}
    for d in font_dirs():
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if p.name.lower() in wanted:
                if hashlib.sha256(p.read_bytes()).hexdigest() != sha:
                    print(f"WARNING: {p} is not the version the labels were approved with; "
                          f"check the rendered text", file=sys.stderr)
                return str(p)
    raise FileNotFoundError(
        f"font {name} (or {', '.join(aliases)}) not found; put it in a folder and "
        f"set NANA_FONT_DIR to that folder")
