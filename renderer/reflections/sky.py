"""Build the SKY1 daylight fallback shaders for a compatible WRAITH renderer.

Run on Windows with x64 Python 3.10+, blake3 and Windows SDK DXC 10.0.26100.0.
Use the original Native 18 render.pack with render-entries.bin beside it.
All disassembly and assembly takes place in memory. This script writes only
the optional render-corrected.pack in a new or empty output directory.

The renderer supplies SKY1 as a finite daylight times indoor weight from 0
to 1. Local light is preserved. Only the transmitted environment above a
brightness threshold is attenuated, using one gain for all three channels.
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


# Original shader SHA-256, followed by SHA-256 of its directory record
# and binding metadata (including its offset in the supported input pack).
EXPECTED = {
    "06bb6e728c7c99bf": (
        "c38238c103f4de9f8892c6bb8f89c1d9ee57ece80e099216514558638f0529d0",
        "3f13925ed3eecc92539f10e2d79c031fe97d9c5dae7575e3ea87bd29ae8b189a",
    ),
    "294e7cdd91ebd1f1": (
        "a6b690438345c4651a0c6aefe248fe6dcd8a3d5260ebfabeb6e90219b06be205",
        "595df874632cb9056c3e3474ab171eb39de961cc5d0a4f277dd7fb251101be41",
    ),
    "40bc5fd052acfdf4": (
        "001c3de9d3f6b1e3b12db075e0c3bd56beee937550b063cf01358fc2276d0a02",
        "3121512e67534800d3f2922265ad48a882b1054fb4826af691b0106a55d523c9",
    ),
    "b7953a05b189dfc1": (
        "41e782ec811519fcdba34c53f0021ba20f0c92a75a07169fe330e89bc9835bf6",
        "f2c3853c779c89c57ba9f6d299de6d4d6308b831df2430e445e2bb1855e01d4d",
    ),
    "f8f712930c606707": (
        "03494604d9d263dbaff1293bb1c6b21da9392d07dad69a8c78655460e9325b97",
        "76659a2be604774e2b1b36561db8cd418d3c5796bb9d73c7afcc5d7b0470fbc4",
    ),
}
OUTPUT_SHA256 = "78bc21938f0b59264a85121bd1def5505370f81f7feb4d376c766d465f828694"
FROM_US = 6
SKY1 = 0x534B5931
MISS = "06bb6e728c7c99bf"
GLASS = "b7953a05b189dfc1"

# Per-pass SSA identifiers for the constant register and the RGB results,
# local light, transmission and environment at the composition point.
SITES = {
    "06bb6e728c7c99bf": (6, (4232, 4233, 4234), (4226, 4227, 4228),
                         (4231, 4230, 4229), (1005, 1006, 1007)),
    "b7953a05b189dfc1": (4, (5121, 5126, 5131), (5108, 5125, 5130),
                         (5120, 5123, 5128), (1933, 5124, 5129)),
    "40bc5fd052acfdf4": (17, (7407, 7409, 7411), (7397, 7399, 7400),
                         (7403, 7402, 7401), (3190, 7408, 7410)),
    "f8f712930c606707": (17, (7489, 7491, 7493), (7478, 7480, 7481),
                         (7484, 7483, 7482), (3239, 7490, 7492)),
    "294e7cdd91ebd1f1": (17, (7491, 7493, 7495), (7480, 7482, 7483),
                         (7486, 7485, 7484), (3241, 7492, 7494)),
}


def require(condition, description):
    if not condition:
        raise ValueError(description)


def modify(key, ir):
    """Insert a shared scalar gain after all local and environment reads."""
    row, rgb, local, transmission, environment = SITES[key]
    register = 2 if key == GLASS else 1
    load = rf"^  %{row} = .*cbufferLoadLegacy\.i32\(i32 59, %dx.types.Handle %\d+, i32 {register}\)"
    require(re.search(load, ir, re.M), "Unexpected constant register")
    require(f"extractvalue %dx.types.CBufRet.i32 %{row}, 0" not in ir, "Word already in use")
    for result, a, b, c in zip(rgb, transmission, environment, local):
        signature = (f"%{result} = call float @dx.op.tertiary.f32(i32 46, "
                     f"float %{a}, float %{b}, float %{c})")
        require(ir.count(signature) == 1, "Unexpected composition inputs")
    if key == MISS:
        require(f"%34 = extractvalue %dx.types.CBufRet.i32 %{row}, 2" in ir,
                "Unexpected miss classifier")
    if key == GLASS:
        # Keep masked lanes on their original local-only path.
        selected = (5122, 5127, 5132)
        for output, total, base in zip(selected, rgb, local):
            require(f"%{output} = select i1 %5119, float %{total}, float %{base}" in ir,
                    "Unexpected alpha lane selection")
        rgb = selected
    pos = ir.index("\n", ir.index(f"  %{rgb[-1]} = "))
    pre, post = ir[:pos], ir[pos:]
    block = pre[pre.index(f"  %{rgb[0]} = "):]
    require(not re.search(r"\bbr |^; <label>", block, re.M), "RGB spans control-flow blocks")
    for channel in rgb:
        require(len(re.findall(rf"%{channel}\b", pre)) == 1, "Unexpected early use")
    lines = []

    def emit(name, expression):
        lines.append(f"  %sky.{name} = {expression}")

    emit("bits", f"extractvalue %dx.types.CBufRet.i32 %{row}, 0")
    emit("view", "bitcast i32 %sky.bits to float")
    if key == MISS:
        emit("solid.or.alpha", "icmp ult i32 %34, 2")
        emit("weight", "select i1 %sky.solid.or.alpha, float %sky.view, float 0.000000e+00")
    strength = "weight" if key == MISS else "view"
    local_peak = "local"
    for tag, (r, g, b) in (("total", rgb), (local_peak, local)):
        emit(tag + ".rg", f"call float @dx.op.binary.f32(i32 35, float %{r}, float %{g})")
        emit(tag, f"call float @dx.op.binary.f32(i32 35, float %sky.{tag}.rg, float %{b})")

    # knee = max(3 * peak(local), 0.5)
    # gain = knee / (knee + 0.5 * max(peak(total) - knee, 0))
    # Evaluate the gain directly to preserve precision near FP16's high end.
    emit("margin", f"fmul float %sky.{local_peak}, 3.000000e+00")
    emit("knee", "call float @dx.op.binary.f32(i32 35, float %sky.margin, float 5.000000e-01)")
    emit("difference", "fsub float %sky.total, %sky.knee")
    emit("extra", "call float @dx.op.binary.f32(i32 35, float %sky.difference, float 0.000000e+00)")
    emit("denom", "call float @dx.op.tertiary.f32(i32 46, float 5.000000e-01, "
                  "float %sky.extra, float %sky.knee)")
    emit("gain", "fdiv float %sky.knee, %sky.denom")
    emit("inverse", f"fsub float 1.000000e+00, %sky.{strength}")
    emit("mix", f"call float @dx.op.tertiary.f32(i32 46, float %sky.{strength}, "
                "float %sky.gain, float %sky.inverse)")
    emit("active", f"fcmp ogt float %sky.{strength}, 0.000000e+00")
    emit("above", "fcmp ogt float %sky.extra, 0.000000e+00")
    emit("apply", "and i1 %sky.active, %sky.above")

    # Explicit selects keep bypass results bit-identical.
    for i, (total, base) in enumerate(zip(rgb, local)):
        emit(f"delta{i}", f"fsub float %{total}, %{base}")
        emit(f"lit{i}", f"call float @dx.op.tertiary.f32(i32 46, float %sky.mix, "
                        f"float %sky.delta{i}, float %{base})")
        emit(f"rgb{i}", f"select i1 %sky.apply, float %sky.lit{i}, float %{total}")
        post, n = re.subn(rf"%{total}\b", f"%sky.rgb{i}", post)
        require(n == (3 if key == GLASS else 2 if key == MISS and i == 0 else 1),
                "Unexpected RGB use count")
    return pre + "\n" + "\n".join(lines) + post, register * 4


# The in-memory DXC interface follows WRAITH's steady.py.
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

    def transform(self, key, code):
        before = self.run("dump", code)
        edited, slot = modify(key, before)
        result = self.run("validate", self.run("assemble", edited.encode()))
        require(result[:4] == b"DXBC" and result[4:20] != bytes(16), "Invalid DXIL")
        require(self.run("validate", result) == result, "DXIL failed repeat validation")
        rebuilt = self.run("dump", result)

        def trace(text):
            operations = (r"call .*@dx\.op\.(?:createHandle|annotateHandle|cbufferLoad|"
                          r"bufferLoad|rawBuffer|texture|sample|wave|barrier|atomic|bufferStore|gather)")
            return [re.sub(r"%\d+", "%v", line.split("  ;")[0]) for line in text.splitlines()
                    if re.search(operations, line) or line.lstrip().startswith("br ")]

        require(trace(before) == trace(rebuilt), "Resource or control flow changed")
        require(len(re.findall(r"%sky\.rgb[0-2] =", rebuilt)) == 3, "Missing RGB edits")
        return result, slot


PACK = struct.Struct("<8sII")
RECORD = struct.Struct("<QBB2xIQ24xI4x")
ENTRY = struct.Struct("<Q8sBBHI")


def digest(data):
    return sha256(data).hexdigest()


def read_pack(path):
    found = {}
    size = path.stat().st_size
    with path.open("rb") as source:
        tag, count, reserved = PACK.unpack(source.read(PACK.size))
        start = PACK.size + count * RECORD.size
        require(tag == b"HUSTLER2" and reserved == 0 and 5 <= count <= 1_000_000
                and start <= size, "Invalid program directory")
        for i in range(count):
            source.seek(PACK.size + RECORD.size * i)
            record = source.read(RECORD.size)
            key, stage, form, length, offset, n = RECORD.unpack(record)
            name = f"{key:016x}"
            if name not in EXPECTED or (stage, form) != (3, 0):
                continue
            require(name not in found and start <= offset and offset + n + length <= size
                    and 32 <= n <= 4096 and 32 <= length <= 131072, "Invalid program extent")
            source.seek(offset)
            bindings, code = source.read(n), source.read(length)
            require((digest(code), digest(record + bindings)) == EXPECTED[name],
                    f"Unsupported input program {name}")
            require(bindings[:4] == b"VSH5" and code[:4] == b"DXBC"
                    and blake3(code).digest()[:8] == record[40:48], "Invalid program record")
            found[name] = record, bindings, code
    require(found.keys() == EXPECTED.keys(), "All five stock compute programs are required")
    return found


def check_index(path):
    require(path.stat().st_size <= 64 * 1024 * 1024, "Unexpected table index size")
    data = path.read_bytes()
    tag, count, pairs = PACK.unpack_from(data)
    start = PACK.size + count * ENTRY.size
    require(tag == b"HENTRY01" and start + 2 * pairs == len(data), "Invalid table index")
    for key, _, stage, _, n, offset in ENTRY.iter_unpack(data[PACK.size:start]):
        require(offset + n <= pairs, "Invalid table extent")
        require(stage != 3 or f"{key:016x}" not in EXPECTED, "Unexpected indexed table reads")


def bind(bindings, slot):
    """Assign an unused b0 word without growing the renderer's root signature."""
    n, = struct.unpack_from("<I", bindings, 12)
    end = 16 + 16 * n
    rows = list(struct.iter_unpack("<4I", bindings[16:end]))
    slots = {row[0] for row in rows}
    require(slots and slot not in slots and slot < max(slots), "SKY1 slot unavailable")
    rows.append((slot, 0, FROM_US + SKY1, 0))
    body = (bindings[:12] + struct.pack("<I", n + 1)
            + b"".join(struct.pack("<4I", *row) for row in sorted(rows)) + bindings[end:-32])
    return body + blake3(body).digest()


