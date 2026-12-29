"""Build two optional steady-reflection variants from your own Native 18 pack.

Requires 64-bit Python 3.10+, blake3, and Windows SDK DXC 10.0.26100.0.
The input pack and its companion table index stay read-only. All shader
disassembly and assembly takes place in memory. No installer or game launch.

Design credits
- Bionov, larp-more-better PR 552 (commit 743a079), temporal noise period
  https://github.com/larp-more-better/larp-more-better/pull/552
- Pina Colada and ZakME, Scarlett prior-base, sparse glass stability.
  See also YourDevil54's independent Darner issue 1309.
This is a new DXIL implementation for WRAITH. No original shader is embedded.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes as ct
from hashlib import sha256
from pathlib import Path
import re
import shutil
import struct
import sys
import uuid

from blake3 import blake3


# Expected outputs for this release, including the glass table entry.
# Check before writing so a compiler or input mismatch leaves no candidate.
RELEASE = {
    "render-steady.pack": "c0a7ad0506184b2ce5ce597943a8844eaa94b87d05fd859d2f40fa71bb75a7c3",
    "render-steady-entries.bin": "1e3cb61e54e6ecc444c51d8555cd77a57c7b4726be1bc9eb70bc5908b268ccec"
}

GLASS = 0x34992F2B65A789A5
MASKS = 0xF0C91B4D2578F5BF
# Each triple pins the input DXIL, the binding record and the pack record
# excluding its file offset. No assumption about other programs' offsets.
EXPECTED = {
    GLASS: ("f4244b24e84259d73a478f0549e3826f5aad910cf2e990e69610cc973b35801f",
            "bd2b1aadddb41730b2bd544a76c2a33e276b4ec162c2b0adcc9a54d6f6c4992e",
            "3a43e7367ee612b2dd942b8ac2301de57751fae5e0472b9147d32930d21a2ffc"),
    MASKS: ("cfe7d4429f3a7903eda5043a880138c941dbc6a2485d9e359c66151894417d91",
            "35aa4b24434047b684ea0597d450ad00e8665dfe3d94794f00790ed68d105c64",
            "556780b804b6de295c215418123329988b8a60a32ec184e8900e3cbec5d0e0f7"),
}
GLASS_READ = "adfeab4bbcb45201ceffbedbc6cdd06a3e5b04d5c5286745297a164526d6eb36"
NOISE = ((3223, 3225), (3277, 3279), (3337, 3339),
         (3547, 3549), (3595, 3597), (3657, 3658),
         (3804, 3806), (3852, 3854), (3914, 3915))


def require(condition, description):
    if not condition:
        raise ValueError(description)


def change(text, old, new):
    require(text.count(old) == 1, "Unexpected shader instruction layout")
    return text.replace(old, new)


def fix_noise(text):
    # Apply the low-byte conversion AFTER the existing phase offset. This
    # keeps the phase bounded even after hours of play, with no extra ops.
    require(text.count(" = and i32 %383, 7\n") == 9, "Unexpected frame seed count")
    for x, y in NOISE:
        require(len(re.findall(fr"%{x}\b", text)) == 2, "Shared phase register")
        text = change(text, f"%{x} = and i32 %383, 7\n", f"%{x} = add i32 %383, 4\n")
        text = change(text, f"%{y} = add i32 %{x}, 4\n", f"%{y} = and i32 %{x}, 255\n")
    return text


GLASS_EXTRA_OPS = 4 + 4 * 3  # one shared confidence ramp and weight, then four ops per component


def fix_glass(text):
    # Sparse tiles use the same gather as 5-8 blocks. A signed comparison
    # keeps counts below five out of the high-density path after subtraction.
    require("%609 = add i32 -5, %167\n" in text, "Unexpected glass tile count")
    text = change(text, "%169 = icmp ugt i32 5, %167\n", "%169 = icmp ugt i32 0, %167\n")
    text = change(text, "%620 = icmp ult i32 3, %609\n", "%620 = icmp slt i32 3, %609\n")
    # The original shader already measures how far the reprojected value
    # is from the local mean. %2488 is one through two standard deviations
    # and zero at four. %2504 selects pixels with a fresh sample. The
    # three phis merge the clipped and clipping-disabled history paths.
    for instruction in (
        "%2477 = fsub fast float %2465, %1583",
        "%2488 = call float @dx.op.unary.f32(i32 7, float %2487)",
        "%2504 = select i1 %2503, i1 %507, i1 %2502",
        "%2534 = fmul fast float %2521, %2488",
        *(f"%{2543+i} = phi float [ %{2463+i}, %2541 ], [ %{2538+i}, %2505 ]" for i in range(3)),
    ):
        require(text.count(instruction) == 1, "Unexpected glass history input")
    # Sparse history stays untouched for agreement >= .75. Below .25,
    # use the original clipped estimate with a weight of .25, matching
    # the sampled path's minimum. Ramp both continuously in between.
    # The two hex literals are the exact binary32 values for .73 and .98
    # expressed in LLVM's double syntax. No extra texture reads or branches.
    text = change(text, "%2552 = select i1 %2504, float %2501, float 0x3FEF5C2900000000\n",
                  "%2552 = select i1 %2504, float %2501, float %stable.weight\n")
    anchor = "  %2546 = bitcast i32 %1628 to float"
    extra = (
        "  %stable.ramp = call float @dx.op.tertiary.f32(i32 46, float %2488, float 2.000000e+00, float -5.000000e-01)\n"
        "  %stable.trust = call float @dx.op.unary.f32(i32 7, float %stable.ramp)\n"
        "  %stable.keep = fcmp oeq float %stable.trust, 1.000000e+00\n"
        "  %stable.weight = call float @dx.op.tertiary.f32(i32 46, float %stable.trust, float 0x3FE75C2900000000, float 2.500000e-01)\n"
    )
    for i in range(3):
        # Select the original values explicitly for sampled pixels and
        # high agreement so even a large HDR gap cannot perturb rounding.
        extra += (f"  %stable.delta.{i} = fsub float %{2463+i}, %{2543+i}\n"
                  f"  %stable.mix.{i} = call float @dx.op.tertiary.f32(i32 46, float %stable.delta.{i}, float %stable.trust, float %{2543+i})\n"
                  f"  %stable.sparse.{i} = select i1 %stable.keep, float %{2463+i}, float %stable.mix.{i}\n"
                  f"  %stable.{i} = select i1 %2504, float %{2543+i}, float %stable.sparse.{i}\n")
        start = f"%{2547+2*i} = fsub fast float "
        end = f", %{2546+2*i}\n"
        text = change(text, start + f"%{2543+i}" + end, start + f"%stable.{i}" + end)
    return change(text, anchor, extra + anchor)


P = ct.c_void_p


def call(obj, index, result_type, *argtypes):
    table = ct.cast(obj, ct.POINTER(ct.POINTER(P))).contents
    return ct.WINFUNCTYPE(result_type, P, *argtypes)(table[index])


def checked(code):
    if code:
        raise RuntimeError(f"Windows shader operation failed with HRESULT 0x{code & 0xffffffff:08x}")


def owned(stack):
    obj = P()

    def release():
        if obj.value:
            call(obj, 2, ct.c_ulong)(obj)
    stack.callback(release)
    return obj


def create(stack, dll, clsid, iid):
    obj = owned(stack)
    checked(dll.DxcCreateInstance(uuid.UUID(clsid).bytes_le, uuid.UUID(iid).bytes_le,
                                  ct.byref(obj)))
    return obj


def as_bytes(blob):
    require(blob.value, "DXC returned no blob")
    return ct.string_at(call(blob, 3, P)(blob), call(blob, 4, ct.c_size_t)(blob))


class SDK:
    """Windows SDK dxcapi.h interfaces. Keep the compiler and validator paired."""

    def __init__(self, directory, stack):
        directory = directory.resolve(strict=True)
        self.compiler = ct.WinDLL(str(directory / "dxcompiler.dll"))
        self.validator = ct.WinDLL(str(directory / "dxil.dll"))
        self.utils = create(stack, self.compiler, "6245d6af-66e0-48fd-80b4-4d271796748c",
                            "4605c4cb-2019-492a-ada4-65f20bb7d67f")
        self.dump = create(stack, self.compiler, "73e22d93-e6ce-47f3-b5bf-f0664f39c1b0",
                           "8c210bf3-011f-4422-8d70-6f9acb8db617")
        self.asm = create(stack, self.compiler, "d728db68-f903-4f80-94cd-dccf76ec7151",
                          "091f7a26-1c1f-4948-904b-e6e3a8a771d5")
        self.val = create(stack, self.validator, "8ca3e215-f728-4cf3-8cdd-88af917587a1",
                          "a6e82bd2-1fd7-4826-9811-2857e797f49a")

    def run(self, operation, data):
        with ExitStack() as stack:
            source, result, blob = owned(stack), owned(stack), owned(stack)
            raw = ct.create_string_buffer(data)
            encoding = 65001 if operation == "assemble" else 0
            checked(call(self.utils, 4, ct.c_long, P, ct.c_uint, ct.c_uint, P)(
                self.utils, raw, len(data), encoding, ct.byref(source)))
            if operation == "dump":
                checked(call(self.dump, 5, ct.c_long, P, P)(self.dump, source, ct.byref(blob)))
                return as_bytes(blob).decode("utf8").strip("\0").replace("\r\n", "\n")
            if operation == "assemble":
                checked(call(self.asm, 3, ct.c_long, P, P)(self.asm, source, ct.byref(result)))
            elif operation == "validate":
                checked(call(self.val, 3, ct.c_long, P, ct.c_uint, P)(
                    self.val, source, 0, ct.byref(result)))
            else:
                raise ValueError("Unknown SDK operation")
            status = ct.c_long()
            checked(call(result, 3, ct.c_long, P)(result, ct.byref(status)))
            checked(call(result, 5 if status.value else 4, ct.c_long, P)(result, ct.byref(blob)))
            output = as_bytes(blob)
            if status.value:
                raise ValueError(output.decode(errors="replace")[:640])
            return output

    def transform(self, key, data):
        before = self.run("dump", data)
        edited = (fix_glass if key == GLASS else fix_noise)(before)
        result = self.run("validate", self.run("assemble", edited.encode()))
        require(result[:4] == b"DXBC" and result[4:20] != bytes(16), "Invalid output container")
        require(self.run("validate", result) == result, "Second DXIL validation changed output")
        rebuilt = self.run("dump", result)

        def body(text):
            main = text[text.index("define void @main()"):].split("\n}", 1)[0]
            return [s.split("  ;")[0].strip() for s in main.splitlines()
                    if s.strip() and not s.startswith(";")]

        require(body(edited) == body(rebuilt), "Unexpected DXIL instruction changes")
        require(len(body(rebuilt)) == len(body(before)) + (GLASS_EXTRA_OPS if key == GLASS else 0),
                "Unexpected instruction count")
        return result


PACK = struct.Struct("<8sII")
RECORD = struct.Struct("<QBB2xIQ24xI4x")
ENTRY = struct.Struct("<Q8sBBHI")


def digest(data):
    return sha256(data).hexdigest()


def programs(path, stock):
    result = {}
    size = path.stat().st_size
    with path.open("rb") as inp:
        tag, count, reserved = PACK.unpack(inp.read(PACK.size))
        start = PACK.size + count * RECORD.size
        require(tag == b"HUSTLER2" and reserved == 0 and 2 <= count <= 1000000 and
                start <= size, "Invalid program directory")
        if not stock:
            require(count == len(EXPECTED), "Unexpected program count")
        for i in range(count):
            inp.seek(PACK.size + RECORD.size * i)
            record = inp.read(RECORD.size)
            key, stage, form, length, at, n = RECORD.unpack(record)
            if key not in EXPECTED or (stage, form) != (3, 0):
                continue
            require(key not in result and start <= at and at + n + length <= size and
                    32 <= n <= 4096 and 32 <= length <= 131072, "Invalid program extent")
            inp.seek(at)
            bindings, code = inp.read(n), inp.read(length)
            dxhash, bhash, rhash = EXPECTED[key]
            if stock:
                require(digest(code) == dxhash and digest(record[:16] + record[24:]) == rhash,
                        f"Unsupported stock shader {key:016x}")
            require(digest(bindings) == bhash and bindings[:4] == b"VSH5",
                    f"Unsupported binding data for {key:016x}")
            require(code[:4] == b"DXBC" and blake3(code).digest()[:8] == record[40:48],
                    f"Code fingerprint mismatch for {key:016x}")
            result[key] = (record, bindings, code)
    require(result.keys() == EXPECTED.keys(), "Both stock compute programs are required")
    return result


def table(index, source):
    require(index.stat().st_size <= 64 * 1024 * 1024, "Unexpected table index size")
    data = index.read_bytes()
    tag, count, pairs = PACK.unpack_from(data)
    start = PACK.size + count * ENTRY.size
    require(tag == b"HENTRY01" and start + 2 * pairs == len(data), "Invalid entry index")
    reads = None
    for key, stamp, stage, reserved, n, offset in ENTRY.iter_unpack(data[PACK.size:start]):
        if key not in source or stage != 3:
            continue
        require(key == GLASS and reads is None and stamp == source[key][2][4:12] and
                reserved == 0 and n == 1 and offset < pairs, "Unexpected table entry")
        reads = data[start + 2 * offset:start + 2 * offset + 2]
    require(reads is not None and digest(reads) == GLASS_READ, "Unexpected glass table read")
    return reads


def build(pack, out, directory):
    pack = pack.resolve(strict=True)
    out = out.resolve()
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())),
            "Choose a new or empty output folder")
    source = programs(pack, True)
    reads = table(pack.with_name(pack.stem + "-entries.bin"), source)
    header = bytearray(PACK.pack(b"HUSTLER2", len(source), 0))
    payload = bytearray()
    expected = {}
    with ExitStack() as stack:
        sdk = SDK(directory, stack)
        for key in sorted(source):
            record, bindings, code = source[key]
            result = sdk.transform(key, code)
            offset = PACK.size + len(source) * RECORD.size + len(payload)
            updated = (record[:12] + struct.pack("<IQ", len(result), offset) +
                       record[24:40] + blake3(result).digest()[:8] + record[48:])
            header.extend(updated)
            payload.extend(bindings)
            payload.extend(result)
            expected[key] = (updated, bindings, result)
            print(f"{key:016x}  {len(code)} -> {len(result)} bytes  {digest(result)}")
    index = (PACK.pack(b"HENTRY01", 1, 1) +
             ENTRY.pack(GLASS, expected[GLASS][2][4:12], 3, 0, 1, 0) + reads)
    generated = {"render-steady.pack": bytes(header + payload),
                 "render-steady-entries.bin": index}
    require({name: digest(data) for name, data in generated.items()} == RELEASE,
            "The generated pair differs from the release. Check the SDK version.")
    out.mkdir(parents=True, exist_ok=True)
    for name, data in generated.items():
        with (out / name).open("xb") as f:
            f.write(data)
    actual = programs(out / "render-steady.pack", False)
    require(actual == expected and table(out / "render-steady-entries.bin", actual) == reads,
            "Read-back failed")
    for name, expected_digest in RELEASE.items():
        require(digest((out / name).read_bytes()) == expected_digest, f"Read-back failed for {name}")
        print(f"{name}  {expected_digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", required=True, type=Path, help="Stock render.pack")
    parser.add_argument("--out", required=True, type=Path, help="New or empty output directory")
    parser.add_argument("--sdk", type=Path, help="Windows SDK x64 DXC directory (default from PATH)")
    args = parser.parse_args()
    if sys.platform != "win32" or ct.sizeof(P) != 8:
        parser.error("Run with x64 Python on Windows")
    directory = args.sdk
    if directory is None:
        dxc = shutil.which("dxc.exe")
        if not dxc:
            parser.error("Provide --sdk or put the SDK x64 dxc.exe on PATH")
        directory = Path(dxc).resolve().parent
    build(args.pack, args.out, directory)


if __name__ == "__main__":
    main()

