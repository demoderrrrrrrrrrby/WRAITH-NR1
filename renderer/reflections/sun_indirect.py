"""Adjust reflection response on 84 variants and validate the two preserved variants."""

import hashlib
import json
import re
import struct
from collections import Counter
from pathlib import Path

import sky
from blake3 import blake3

LAB = Path(__file__).resolve().parent
PACK, INDEX = "render-corrected.pack", "render-corrected-entries.bin"
ORIGINAL = {
    PACK: "71CC8E00B09CEE1D78E66FE501147100C5E8562932B07F4CBD07CCCA145A1651",
    INDEX: "B92DEF6A836826F69249E908F884CB260E3CD459455385CABAE3C8638F1DEC3D",
}


def sha(x):
    return hashlib.sha256(x).hexdigest().upper()


def tag(x):
    return blake3(x).digest()[:8]


def read(src, pinned=None):
    p = (src / PACK).read_bytes()
    idx = (src / INDEX).read_bytes()
    sums = {PACK: sha(p), INDEX: sha(idx)}
    if pinned is not None:
        assert sums == pinned
    assert sky.PACK.unpack_from(p) == (b"HUSTLER2", 86, 0)
    pos = 16 + 86 * sky.RECORD.size
    rows = {}
    for i in range(86):
        at = 16 + i * sky.RECORD.size
        hdr = p[at : at + sky.RECORD.size]
        key, st, form, size, off, b = sky.RECORD.unpack(hdr)
        assert form == 0 and pos == off and (key, st) not in rows
        binding = p[pos : pos + b]
        dx = p[pos + b : pos + b + size]
        assert binding[:4] == b"VSH5" and blake3(binding[:-32]).digest() == binding[-32:]
        assert dx[:4] == b"DXBC" and len(dx) == size and dx[4:20] != bytes(16)
        assert tag(dx) == hdr[40:48] and hdr[52:] == bytes(4)
        rows[key, st] = hdr[:12] + hdr[24:40] + hdr[48:], binding, dx
        pos += size + b
    assert pos == len(p) and list(rows) == sorted(rows)
    magic, count, n = sky.PACK.unpack_from(idx)
    assert magic == b"HENTRY01" and count == 73
    start = 16 + sky.ENTRY.size * count
    assert start + 2 * n == len(idx)
    at = 0
    table = {}
    for j in range(count):
        k, token, st, res, len_, base = sky.ENTRY.unpack_from(idx, 16 + sky.ENTRY.size * j)
        assert res == 0 and (k, st) not in table and token == rows[k, st][2][4:12]
        assert at == base and len_ > 0
        table[k, st] = idx[start + 2 * at : start + 2 * (at + len_)]
        at += len_
    assert at == n
    return rows, table, idx, sums


PANELS = {
    int(k, 16)
    for k in (
        "64952657564ac80b",
        "7b53bfb908e600dc",
        "a236719883c0b1d8",
        "b2b24814c181f319",
        "c98ebb5a3f6ddddf",
        "d224d52e1668c641",
        "d3195a49f8539847",
        "d45b2b89640bf050",
    )
}
SURFACES = json.loads((LAB / "surfaces.json").read_text(encoding="ascii"))


def kind(key):
    k, st = key
    if st == 3:
        name = f"{k:016x}"
        assert name in sky.SITES
        if name == sky.PROBE:
            return "probe"
        if name == sky.GLASS:
            return "alpha"
        return "opaque"
    assert st in (0, 2)
    if k in PANELS:
        return "coat"
    return "pane" if "sample" in SURFACES[f"{k:016x}{st}"] else "eye"


def once(ir, a, b):
    assert ir.count(a) == 1, a
    return ir.replace(a, b)