def build(pack, out, directory):
    pack = pack.resolve(strict=True)
    out = out.resolve()
    require(not out.exists() or (out.is_dir() and not any(out.iterdir())),
            "Choose a new or empty output folder")
    stock = read_pack(pack)
    check_index(pack.with_name(pack.stem + "-entries.bin"))
    header = bytearray(PACK.pack(b"HUSTLER2", len(stock), 0))
    payload = bytearray()
    with ExitStack() as stack:
        sdk = SDK(directory, stack)
        for key in sorted(stock):
            record, bindings, code = stock[key]
            shader, slot = sdk.transform(key, code)
            metadata = bind(bindings, slot)
            offset = PACK.size + len(stock) * RECORD.size + len(payload)
            header += (record[:12] + struct.pack("<IQ", len(shader), offset) + record[24:40]
                       + blake3(shader).digest()[:8] + struct.pack("<II", len(metadata), 0))
            payload += metadata + shader
    result = header + payload
    require(digest(result) == OUTPUT_SHA256, "Output differs from the verified SKY1 build")
    out.mkdir(parents=True, exist_ok=True)
    dest = out / "render-corrected.pack"
    with dest.open("xb") as stream:
        stream.write(result)
    require(dest.read_bytes() == result, "Read-back failed")
    print(f"{dest.name}  {OUTPUT_SHA256}")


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

