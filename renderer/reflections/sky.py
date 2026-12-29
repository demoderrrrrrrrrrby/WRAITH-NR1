"""Build the WRAITH NR1 daylight correction pack and table from local Native 18 inputs.

Use x64 Python 3.10+, blake3 and the Windows SDK 10.0.26100.0 x64 DXC tools.
Keep render-entries.bin beside render.pack and surfaces.json beside this script.
The 70-program daylight pair is checked in memory before adding the 16 dry
clearcoat variants. Only the verified 86-program pair is written to disk.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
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
PROBE = "b48d48f8304e5bd3"
EXPECTED = {
    PROBE: (
        "6feeb5e8276326e3b81f8bf094c3d1ba428bdb09b70dfe647f2741753f60f067",
        "f718d8f89014799aa2d76d1787661d2992493214e30da484ab7390dffbb37ed7",
    ),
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
BASE_PACK_SHA256 = "31ac32e58d5ca17edad34e3f7aded05baa2a5d332197d5dd08d3c249d4458d41"
BASE_INDEX_SHA256 = "b62cce61e7282f47dadc6d54f7fe6245d1cde28c845a6a0d973b748ff4f50d0c"
OUTPUT_SHA256 = "71cc8e00b09cee1d78e66fe501147100c5e8562932b07f4cbd07ccca145a1651"
INDEX_SHA256 = "b92def6a836826f69249e908f884cb260e3cd459455385cabae3c8638f1dec3d"
STOCK_PACK_SHA256 = "11435aeefc22bcbea37e1c6df252e5be054a1c23cee9ba43ec189aea2c37c661"
STOCK_INDEX_SHA256 = "f9828cd1c1f7a7cf63039cefb5f3e55ac7c0854b009cedf9ff591c3468c077fe"
FROM_US = 6
SKY1 = 0x534B5931
# SPRB and SBND carry daylight times roof coverage when enabled and zero
# otherwise. SKY1 continues to supply the baseline response independently.
SPRB = 0x53505242
SBND = 0x53424E44
MISS = "06bb6e728c7c99bf"
GLASS = "b7953a05b189dfc1"

# Per-pass SSA identifiers for the constant register and the RGB results,
# local light, transmission and environment at the composition point.
SITES = {
    # Screen-probe miss, before tint, Fresnel, hit weighting, depth and RGB9E5 packing.
    PROBE: (
        6,
        (6714, 6716, 6717),
        (6708, 6712, 6713),
        (6710, 6711, 6709),
        (2443, 6715, 2442),
    ),
    "06bb6e728c7c99bf": (
        6,
        (4232, 4233, 4234),
        (4226, 4227, 4228),
        (4231, 4230, 4229),
        (1005, 1006, 1007),
    ),
    "b7953a05b189dfc1": (
        4,
        (5121, 5126, 5131),
        (5108, 5125, 5130),
        (5120, 5123, 5128),
        (1933, 5124, 5129),
    ),
    "40bc5fd052acfdf4": (
        17,
        (7407, 7409, 7411),
        (7397, 7399, 7400),
        (7403, 7402, 7401),
        (3190, 7408, 7410),
    ),
    "f8f712930c606707": (
        17,
        (7489, 7491, 7493),
        (7478, 7480, 7481),
        (7484, 7483, 7482),
        (3239, 7490, 7492),
    ),
    "294e7cdd91ebd1f1": (
        17,
        (7491, 7493, 7495),
        (7480, 7482, 7483),
        (7486, 7485, 7484),
        (3241, 7492, 7494),
    ),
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
    lane = 3 if key == PROBE else 0
    if key == PROBE:
        # The first three lanes are live. Never replace a slot in the source table.
        require(re.findall(r"extractvalue %dx.types.CBufRet.i32 %6, (\d+)", ir) == ["1", "2", "0"],
                "Unexpected screen-probe root constants")
        require(ir.count("cbufferLoadLegacy.i32(i32 59, %dx.types.Handle %5, i32 1)") == 1,
                "Repeated screen-probe constant row")
    require(f"extractvalue %dx.types.CBufRet.i32 %{row}, {lane}" not in ir, "Word already in use")
    for result, a, b, c in zip(rgb, transmission, environment, local):
        signature = (
            f"%{result} = call float @dx.op.tertiary.f32(i32 46, float %{a}, float %{b}, float %{c})"
        )
        require(ir.count(signature) == 1, "Unexpected composition inputs")
    if key == MISS:
        require(
            f"%34 = extractvalue %dx.types.CBufRet.i32 %{row}, 2" in ir, "Unexpected miss classifier"
        )
    if key == GLASS:
        # Keep masked lanes on their original local-only path.
        selected = (5122, 5127, 5132)
        for output, total, base in zip(selected, rgb, local):
            require(
                f"%{output} = select i1 %5119, float %{total}, float %{base}" in ir,
                "Unexpected alpha lane selection",
            )
        rgb = selected
    pos = ir.index("\n", ir.index(f"  %{rgb[-1]} = "))
    pre, post = ir[:pos], ir[pos:]
    block = pre[pre.index(f"  %{rgb[0]} = ") :]
    require(not re.search(r"\bbr |^; <label>", block, re.M), "RGB spans control-flow blocks")
    for channel in rgb:
        require(len(re.findall(rf"%{channel}\b", pre)) == 1, "Unexpected early use")
    lines = []

    def emit(name, expression):
        lines.append(f"  %sky.{name} = {expression}")

    emit("bits", f"extractvalue %dx.types.CBufRet.i32 %{row}, {lane}")
    emit("view", "bitcast i32 %sky.bits to float")
    if key == MISS:
        emit("solid.or.alpha", "icmp ult i32 %34, 2")
        emit("weight", "select i1 %sky.solid.or.alpha, float %sky.view, float 0.000000e+00")
    strength = "weight" if key == MISS else "view"
    local_peak = "local"
    for tag, (r, g, b) in (("total", rgb), (local_peak, local)):
        emit(tag + ".rg", f"call float @dx.op.binary.f32(i32 35, float %{r}, float %{g})")
        emit(tag, f"call float @dx.op.binary.f32(i32 35, float %sky.{tag}.rg, float %{b})")

    # The material constants for ray misses come in opaque, alpha, water
    # order. Only class 1 and the dedicated alpha probe get the new shoulder.
    # For P>K: g = 2*K/P - (K/P)^2. g(K)=1 and g'(K)=0. This never
    # divides by a dark pixel or subtracts two near-equal bright values.
    # A single gain preserves the RGB ratios of the transmitted component.
    # The independent SBND constant can limit excess transmitted light on opaque misses.
    if key != GLASS:
        emit("margin", "fmul float %sky.local, 3.000000e+00")
        emit("knee", "call float @dx.op.binary.f32(i32 35, float %sky.margin, float 5.000000e-01)")
        emit("difference", "fsub float %sky.total, %sky.knee")
        emit("extra", "call float @dx.op.binary.f32(i32 35, float %sky.difference, float 0.000000e+00)")
        emit(
            "denom",
            "call float @dx.op.tertiary.f32(i32 46, float 5.000000e-01, float %sky.extra, float %sky.knee)",
        )
        emit("gain", "fdiv float %sky.knee, %sky.denom")
    if key == MISS or key == GLASS:
        emit("glass.margin", "fmul float %sky.local, 2.000000e+00")
        emit(
            "glass.knee",
            "call float @dx.op.binary.f32(i32 35, float %sky.glass.margin, float 3.125000e-02)",
        )
        emit(
            "glass.denom",
            "call float @dx.op.binary.f32(i32 35, float %sky.total, float %sky.glass.knee)",
        )
        emit("glass.ratio", "fdiv float %sky.glass.knee, %sky.glass.denom")
        emit("glass.factor", "fsub float 2.000000e+00, %sky.glass.ratio")
        emit("glass.gain", "fmul float %sky.glass.factor, %sky.glass.ratio")
        emit("glass.above", "fcmp ogt float %sky.total, %sky.glass.knee")
    if key == MISS:
        emit("alpha", "icmp eq i32 %34, 1")
        emit("selected", "select i1 %sky.alpha, float %sky.glass.gain, float %sky.gain")
    gain = "selected" if key == MISS else ("glass.gain" if key == GLASS else "gain")
    emit("inverse", f"fsub float 1.000000e+00, %sky.{strength}")
    emit(
        "mix",
        f"call float @dx.op.tertiary.f32(i32 46, float %sky.{strength}, float %sky.{gain}, float %sky.inverse)",
    )
    # A linear interpolation leaks at least (1-w)*environment regardless of
    # brightness. Limit only the transmitted excess under partial cover.
    # For x=max(P/K-1,0)/2, upper gain=1/(1+w*w*x).
    # Both curves agree at w=0, w=1 and x=0. Preserve the original for
    # x*w<=1. The cap never divides by zero (K >= 0.5).
    coeff = "mix"
    if key != GLASS:
        control = "view"
        if key != PROBE:
            # The existing b0.y row load includes one free component at
            # w (opaque miss) or z (opaque deferred variants).
            lane2 = 3 if key == MISS else 2
            handle = 5 if key == MISS else 16
            require(ir.count(f"cbufferLoadLegacy.i32(i32 59, %dx.types.Handle %{handle}, i32 1)") == 1,
                    "Repeated or absent opaque root constant row")
            require(f"extractvalue %dx.types.CBufRet.i32 %{row}, {lane2}" not in ir, "Opaque word already in use")
            emit("bound.bits", f"extractvalue %dx.types.CBufRet.i32 %{row}, {lane2}")
            emit("bound.view", "bitcast i32 %sky.bound.bits to float")
            control = "bound.view"
        emit("w2", f"fmul float %sky.{control}, %sky.{control}")
        emit("scale", "fmul float %sky.w2, 5.000000e-01")
        emit("bound.denom", "call float @dx.op.tertiary.f32(i32 46, float %sky.scale, float %sky.extra, float %sky.knee)")
        emit("bound.gain", "fdiv float %sky.knee, %sky.bound.denom")
        emit("covered", "call float @dx.op.binary.f32(i32 36, float %sky.bound.gain, float %sky.mix)")
        coeff = "covered"
        if key != PROBE:
            emit("bound.on", "fcmp ogt float %sky.bound.view, 0.000000e+00")
            gate = "bound.on"
            if key == MISS:
                emit("opaque", "icmp eq i32 %34, 0")
                emit("bounded.miss", "and i1 %sky.opaque, %sky.bound.on")
                gate = "bounded.miss"
            emit("controlled", f"select i1 %sky.{gate}, float %sky.covered, float %sky.mix")
            coeff = "controlled"
    emit("active", f"fcmp ogt float %sky.{strength}, 0.000000e+00")
    if key != GLASS:
        emit("above", "fcmp ogt float %sky.extra, 0.000000e+00")
    if key == MISS:
        emit("selected.above", "select i1 %sky.alpha, i1 %sky.glass.above, i1 %sky.above")
    if key == GLASS:
        emit("selected.above", "and i1 %5119, %sky.glass.above")
    above = "selected.above" if key in (MISS, GLASS) else "above"
    emit("apply", f"and i1 %sky.active, %sky.{above}")

    # Explicit selects keep bypass results bit-identical.
    for i, (total, base) in enumerate(zip(rgb, local)):
        emit(f"delta{i}", f"fsub float %{total}, %{base}")
        emit(
            f"lit{i}",
            f"call float @dx.op.tertiary.f32(i32 46, float %sky.{coeff}, "
            f"float %sky.delta{i}, float %{base})",
        )
        emit(f"rgb{i}", f"select i1 %sky.apply, float %sky.lit{i}, float %{total}")
        post, n = re.subn(rf"%{total}\b", f"%sky.rgb{i}", post)
        require(
            n == (3 if key == GLASS else 2 if key == MISS and i == 0 else 1), "Unexpected RGB use count"
        )
    return pre + "\n" + "\n".join(lines) + post, register * 4 + lane


# The in-memory DXC interface follows WRAITH's steady.py.
P = ct.c_void_p


def call(obj, index, result_type, *argtypes):
    table = ct.cast(obj, ct.POINTER(ct.POINTER(P))).contents
    return ct.WINFUNCTYPE(result_type, P, *argtypes)(table[index])


def checked(code):
    if code:
        raise RuntimeError(f"Windows shader operation failed with HRESULT 0x{code & 0xFFFFFFFF:08x}")


def owned(stack):
    obj = P()

    def release():
        if obj.value:
            call(obj, 2, ct.c_ulong)(obj)

    stack.callback(release)
    return obj


def create(stack, dll, clsid, iid):
    obj = owned(stack)
    checked(dll.DxcCreateInstance(uuid.UUID(clsid).bytes_le, uuid.UUID(iid).bytes_le, ct.byref(obj)))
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
        self.utils = create(
            stack,
            self.compiler,
            "6245d6af-66e0-48fd-80b4-4d271796748c",
            "4605c4cb-2019-492a-ada4-65f20bb7d67f",
        )
        self.dump = create(
            stack,
            self.compiler,
            "73e22d93-e6ce-47f3-b5bf-f0664f39c1b0",
            "8c210bf3-011f-4422-8d70-6f9acb8db617",
        )
        self.asm = create(
            stack,
            self.compiler,
            "d728db68-f903-4f80-94cd-dccf76ec7151",
            "091f7a26-1c1f-4948-904b-e6e3a8a771d5",
        )
        self.val = create(
            stack,
            self.validator,
            "8ca3e215-f728-4cf3-8cdd-88af917587a1",
            "a6e82bd2-1fd7-4826-9811-2857e797f49a",
        )

    def run(self, operation, data):
        with ExitStack() as stack:
            source, result, blob = owned(stack), owned(stack), owned(stack)
            raw = ct.create_string_buffer(data)
            encoding = 65001 if operation == "assemble" else 0
            checked(
                call(self.utils, 4, ct.c_long, P, ct.c_uint, ct.c_uint, P)(
                    self.utils, raw, len(data), encoding, ct.byref(source)
                )
            )
            if operation == "dump":
                checked(call(self.dump, 5, ct.c_long, P, P)(self.dump, source, ct.byref(blob)))
                return as_bytes(blob).decode("utf8").strip("\0").replace("\r\n", "\n")
            if operation == "assemble":
                checked(call(self.asm, 3, ct.c_long, P, P)(self.asm, source, ct.byref(result)))
            elif operation == "validate":
                checked(
                    call(self.val, 3, ct.c_long, P, ct.c_uint, P)(self.val, source, 0, ct.byref(result))
                )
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
            operations = (
                r"call .*@dx\.op\.(?:createHandle|annotateHandle|cbufferLoad|"
                r"bufferLoad|rawBuffer|texture|sample|wave|barrier|atomic|bufferStore|gather)"
            )
            return [
                re.sub(r"%\d+", "%v", line.split("  ;")[0])
                for line in text.splitlines()
                if re.search(operations, line) or line.lstrip().startswith("br ")
            ]

        require(trace(before) == trace(rebuilt), "Resource or control flow changed")
        require(len(re.findall(r"%sky\.rgb[0-2] =", rebuilt)) == 3, "Missing RGB edits")
        return result, slot


PACK = struct.Struct("<8sII")
RECORD = struct.Struct("<QBB2xIQ24xI4x")
ENTRY = struct.Struct("<Q8sBBHI")


def spec_path(ir, stage):
    # Each material variant loads diffuse lighting once, then selects a pair
    # of specular inputs twice, once for each lobe. Absolute register numbers
    # differ across permutations. Check control and data paths before editing.
    defs = dict(re.findall(r"^  %(\d+) = (.+)$", ir, re.M))
    matches = []
    for merge in re.finditer(r"(?:^  %\d+ = phi float .*\n){6}", ir, re.M):
        parts = re.findall(
            r"^  %(\d+) = phi float \[ %(\d+), %\d+ \], \[ %(\d+), %\d+ \]", merge.group(), re.M
        )
        if len(parts) != 6:
            continue
        i = int(parts[0][0])
        offsets = [j - i for j in range(i - 115, i) if "sampleLevel.f32" in defs.get(str(j), "")]
        if offsets not in ([-106, -93, -86, -40, -33], [-107, -94, -87, -41, -34]):
            continue
        # The second sample blend uses FMA for specular and mul for diffuse.
        spec = [key for key, first, second in parts if "@dx.op.tertiary.f32(i32 46" in defs[second]]
        diffuse = [key for key, first, second in parts if defs[second].startswith("fmul fast float ")]
        assert len(spec) == len(diffuse) == 3
        app = i + offsets[0]
        assert "rawBufferLoad.f32" in defs[str(app + 6)] and "i8 3, i32 4)" in defs[str(app + 6)]
        for j in (0, 1):
            assert defs[str(app + 7 + j)] == f"extractvalue %dx.types.ResRet.f32 %{app + 6}, {j}"
        exposure = str(app + 8)
        assert len(re.findall(rf"fmul fast float %{exposure}, ", ir[merge.end() :])) == 6
        matches.append((spec, merge.end(), exposure))
    assert len(matches) == 1, matches
    row = "3" if stage == 2 else "6"
    assert "cbufferLoadLegacy.i32" in defs[row] and "Handle %2, i32 " in defs[row]
    if stage == 2:
        assert "i32 3)" in defs[row]
    else:
        assert defs["5"] == "add i32 3, %4" and "i32 %5)" in defs[row] and defs["4"].endswith(" %3, 0")
    assert not re.search(rf"extractvalue %dx.types.CBufRet.i32 %{row}, 0", ir)
    return (*matches[0], row)


def trace(ir):
    return [
        re.sub(r"%\d+", "%v", s.split("  ;")[0])
        for s in ir.splitlines()
        if re.search(
            r"call .*@dx.op.(?:createHandle|annotateHandle|cbufferLoad|bufferLoad|rawBuffer|texture|sample|wave|barrier|atomic|bufferStore|gather|storeOutput)",
            s,
        )
        or s.lstrip().startswith("br ")
    ]


def correct_eye(ir, stage):
    spec, at, exposure, row = spec_path(ir, stage)
    pre, post = ir[:at], ir[at:]
    # Use a single scale for all three components of environment lighting.
    # Post-exposure p<=1/64 unchanged. Above, delta = p - 1/64, roll off
    # toward 1/16 with unit slope at the knee. No changes to direct lighting.
    x, y, z = spec
    extra = f"""  %eye.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %eye.day = bitcast i32 %eye.bits to float
  %eye.xy = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %eye.rgb = call float @dx.op.binary.f32(i32 35, float %eye.xy, float %{z})
  %eye.peak = fmul float %eye.rgb, %{exposure}
  %eye.p = call float @dx.op.binary.f32(i32 35, float %eye.peak, float 1.562500e-02)
  %eye.d = fsub float %eye.p, 1.562500e-02
  %eye.a = call float @dx.op.tertiary.f32(i32 46, float %eye.d, float 6.250000e-02, float 7.32421875e-04)
  %eye.b = fadd float %eye.d, 4.687500e-02
  %eye.c = fmul float %eye.b, %eye.p
  %eye.gain = fdiv float %eye.a, %eye.c
  %eye.orig = fsub float 1.000000e+00, %eye.day
  %eye.scale = call float @dx.op.tertiary.f32(i32 46, float %eye.day, float %eye.gain, float %eye.orig)
  %eye.enabled = fcmp ogt float %eye.day, 0.000000e+00
  %eye.high = fcmp ogt float %eye.peak, 1.562500e-02
  %eye.apply = and i1 %eye.enabled, %eye.high