def transform(ir, f):
    """Keep every output select, local/direct light term, sampler, binding and branch intact."""
    if f in ("alpha", "probe"):
        return ir
    if f == "opaque":
        return once(
            ir,
            "%sky.knee = call float @dx.op.binary.f32(i32 35, float %sky.margin, float 5.000000e-01)",
            "%sky.knee = call float @dx.op.binary.f32(i32 35, float %sky.margin, float 3.125000e-02)",
        )
    assert f in ("eye", "pane", "coat")
    if f == "pane":
        for old, new in [
            ("float %pane.peak, float 2.500000e-01)", "float %pane.peak, float 3.125000e-02)"),
            ("%pane.d = fsub float %pane.p, 2.500000e-01", "%pane.d = fsub float %pane.p, 3.125000e-02"),
            (
                "float %pane.d, float 1.250000e+00, float 2.500000e-01)",
                "float %pane.d, float 1.562500e-01, float 3.906250e-03)",
            ),
            (
                "%pane.high = fcmp ogt float %pane.peak, 2.500000e-01",
                "%pane.high = fcmp ogt float %pane.peak, 3.125000e-02",
            ),
        ]:
            ir = once(ir, old, new)
    # P is exposed peak. For x=max(P-K,0), A=(K+R)*x + K*R,
    # full gain g=A/(P*(x+R))=A/(A+x*x) when P>K.
    # Harmonic interpolation from identity to g is A/(A+w*x*x).
    # This remains bounded as P increases, even for a partial roof.
    # All three channels get the same multiplier before the direct-light sum.
    w, out, off = ("w", "mix", "uncovered") if f == "coat" else ("day", "scale", "orig")
    start = ir.index(f"  %{f}.b = fadd float %{f}.d, ")
    end = ir.index(f"  %{f}.enabled = fcmp ogt float %{f}.{w}, 0.000000e+00", start)
    old = ir[start:end]
    assert re.findall(r"^  %" + f + r"\.(\w+) = ", old, re.M) == ["b", "c", "gain", off, out]
    assert " = fdiv float %" + f + ".a, %" + f + ".c" in old
    assert ir.count(f" = select i1 %{f}.apply,") == 3
    new = f"""  %{f}.square = fmul float %{f}.d, %{f}.d
  %{f}.den = call float @dx.op.tertiary.f32(i32 46, float %{f}.{w}, float %{f}.square, float %{f}.a)
  %{f}.{out} = fdiv float %{f}.a, %{f}.den
"""
    return ir[:start] + new + ir[end:]


def body(ir):
    # Ignore disassembler comments, not operands, precision flags, or labels.
    return [
        v.split("  ;")[0].strip()
        for v in ir[ir.index("define void") :].split("\n}", 1)[0].splitlines()
        if v.strip()
    ]


def verify(sdk, orig, packed):
    before, tables, raw, _ = orig
    after, t2, r2, sums = packed
    assert list(before) == list(after) and list(tables) == list(t2) and tables == t2
    blank = (
        lambda b: b[:16]
        + b"".join(b[i : i + 8] + b[i + 16 : i + 24] for i in range(16, 16 + 73 * 24, 24))
        + b[16 + 73 * 24 :]
    )
    assert blank(raw) == blank(r2)
    stats = Counter()
    for key, (hdr, bind, old) in before.items():
        h2, b2, new = after[key]
        assert hdr == h2 and bind == b2
        f = kind(key)
        assert (new == old) == (f in ("probe", "alpha"))
        assert sdk.run("validate", new) == new
        a = sdk.run("dump", old)
        b = sdk.run("dump", new)
        assert sky.trace(a) == sky.trace(b)
        assert body(transform(a, f)) == body(b), key
        stats[f] += 1
    assert stats == Counter(opaque=4, pane=48, eye=16, coat=16, probe=1, alpha=1)
    return dict(
        programs=len(after),
        tables=len(t2),
        entries=sum(map(len, t2.values())) // 2,
        classes=dict(stats),
        original=ORIGINAL,
        hashes=sums,
    )


def build(sdk, orig):
    before, tables, raw, _ = orig
    header = bytearray(sky.PACK.pack(b"HUSTLER2", len(before), 0))
    idx = bytearray(raw)
    payload = bytearray()
    tags = {}
    for key, (hdr, bind, old) in before.items():
        dx = old
        f = kind(key)
        if f not in ("probe", "alpha"):
            newir = transform(sdk.run("dump", old), f)
            dx = sdk.run("validate", sdk.run("assemble", newir.encode("utf8")))
        off = 16 + len(before) * sky.RECORD.size + len(payload)
        header.extend(hdr[:12] + struct.pack("<IQ", len(dx), off) + hdr[12:28] + tag(dx) + hdr[28:])
        payload.extend(bind + dx)
        tags[key] = dx[4:12]
    for j, key in enumerate(tables):
        at = 16 + j * sky.ENTRY.size + 8
        idx[at : at + 8] = tags[key]
    return {PACK: bytes(header + payload), INDEX: bytes(idx)}
