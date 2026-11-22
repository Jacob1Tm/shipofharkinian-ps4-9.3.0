#!/usr/bin/env python3
"""Inject the pixel-art achievement icons into soh.o2r (run #34, via B).

Reads the 19 pre-converted RGBA PNGs from assets/icon_achievements/ and adds
them to a copy of the official soh.o2r as entries
textures/icon_achievements/<name>.png. The modified archive replaces
release-pc/soh.o2r in place, so package.sh picks it up unchanged.

Idempotent: any pre-existing textures/icon_achievements/* entries are
stripped before the new ones are added, so running it twice (or on an
already-injected archive) produces the same result.

Validation (stdlib only — no Pillow on the runner): each PNG must have the
PNG signature and an IHDR with width 64, height 64, bit depth 8 and colour
type 6 (RGBA), plus at least one IDAT chunk. The art itself (background
already transparent, 64x64, <=8 colours) is validated at conversion time
by hidden_files/convert-icons-run34.py before the PNGs are committed; this
script only guards against a missing or malformed file reaching the build.

Usage (from the repo root, after scripts/fetch-soh-o2r.sh):
    python3 scripts/inject-icons-soh-o2r.py [--soh-o2r PATH] [--icons-dir DIR]

Exit code non-zero on any validation failure, so the workflow fails loudly
instead of shipping a .pkg with missing icons.
"""
import argparse
import hashlib
import os
import struct
import sys
import tempfile
import zipfile

ICON_PREFIX = "textures/icon_achievements/"


def validate_png(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 8 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: not a PNG file")
    if len(data) < 33 or data[12:16] != b"IHDR":
        raise ValueError(f"{path}: missing IHDR")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    if (width, height) != (64, 64):
        raise ValueError(f"{path}: size {width}x{height}, expected 64x64")
    if bit_depth != 8 or color_type != 6:
        raise ValueError(
            f"{path}: bit depth {bit_depth} / colour type {color_type}, expected 8 / 6 (RGBA)")
    if b"IDAT" not in data:
        raise ValueError(f"{path}: no IDAT chunk")
    return width, height


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--soh-o2r", default=os.path.join(here, "release-pc", "soh.o2r"))
    ap.add_argument("--icons-dir", default=os.path.join(here, "assets", "icon_achievements"))
    args = ap.parse_args()

    pngs = sorted(f for f in os.listdir(args.icons_dir) if f.lower().endswith(".png"))
    if not pngs:
        print(f"ERROR: no PNGs in {args.icons_dir}", file=sys.stderr)
        return 1
    for name in pngs:
        validate_png(os.path.join(args.icons_dir, name))
    print(f"== {len(pngs)} icon PNGs validated (64x64 RGBA)")

    if not os.path.isfile(args.soh_o2r):
        print(f"ERROR: soh.o2r not found: {args.soh_o2r}", file=sys.stderr)
        return 1

    with zipfile.ZipFile(args.soh_o2r, "r") as zin:
        original = zin.infolist()
        kept = [info for info in original if not info.filename.startswith(ICON_PREFIX)]
        removed = len(original) - len(kept)
        payloads = {info.filename: zin.read(info.filename) for info in kept}

    tmp_fd, tmp_path = tempfile.mkstemp(prefix="soh-icons-", suffix=".o2r",
                                        dir=os.path.dirname(args.soh_o2r))
    try:
        with os.fdopen(tmp_fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in kept:
                zout.writestr(info, payloads[info.filename])
            for name in pngs:
                with open(os.path.join(args.icons_dir, name), "rb") as f:
                    zout.writestr(ICON_PREFIX + name, f.read(), compress_type=zipfile.ZIP_DEFLATED)
        os.replace(tmp_path, args.soh_o2r)
    except Exception:
        os.unlink(tmp_path)
        raise

    with zipfile.ZipFile(args.soh_o2r, "r") as zcheck:
        names = zcheck.namelist()
        injected = [n for n in names if n.startswith(ICON_PREFIX)]
        assert len(injected) == len(pngs), f"expected {len(pngs)} injected, found {len(injected)}"
        bad = zcheck.testzip()
        assert bad is None, f"corrupt entry in injected archive: {bad}"
    sha = hashlib.sha256(open(args.soh_o2r, "rb").read()).hexdigest()
    print(f"== soh.o2r: {len(original)} entries in, {removed} old icon entries stripped, "
          f"{len(pngs)} injected, {len(names)} total, {os.path.getsize(args.soh_o2r)} bytes")
    print(f"== sha256: {sha}")
    print("== soh.o2r ready with achievement icons")
    return 0


if __name__ == "__main__":
    sys.exit(main())
