"""Resolve standard and glint material outputs using pinned program records."""

import mmap
import re
import struct
from functools import lru_cache

import sky
from blake3 import blake3
from sun_indirect import INDEX, PACK, body, once, read, sha, tag

keys = ["48e74d16cbfa45e3", "8dc057ff021fc7f1"]


def stock(stock_dir, keyset=keys):
    req = {(int(h, 16), s) for h in keyset for s in (0, 2)}
    with (
        (stock_dir / "render.pack").open("rb") as source,
        mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        magic, n, flags = sky.PACK.unpack_from(data)
        assert magic == b"HUSTLER2" and flags == 0
        ix = (stock_dir / "render-entries.bin").read_bytes()
        magic, tables, total = sky.PACK.unpack_from(ix)
        assert magic == b"HENTRY01"
        at = 16 + tables * 24
        reads = {
            (key, s, code): ix[at + off * 2 : at + (off + n) * 2]
            for key, code, s, f, n, off in sky.ENTRY.iter_unpack(ix[16:at])
            if (key, s) in req
        }
        for i in range(n):
            a = 16 + i * 56
            h = data[a : a + 56]
            key, st, fmt, n, off, b = sky.RECORD.unpack(h)
            if (key, st) in req:
                bind = data[off : off + b]
                dx = data[off + b : off + b + n]
                yield (key, st), h, bind, dx, reads.get((key, st, dx[4:12]), b"")


PIN = {
    ("48e74d16cbfa45e3", 0): "597CEB21F4F52CB52C345684FED6FE6954D475A0B99E4024F83F398BF65908C2",
    ("48e74d16cbfa45e3", 2): "13E6785C410F61D3E5402D974B7BED3B2821B482E310CAC60767E10D0B4E9F61",
    ("8dc057ff021fc7f1", 0): "1D0ECA9A22CB10BE872072DACC8F71A64741793E66FF1EA83BEFDC3B3B6FC0B8",
    ("8dc057ff021fc7f1", 2): "DF7738B7ADD70DCC16EA6A7373B6DB78C0F2C370EB3CB040C284D6059E150236",
}
BASE = {
    PACK: "9B68A726AF95980EE08F86A455CF061315DF90F3102FCF35613A0A4AFB9BD3BC",
    INDEX: "BEB602F87996B08B30B2B037FFBD07C2AC110B85FEA1270800245971AFF9AB2E",
}


def edit(ir, key):
    # Last six-way material merge. Identify each reflected output through
    # the inputs that actually feed it, not by assuming an RGB permutation.
    k, st = key
    d = {int(i): s.split("  ;")[0] for i, s in re.findall(r"^  %(\d+) = (.+)$", ir, re.M)}
    row = 6 if st == 0 else 3
    assert d[3].endswith("Handle %2, i32 4)" if st == 0 else "Handle %2, i32 3)")
    if st == 0:
        assert d[4] == "extractvalue %dx.types.CBufRet.i32 %3, 0"
        assert d[5] == "add i32 3, %4" and d[6].endswith("Handle %2, i32 %5)")
    assert f"extractvalue %dx.types.CBufRet.i32 %{row}, 0" not in ir
    assert "%dry." not in ir
    group = list(re.finditer(r"(?:^  %\d+ = phi float .*\n){6}", ir, re.M))[-1]
    pre, post = ir[: group.end()], ir[group.end() :]
    assert not re.match(r"^  %\d+ = phi", post)
    values = [int(j) for j in re.findall(r"^  %(\d+) = phi float ", group[0], re.M)]
    samples = [i for i, v in d.items() if "sampleLevel.f32" in v][-3:]
    assert max(samples) < min(values)

    def reg(i):
        handle = d[int(re.search(r"i32 62, %dx.types.Handle %(\d+)", d[i])[1])]
        origin = d[int(re.search(r"i32 216, %dx.types.Handle %(\d+)", handle)[1])]
        return int(re.search(r"ResBind \{ i32 (\d+), i32 \d+, i32 2, i8 0", origin)[1])

    regs = [reg(i) for i in samples]
    standard = f"{k:016x}" == keys[0]
    assert regs == ([29, 19, 28] if standard else [17, 28, 14])
    lut, rough, diffuse = regs if standard else [regs[0], regs[2], regs[1]]
    # Diffuse and specular read the same screen coordinates.
    assert d[samples[1]].split(", float ", 1)[1] == d[samples[2]].split(", float ", 1)[1]

    @lru_cache(None)
    def sources(i):
        if i < samples[0] or i not in d:
            return set()
        if i in samples:
            return {reg(i)}
        return set().union(*(sources(int(t)) for t in re.findall(r"%(\d+)", d[i]) if int(t) < i))

    spec = [x for x in values if sources(x) == {lut, rough}]
    diff = [x for x in values if sources(x) == {lut, diffuse}]
    assert len(spec) == len(diff) == 3
    hosts = []
    for x in values:
        times = len(re.findall(rf"%{x}\b", post))
        assert times == (1 if x in spec else 2)
        [(host, light)] = re.findall(rf"^  %(\d+) = fadd fast float %{x}, %(\d+)$", post, re.M)
        assert int(light) < min(samples)
        if x in spec:
            hosts.append([int(host), int(light)])
    (exp,) = [
        i
        for i, v in d.items()
        if v.startswith("extractvalue %dx.types.ResRet.f32")
        and v.endswith(", 1")
        and post.count(f"fmul fast float %{i}, ") == 6
    ]
    assert exp < min(values) and "rawBufferLoad.f32" in d[exp - 2] and d[exp - 2].endswith("i8 3, i32 4)")
    assert d[exp] == f"extractvalue %dx.types.ResRet.f32 %{exp - 2}, 1"
    # Daylight-covered camera only. K=1/512, R=1/256, C=3/512.
    # The weight is applied to the inverse gain. It never multiplies the
    # direct or diffuse accumulator. Zero weight selects the unaltered value.
    x, y, z = spec
    extra = f"""  %dry.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %dry.w = bitcast i32 %dry.bits to float
  %dry.ab = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %dry.abc = call float @dx.op.binary.f32(i32 35, float %dry.ab, float %{z})
  %dry.peak = fmul float %dry.abc, %{exp}
  %dry.p = call float @dx.op.binary.f32(i32 35, float %dry.peak, float 1.953125e-03)
  %dry.d = fsub float %dry.p, 1.953125e-03
  %dry.a = call float @dx.op.tertiary.f32(i32 46, float %dry.d, float 5.859375e-03, float 0x3EE0000000000000)
  %dry.d2 = fmul float %dry.d, %dry.d
  %dry.b = call float @dx.op.tertiary.f32(i32 46, float %dry.w, float %dry.d2, float %dry.a)
  %dry.gain = fdiv float %dry.a, %dry.b
  %dry.day = fcmp ogt float %dry.w, 0.000000e+00
  %dry.bright = fcmp ogt float %dry.peak, 1.953125e-03
  %dry.apply = and i1 %dry.day, %dry.bright
"""
    for j, i in enumerate(spec):
        extra += f"  %dry.s{j} = fmul float %{i}, %dry.gain\n  %dry.out{j} = select i1 %dry.apply, float %dry.s{j}, float %{i}\n"
        post, n = re.subn(rf"%{i}\b", f"%dry.out{j}", post)
        assert n == 1
    return pre + extra + post, dict(
        spec=spec, diffuse=diff, exposure=exp, directSums=hosts, bindings=[lut, rough, diffuse]
    )


def prove(sdk, a, b, meta):
    assert sdk.run("validate", b) == b
    check = sdk.run("dump", b)
    assert check.count("= select i1 %dry.apply,") == 3 and sky.trace(a) == sky.trace(check)
    for j, x in enumerate(meta["spec"]):
        assert f"%dry.out{j} = select i1 %dry.apply, float %dry.s{j}, float %{x}" in check
    check = re.sub(r"^  %dry\..*\n", "", check, flags=re.M)
    for j, x in enumerate(meta["spec"]):
        check = once(check, f"%dry.out{j}", f"%{x}")
    assert body(check) == body(a)


def make(sdk, source, stock_dir):
    previous, _, raw, _ = read(source, BASE)
    rows = previous.copy()
    details = {}
    assert (
        sha((stock_dir / "render-entries.bin").read_bytes())
        == "F9828CD1C1F7A7CF63039CEFB5F3E55AC7C0854B009CEDF9FF591C3468C077FE"
    )
    for key, h, b, dx, table in stock(stock_dir):
        k, st = key
        name = f"{k:016x}"
        assert key not in rows and not table
        assert sha(h + b + dx) == PIN[name, st] and h[40:48] == tag(dx)
        assert h[9] == 0 and h[52:] == bytes(4)
        ir = sdk.run("dump", dx)
        modified, info = edit(ir, key)
        compiled = sdk.run("validate", sdk.run("assemble", modified.encode("utf8")))
        assert compiled[4:20] != bytes(16)
        prove(sdk, ir, compiled, info)
        assert [
            v[0] for v in struct.iter_unpack("<4I", b[16 : 16 + 16 * struct.unpack_from("<I", b, 12)[0]])
        ] == ([8, 9, 15, 16, 17] if st == 0 else [8, 9, 15, 16])
        bnew = sky.bind(b, 12, sky.SKY1)
        assert len(bnew) == len(b) + 16 and bnew[48:64] == struct.pack("<4I", 12, 0, 6 + sky.SKY1, 0)
        assert bnew[:12] == b[:12] and bnew[16:48] == b[16:48] and bnew[64:-32] == b[48:-32]
        rows[key] = h[:12] + h[24:40] + struct.pack("<II", len(bnew), 0), bnew, compiled
        details[name + "-" + str(st)] = {**info, "input": PIN[name, st], "output": sha(compiled)}
    assert len(rows) == 90
    packed = bytearray(sky.PACK.pack(b"HUSTLER2", 90, 0))
    payload = bytearray()
    for key, (hd, bind, dx) in sorted(rows.items()):
        packed += (
            hd[:12] + struct.pack("<IQ", len(dx), 16 + 90 * 56 + len(payload)) + hd[12:28] + tag(dx) + hd[28:]
        )
        payload += bind + dx
    p = bytes(packed + payload)
    assert sky.PACK.unpack_from(p) == (b"HUSTLER2", 90, 0)
    pos = 16 + 90 * 56
    for i, key in enumerate(sorted(rows)):
        off = 16 + i * 56
        h = p[off : off + 56]
        k, st, f, size, at, b = sky.RECORD.unpack(h)
        assert key == (k, st) and f == 0 and at == pos
        bind, dx = p[pos : pos + b], p[pos + b : pos + b + size]
        assert (h[:12] + h[24:40] + h[48:], bind, dx) == rows[key] and tag(dx) == h[40:48]
        assert blake3(bind[:-32]).digest() == bind[-32:]
        pos += b + size
    assert pos == len(p) and all(rows[k] == v for k, v in previous.items())
    return {PACK: p, INDEX: raw}, details