"""
    for i, k in enumerate(spec):
        extra += f"  %eye.lobe{i} = fmul float %{k}, %eye.scale\n  %eye.out{i} = select i1 %eye.apply, float %eye.lobe{i}, float %{k}\n"
        post, n = re.subn(rf"%{k}\b", f"%eye.out{i}", post)
        assert n == 3, (k, n)
    return pre + extra + post, spec


def load_exposure(ir, start):
    # Move the final, unconditional output-exposure read to where the
    # reflected component is still separate. No extra texture/buffer access.
    pat = (
        r"(?m)^  %(\d+) = and i32 %(\d+), 12\n"
        r"  %(\d+) = add i32 4, %\1\n"
        r"  %(\d+) = call %dx.types.ResRet.f32 @dx.op.rawBufferLoad.f32\(i32 139, %dx.types.Handle %(\d+), i32 %\3, i32 undef, i8 1, i32 4\).*\n"
        r"  %(\d+) = extractvalue %dx.types.ResRet.f32 %\4, 0\n"
    )
    match = list(re.finditer(pat, ir))[-1]
    lo, mask, offset, read, handle, hi = map(int, match.groups())
    assert mask < start and handle < start and start < lo and hi == lo + 3
    assert len(re.findall(rf"fmul fast float %{hi}, ", ir[match.end() :])) == 4
    assert ir.find("call void @dx.op.storeOutput.f32") > match.end()

    # Keep LLVM's unnamed values (including basic blocks) consecutive.
    def renumber(m):
        n = int(m.group(2))
        if lo <= n <= hi:
            n = start + 1 + n - lo
        elif start < n < lo:
            n += 4
        return m.group(1) + str(n)

    at = ir.index("\n", ir.index(f"\n  %{start} = ") + 1) + 1
    assert at < match.start()

    def remap(t):
        return re.sub(r"(%|; <label>:)(\d+)\b", renumber, t)

    return remap(ir[:at] + match.group()), remap(ir[at : match.start()] + ir[match.end() :]), start + 4


def correct_glass(ir, stage, m):
    defs = {int(k): v.split("  ;")[0] for k, v in re.findall(r"^  %(\d+) = (.+)$", ir, re.M)}
    assert "cbufferLoadLegacy.i32" in defs[3] and defs[3].endswith("i32 4)")
    assert defs[4] == f"extractvalue %dx.types.CBufRet.i32 %3, {2 if stage == 0 else 1}"
    [r] = [k for k, v in defs.items() if v == "add i32 3, %4"]
    row = r + 1
    assert defs[row].endswith(f"@dx.op.cbufferLoadLegacy.i32(i32 59, %dx.types.Handle %2, i32 %{r})")
    assert f"extractvalue %dx.types.CBufRet.i32 %{row}, 0" not in ir
    assert "@dx.op.sampleLevel.f32" in defs[m["sample"]]
    for a, b, c, k in zip(m["incoming"], m["fresnel"], m["direct"], m["mad"]):
        assert defs[k] == f"call float @dx.op.tertiary.f32(i32 46, float %{a}, float %{b}, float %{c})"
    # In one permutation the compiler scheduled the green multiplication
    # before resolving blue. Delay this independent multiply within its block.
    last = max(m["mad"])
    early = [
        n
        for n in range(min(m["mad"]) + 1, last + 1)
        if any(re.search(rf"%{k}\b", defs[n]) for k in m["mad"])
    ]
    if early:
        [k] = early
        assert defs[k].startswith(f"fmul fast float %{m['mad'][1]}, ")
        assert not any(re.search(rf"%{k}\b", defs[j]) for j in range(k + 1, last + 1))
        lines = ir.splitlines(True)
        i = next(i for i, line in enumerate(lines) if line.startswith(f"  %{k} = "))
        assert all(lines[i + j - k].startswith(f"  %{j} = ") for j in range(k, last + 1))
        lines.insert(i + last - k, lines.pop(i))

        def move(v):
            return last if v == k else v - 1 if k < v <= last else v

        ir = re.sub(r"%(\d+)\b", lambda z: "%" + str(move(int(z[1]))), "".join(lines))
        m = {
            **m,
            **{name: list(map(move, m[name])) for name in ["incoming", "fresnel", "direct", "mad"]},
        }
    pre, post, ex = load_exposure(ir, max(m["mad"]))
    # Shoulder the incident lighting, leaving angular reflectance, tint,
    # visibility, local lights, refraction and RT1 transmission untouched.
    # p <= 1/4 maps to itself. Higher p maps to 1/4 + d/(1+d), d=p-1/4.
    # The existing renderer supplies indoor * daylight in [0,1].
    x, y, z = m["incoming"]
    extra = f"""  %pane.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %pane.day = bitcast i32 %pane.bits to float
  %pane.xy = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %pane.rgb = call float @dx.op.binary.f32(i32 35, float %pane.xy, float %{z})
  %pane.peak = fmul float %pane.rgb, %{ex}
  %pane.p = call float @dx.op.binary.f32(i32 35, float %pane.peak, float 2.500000e-01)
  %pane.d = fsub float %pane.p, 2.500000e-01
  %pane.a = call float @dx.op.tertiary.f32(i32 46, float %pane.d, float 1.250000e+00, float 2.500000e-01)
  %pane.b = fadd float %pane.d, 1.000000e+00
  %pane.c = fmul float %pane.b, %pane.p
  %pane.gain = fdiv float %pane.a, %pane.c
  %pane.orig = fsub float 1.000000e+00, %pane.day
  %pane.scale = call float @dx.op.tertiary.f32(i32 46, float %pane.day, float %pane.gain, float %pane.orig)
  %pane.enabled = fcmp ogt float %pane.day, 0.000000e+00
  %pane.high = fcmp ogt float %pane.peak, 2.500000e-01
  %pane.apply = and i1 %pane.enabled, %pane.high
