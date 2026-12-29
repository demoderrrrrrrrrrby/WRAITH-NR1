"""Build the 112-program daylight pair using the original host inputs.

Requires 64-bit Python 3.10+, blake3 and Windows SDK DXC 10.0.26100.0.
The baseline builder sky.py, its surface manifest and the SunLock helpers
must share this directory. Only the final pair is published to --out.
"""

from __future__ import annotations

import argparse
import ctypes as ct
import shutil
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path

import sky
import sun_dry
import sun_glass
import sun_indirect
import sun_paint
from sky import require
from sun_indirect import INDEX, PACK

EXPECTED = {
    PACK: "831e8dc47469ef33f24876ee872d10d627ab51813e4d2d15d8450cae59c5a782",
    INDEX: "c4f3817b0b32596f276289a61f272dbe485cc2934e9b75b6855781cc940b22f4",
}


def stage(directory, pair):
    require(set(pair) == set(EXPECTED), "Missing one half of a daylight pair")
    directory.mkdir()
    for name, data in pair.items():
        file = directory / name
        with file.open("xb") as stream:
            stream.write(data)
        require(file.read_bytes() == data, f"Read-back failed for {name}")
    return directory


def build(pack, out, directory):
    if not __debug__:
        raise RuntimeError("Run without -O so all structural checks are enabled")
    pack = pack.resolve(strict=True)
    require(pack.name.lower() == "render.pack", "Supply the original render.pack")
    stock = pack.parent
    require((stock / "render-entries.bin").is_file(), "Missing original render-entries.bin")
    out = out.absolute()
    require(not out.exists() and not out.is_symlink(), "Choose an unused output folder")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temporary:
        work = Path(temporary)
        # sky.build pins both original inputs. Each stage subsequently checks
        # either its incoming digests or an exact read-back of its output.
        base = work / "sky"
        sky.build(pack, base, directory)
        with ExitStack() as stack:
            sdk = sky.SDK(directory, stack)
            original = sun_indirect.read(base, sun_indirect.ORIGINAL)
            cover = stage(work / "cover", sun_indirect.build(sdk, original))
            sun_indirect.verify(sdk, original, sun_indirect.read(cover))

            dry, _ = sun_dry.make(sdk, cover, stock)
            source = stage(work / "dry", dry)
            glass, expected = sun_glass.combine(source, stock, sdk)
            glass_dir = stage(work / "glass", glass)
            require(
                sun_glass.read(glass_dir / PACK, glass_dir / INDEX) == expected,
                "Unexpected windshield bindings or entries",
            )
            paint, expected, _ = sun_paint.make(sdk, glass_dir, stock)
            require(
                (len(expected[0]), len(expected[1])) == (112, 87), "Expected 112 programs and 87 read tables"
            )
            for name, digest in EXPECTED.items():
                require(sky.digest(paint[name]) == digest, f"Unexpected digest for {name}")
            verified = stage(work / "final", paint)
            require(
                sun_glass.read(verified / PACK, verified / INDEX) == expected,
                "Final pack and read tables disagree",
            )
        verified.rename(out)
        print("SunLock verified 112 programs and 87 read tables.")
        for name, digest in EXPECTED.items():
            print(f"{name}  {digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", required=True, type=Path, help="Original render.pack")
    parser.add_argument("--out", required=True, type=Path, help="New output directory")
    parser.add_argument("--sdk", type=Path, help="Windows SDK x64 DXC directory")
    args = parser.parse_args()
    if sys.platform != "win32" or ct.sizeof(ct.c_void_p) != 8:
        parser.error("Run with x64 Python on Windows")
    directory = args.sdk
    if directory is None:
        dxc = shutil.which("dxc.exe")
        if not dxc:
            parser.error("Provide --sdk or put the SDK x64 dxc.exe on PATH")
        directory = Path(dxc).resolve().parent
    build(args.pack, args.out, directory.resolve(strict=True))


if __name__ == "__main__":
    main()
