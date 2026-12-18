#!/usr/bin/env python3
"""Offline preview of the Korean text layer (static check, NOT a device test).

usage: preview_text.py FE.amct FE.dat glyphmap.bin out.png "text" ["text" ...]
FE.amct / glyphmap.bin are the patched files (pb3kpatch patch --korean
--keep-work DIR writes them), FE.dat is the game's original.  Each text is
drawn with font 0 (body) and font 1 (titles).  See kosim.render.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kosim  # noqa: E402


def main():
    amct, fedat, gmap, out, *texts = sys.argv[1:]
    lines = [(f, t) for f in (0, 1) for t in texts]
    kosim.render(Path(amct).read_bytes(), Path(fedat).read_bytes(), Path(gmap).read_bytes(),
                 lines, Path(out))
    print("wrote", out)


if __name__ == "__main__":
    main()