"""
    for i, (a, b, c, k) in enumerate(zip(m["incoming"], m["fresnel"], m["direct"], m["mad"])):
        extra += f"""  %pane.in{i} = fmul float %{a}, %pane.scale
  %pane.lit{i} = call float @dx.op.tertiary.f32(i32 46, float %pane.in{i}, float %{b}, float %{c})
  %pane.out{i} = select i1 %pane.apply, float %pane.lit{i}, float %{k}
"""
        post, n = re.subn(rf"%{k}\b", f"%pane.out{i}", post)
        assert n == 1
    return pre + extra + post, row


def validate(ir, run):
    a, b = trace(ir), trace(run)

    def raw(x):
        return "rawBufferLoad.f32" in x

    assert [x for x in a if not raw(x)] == [x for x in b if not raw(x)]
    assert Counter(a) == Counter(b)
    assert run.count(" = select i1 %pane.apply,") == 3
    assert run.count("call void @dx.op.storeOutput.f32(") == 8
    # Follow RT1 dependencies (transmission and coverage) to ensure the
    # added response changes only the incident-light branch in RT0.
    defs = dict(re.findall(r"^  %([\w.]+) = (.+)$", run, re.M))
    for target in (0, 1):
        pending = re.findall(
            rf"call void @dx.op.storeOutput.f32\(i32 5, i32 {target}, .*?float %([\w.]+)\)", run
        )
        assert len(pending) == 4
        seen = set()
        while pending:
            k = pending.pop()
            if k in seen:
                continue
            seen.add(k)
            pending += re.findall(r"%([\w.]+)", defs.get(k, ""))
        assert {k for k in seen if k.startswith("pane.out")} == (
            {"pane.out0", "pane.out1", "pane.out2"} if target == 0 else set()
        )


def digest(data):
    return sha256(data).hexdigest()


def read_pack(path, surfaces):
    found = {}
    size = path.stat().st_size
    with path.open("rb") as source:
        # Verify the complete stock pack without loading it into memory at once.
        stream_hash = sha256()
        while chunk := source.read(4 * 1024 * 1024):
            stream_hash.update(chunk)
        require(stream_hash.hexdigest() == STOCK_PACK_SHA256, "Unsupported stock render pack")
        source.seek(0)
        tag, count, reserved = PACK.unpack(source.read(PACK.size))
        start = PACK.size + count * RECORD.size
        require(
            tag == b"HUSTLER2" and reserved == 0 and 5 <= count <= 1_000_000 and start <= size,
            "Invalid program directory",
        )
        for i in range(count):
            source.seek(PACK.size + RECORD.size * i)
            record = source.read(RECORD.size)
            key, stage, form, length, offset, n = RECORD.unpack(record)
            name = f"{key:016x}"
            ref = name + str(stage)
            if ref not in surfaces and (name not in EXPECTED or (stage, form) != (3, 0)):
                continue
            require(
                ref not in found
                and form == 0
                and start <= offset
                and offset + n + length <= size
                and 32 <= n <= 4096
                and 32 <= length <= 4 * 1024 * 1024,
                "Invalid program extent",
            )
            source.seek(offset)
            bindings, code = source.read(n), source.read(length)
            if ref in surfaces:
                require(
                    digest(record + bindings + code) == surfaces[ref]["sha256"],
                    f"Unsupported surface program {ref}",
                )
            else:
                require(
                    (digest(code), digest(record + bindings)) == EXPECTED[name],
                    f"Unsupported compute program {name}",
                )
            require(
                bindings[:4] == b"VSH5"
                and code[:4] == b"DXBC"
                and blake3(code).digest()[:8] == record[40:48],
                "Invalid program record",
            )
            found[ref] = record, bindings, code
    require(set(found) == set(surfaces) | {k + "3" for k in EXPECTED}, "Incomplete program set")
    return found


def check_index(path, stock):
    require(path.stat().st_size <= 64 * 1024 * 1024, "Unexpected table index size")
    data = path.read_bytes()
    require(digest(data) == STOCK_INDEX_SHA256, "Unsupported stock entry index")
    tag, count, pairs = PACK.unpack_from(data)
    start = PACK.size + count * ENTRY.size
    require(tag == b"HENTRY01" and start + 2 * pairs == len(data), "Invalid table index")
    reads = {}
    for key, tag, stage, _, n, offset in ENTRY.iter_unpack(data[PACK.size : start]):
        require(offset + n <= pairs, "Invalid table extent")
        require(stage != 3 or f"{key:016x}" not in EXPECTED or f"{key:016x}" == PROBE, "Unexpected indexed table reads")

        ref = f"{key:016x}{stage}"
        if ref in stock and tag == stock[ref][2][4:12]:
            require(n and ref not in reads, "Duplicate or empty surface table")
            reads[ref] = data[start + 2 * offset : start + 2 * (offset + n)]
    require(len(reads) == 73 and reads.get(PROBE + "3") == bytes.fromhex("27 00 2f 00 0c 10"),
            "Missing index reads or unexpected screen-probe table")
    return reads


def bind(bindings, slot, control=SKY1):
    """Assign a free b0 word within the existing root signature."""
    (n,) = struct.unpack_from("<I", bindings, 12)
    end = 16 + 16 * n
    rows = list(struct.iter_unpack("<4I", bindings[16:end]))
    slots = {row[0] for row in rows}
    require(slots and slot not in slots and slot < max(slots), "Unavailable constant slot")
    require(control in (SKY1, SPRB, SBND), "Unknown binding")
    rows.append((slot, 0, FROM_US + control, 0))
    body = (
        bindings[:12]
        + struct.pack("<I", n + 1)
        + b"".join(struct.pack("<4I", *row) for row in sorted(rows))
        + bindings[end:-32]
    )
    return body + blake3(body).digest()


def restore_coat(ir, spec):
    """Undo only our named operations for comparison with the original program."""
    text = re.sub(r"^  %coat\..*\n", "", ir, flags=re.M)
    for i, vertex in enumerate(spec):
        text = text.replace(f"%coat.out{i}", f"%{vertex}")
    return text


def program_body(ir):
    contents = ir[ir.index("define void"):].split("\n}")
    require(len(contents) == 2, "Expected a single shader function")
    return "\n".join(line.split("  ;")[0].rstrip() for line in contents[0].splitlines() if line.strip())


def correct_coat(ir, stage):
    """Limit the exposed indirect specular lobe before adding direct light."""
    defs = dict(re.findall(r"^  %(\d+) = (.+)$", ir, re.M))
    merge = list(re.finditer(r"(?:^  %\d+ = phi float .*\n){6}", ir, re.M))[-1]
    pre, post = ir[:merge.end()], ir[merge.end():]
    parts = re.findall(r"^  %(\d+) = phi float \[ %(\d+), %\d+ \], \[ %\d+, %\d+ \]", merge[0], re.M)
    require(len(parts) == 6, "Missing clearcoat indirect RGB merge")
    # Channels are shuffled. Classify them by producer and use count.
    spec, diffuse = [], []
    for vertex, pred in parts:
        uses = len(re.findall(rf"%{vertex}\b", post))
        if "tertiary.f32(i32 46" in defs[pred] and uses == 1:
            spec.append(vertex)
        elif defs[pred].startswith("fmul fast float") and uses == 2:
            diffuse.append(vertex)
        else:
            raise ValueError("Unexpected clearcoat channel")
    require(len(spec) == len(diffuse) == 3, "Expected two RGB triples")

    row = "3" if stage == 2 else "6"
    assert "cbufferLoadLegacy.i32" in defs[row] and "Handle %2, i32 " in defs[row]
    if stage == 2:
        assert "i32 3)" in defs[row]
    else:
        assert defs["5"] == "add i32 3, %4" and "i32 %5)" in defs[row] and defs["4"].endswith(" %3, 0")
    assert f"extractvalue %dx.types.CBufRet.i32 %{row}, 0" not in ir
    assert "coat." not in ir

    first_merge = int(parts[0][0])
    samples = [int(k) for k, v in defs.items() if "sampleLevel.f32" in v and int(k) < first_merge][-7:]
    pair = [
        k for k, v in defs.items()
        if "rawBufferLoad.f32" in v and "i8 3, i32 4)" in v and int(k) < first_merge
    ][-1]
    exp = next(k for k, v in defs.items() if v == f"extractvalue %dx.types.ResRet.f32 %{pair}, 1")
    assert post.count(f"fmul fast float %{exp}, ") == 6
    assert [first_merge - v for v in samples] in (
        [210, 206, 199, 174, 167, 141, 134],
        [238, 234, 205, 197, 190, 165, 158],
        [213, 209, 180, 172, 165, 140, 133],
    )

    def binding(sample):
        annotated = defs[re.search(r"i32 62, %dx.types.Handle %(\d+)", defs[str(sample)])[1]]
        source = defs[re.search(r"i32 216, %dx.types.Handle %(\d+)", annotated)[1]]
        return int(re.search(r"ResBind \{ i32 (\d+), i32 \d+, i32 2, i8 0", source)[1])

    lut, lut2, dif, first, second, a, b = map(binding, samples)
    assert lut == lut2 and first + 1 == second and (first, second) == (a, b)
    assert len({lut, dif, first, second}) == 4
    for channel in spec:
        accumulator = re.findall(rf"^  %\d+ = fadd fast float %{channel}, %(\d+)$", post, re.M)
        require(len(accumulator) == 1 and int(accumulator[0]) < samples[0], "Missing direct light")

    # Keep the original RGB ratios. Above 1/32, the peak tends smoothly to
    # 3/32. SBND weights the adjustment once by the daylight under cover.
    x, y, z = spec
    extra = f"""  %coat.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %coat.w = bitcast i32 %coat.bits to float
  %coat.xy = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %coat.xyz = call float @dx.op.binary.f32(i32 35, float %coat.xy, float %{z})
  %coat.peak = fmul float %coat.xyz, %{exp}
  %coat.p = call float @dx.op.binary.f32(i32 35, float %coat.peak, float 3.125000e-02)
  %coat.d = fsub float %coat.p, 3.125000e-02
  %coat.a = call float @dx.op.tertiary.f32(i32 46, float %coat.d, float 9.375000e-02, float 1.953125e-03)
  %coat.b = fadd float %coat.d, 6.250000e-02
  %coat.c = fmul float %coat.b, %coat.p
  %coat.gain = fdiv float %coat.a, %coat.c
  %coat.uncovered = fsub float 1.000000e+00, %coat.w
  %coat.mix = call float @dx.op.tertiary.f32(i32 46, float %coat.w, float %coat.gain, float %coat.uncovered)
  %coat.enabled = fcmp ogt float %coat.w, 0.000000e+00
  %coat.high = fcmp ogt float %coat.peak, 3.125000e-02
  %coat.apply = and i1 %coat.enabled, %coat.high
"""
    for i, vertex in enumerate(spec):
        extra += f"  %coat.s{i} = fmul float %{vertex}, %coat.mix\n"
        extra += f"  %coat.out{i} = select i1 %coat.apply, float %coat.s{i}, float %{vertex}\n"
        post, n = re.subn(rf"%{vertex}\b", f"%coat.out{i}", post)
        require(n == 1, "Expected one use of each specular input")
    edited = pre + extra + post
    require(restore_coat(edited, spec) == ir, "Clearcoat changed unrelated instructions")
    return edited, spec


def pack_pair(programs, reads):
    """Emit the pack and table in the same fixed-width key and stage order."""
    header = bytearray(PACK.pack(b"HUSTLER2", len(programs), 0))
    payload, entries, pairs = bytearray(), bytearray(), bytearray()
    for ref, (record, metadata, shader) in sorted(programs.items()):
        if ref in reads:
            table = reads[ref]
            entries += ENTRY.pack(
                int(ref[:16], 16), shader[4:12], int(ref[16]), 0, len(table) // 2, len(pairs) // 2
            )
            pairs += table
        offset = PACK.size + len(programs) * RECORD.size + len(payload)
        header += (
            record[:12]
            + struct.pack("<IQ", len(shader), offset)
            + record[24:40]
            + blake3(shader).digest()[:8]
            + struct.pack("<II", len(metadata), 0)
        )
        payload += metadata + shader
    index = PACK.pack(b"HENTRY01", len(entries) // ENTRY.size, len(pairs) // 2) + entries + pairs
    return header + payload, index


def build(pack, out, directory):
    pack = pack.resolve(strict=True)
    out = out.resolve()
    require(
        not out.exists() or (out.is_dir() and not any(out.iterdir())),
        "Choose a new or empty output folder",
    )
    if not __debug__:
        raise RuntimeError("Run without -O so all structural checks are enabled")
    surfaces = json.loads(Path(__file__).with_name("surfaces.json").read_text(encoding="ascii"))
    coat = {ref for ref, item in surfaces.items() if "coat_reads" in item}
    require(
        len(surfaces) == 80 and len(coat) == 16 and sum("sample" in v for v in surfaces.values()) == 48,
        "Unexpected surface manifest",
    )
    stock = read_pack(pack, surfaces)
    reads = check_index(pack.with_name(pack.stem + "-entries.bin"), stock)
    programs = {}
    for ref in coat:
        require(
            len(reads.get(ref, b"")) == 2 * surfaces[ref]["coat_reads"],
            f"Unexpected clearcoat table for {ref}",
        )
    with ExitStack() as stack:
        sdk = SDK(directory, stack)
        for ref in sorted(stock.keys() - coat):
            record, bindings, code = stock[ref]
            key, stage = ref[:16], int(ref[16])
            if stage == 3:
                shader, slot = sdk.transform(key, code)
                if key == PROBE:
                    require(slot == 7, "Wrong screen-probe lane")
                    n = struct.unpack_from("<I", bindings, 12)[0]
                    require([row[0] for row in struct.iter_unpack("<4I", bindings[16:16+n*16])] == [4,5,6,10],
                            "Unexpected screen-probe bindings")
            else:
                require(stage in (0, 2), "Unexpected material stage")
                slot = 12
                (count,) = struct.unpack_from("<I", bindings, 12)
                inputs = list(struct.iter_unpack("<4I", bindings[16 : 16 + 16 * count]))
                before = sdk.run("dump", code)
                surface = surfaces[ref]
                if "sample" in surface:
                    require((17 + (stage == 0), 0, 272, 0) in inputs, "Missing pane offset")
                    edited, _ = correct_glass(before, stage, surface)
                else:
                    slots = [8, 9, 15, 16] if stage == 2 else [8, 9, 15, 16, 17]
                    require(
                        [r[0] for r in inputs] == slots and inputs[2 + (stage == 0)][2] == 272,
                        "Unexpected eye offsets",
                    )
                    edited, _ = correct_eye(before, stage)
                shader = sdk.run("validate", sdk.run("assemble", edited.encode()))
                require(
                    shader[:4] == b"DXBC"
                    and shader[4:20] != bytes(16)
                    and sdk.run("validate", shader) == shader,
                    "Surface validation failed",
                )
                after = sdk.run("dump", shader)
                if "sample" in surface:
                    validate(before, after)
                else:
                    require(
                        trace(before) == trace(after)
                        and len(re.findall(r"eye\.out[0-2] =", after)) == 3,
                        "Unexpected eye program operations",
                    )
            metadata = bind(bindings, slot, SPRB if key == PROBE else SKY1)
            if stage == 3 and key not in (GLASS, PROBE):
                require(slot == 4, "Wrong baseline source slot")
                n, = struct.unpack_from("<I", bindings, 12)
                active = [r[0] for r in struct.iter_unpack("<4I",bindings[16:16+n*16])]
                require(active == ([5,6,8,11] if key == MISS else [5,7]), "Unexpected opaque inputs")
                metadata = bind(metadata, 7 if key == MISS else 6, SBND)
            programs[ref] = record, metadata, shader

        base, table = pack_pair(programs, reads)
        require(
            len(programs) == 70 and digest(base) == BASE_PACK_SHA256 and digest(table) == BASE_INDEX_SHA256,
            "Daylight pack or table differs from the verified intermediate",
        )
        del base, table
        for ref in sorted(coat):
            record, bindings, code = stock[ref]
            stage = int(ref[16])
            require(stage in (0, 2), "Unexpected clearcoat stage")
            (count,) = struct.unpack_from("<I", bindings, 12)
            rows = list(struct.iter_unpack("<4I", bindings[16 : 16 + 16 * count]))
            slots = [8, 9, 15, 16] if stage == 2 else [8, 9, 15, 16, 17]
            require(
                [r[0] for r in rows] == slots and rows[2 + (stage == 0)][2] == 272,
                "Unexpected clearcoat offsets",
            )
            before = sdk.run("dump", code)
            edited, spec = correct_coat(before, stage)
            shader = sdk.run("validate", sdk.run("assemble", edited.encode()))
            require(
                digest(shader) == surfaces[ref]["output_sha256"]
                and shader[:4] == b"DXBC"
                and shader[4:20] != bytes(16)
                and sdk.run("validate", shader) == shader,
                f"Clearcoat validation failed for {ref}",
            )
            after = sdk.run("dump", shader)
            require(
                after.count("= select i1 %coat.apply,") == 3
                and program_body(restore_coat(after, spec)) == program_body(before),
                "Unexpected clearcoat program operations",
            )
            programs[ref] = record, bind(bindings, 12, SBND), shader

    require(len(programs) == 86, "Incomplete corrected program set")
    result, index = pack_pair(programs, reads)
    require(
        digest(result) == OUTPUT_SHA256 and digest(index) == INDEX_SHA256,
        "Output differs from verified render pack or table index",
    )
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("render-corrected.pack", result), ("render-corrected-entries.bin", index)):
        dest = out / name
        with dest.open("xb") as stream:
            stream.write(data)
        require(dest.read_bytes() == data, "Read-back failed")
        print(f"{dest.name}  {digest(data)}")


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
