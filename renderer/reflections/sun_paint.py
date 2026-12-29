"""Replace eight existing vehicle variants and add sixteen further paint programs."""

import re
import struct
from functools import lru_cache

import sky
import sun_glass as glass
from sun_dry import stock
from sun_indirect import INDEX, PACK, body, once, sha, tag

active = [
    "611b6752059e35b4",
    "bd8c9aae0855b150",
    "4208aa08680e120d",
    "92ef2381790a1276",
    "509c6f5687ee4a8a",
    "801757b6b310456b",
    "f7856b17a664eb79",
    "b83c0eb36755cd84",
]
old = ["64952657564ac80b", "7b53bfb908e600dc", "d45b2b89640bf050", "b2b24814c181f319"]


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
    assert "%paint." not in ir
    group = list(re.finditer(r"(?:^  %\d+ = phi float .*\n){6}", ir, re.M))[-1]
    pre, post = ir[: group.end()], ir[group.end() :]
    assert not re.match(r"^  %\d+ = phi", post)
    values = [int(j) for j in re.findall(r"^  %(\d+) = phi float ", group[0], re.M)]
    samples = [i for i, v in d.items() if "sampleLevel.f32" in v and i < min(values)][-7:]
    assert max(samples) < min(values)

    def reg(i):
        handle = d[int(re.search(r"i32 62, %dx.types.Handle %(\d+)", d[i])[1])]
        origin = d[int(re.search(r"i32 216, %dx.types.Handle %(\d+)", handle)[1])]
        return int(re.search(r"ResBind \{ i32 (\d+), i32 \d+, i32 2, i8 0", origin)[1])

    regs = [reg(i) for i in samples]
    lut, lut2, diffuse, x1, x2, x3, x4 = regs
    assert lut == lut2 and x2 == x1 + 1 and (x1, x2) == (x3, x4) and len(set(regs)) == 4

    @lru_cache(None)
    def sources(i):
        if i < samples[0] or i not in d:
            return set()
        if i in samples:
            return {reg(i)}
        return set().union(*(sources(int(t)) for t in re.findall(r"%(\d+)", d[i]) if int(t) < i))

    spec = [x for x in values if sources(x) == {lut, x1, x2}]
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
    extra = f"""  %paint.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %paint.w = bitcast i32 %paint.bits to float
  %paint.ab = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %paint.abc = call float @dx.op.binary.f32(i32 35, float %paint.ab, float %{z})
  %paint.peak = fmul float %paint.abc, %{exp}
  %paint.p = call float @dx.op.binary.f32(i32 35, float %paint.peak, float 1.953125e-03)
  %paint.d = fsub float %paint.p, 1.953125e-03
  %paint.a = call float @dx.op.tertiary.f32(i32 46, float %paint.d, float 5.859375e-03, float 0x3EE0000000000000)
  %paint.d2 = fmul float %paint.d, %paint.d
  %paint.b = call float @dx.op.tertiary.f32(i32 46, float %paint.w, float %paint.d2, float %paint.a)
  %paint.gain = fdiv float %paint.a, %paint.b
  %paint.day = fcmp ogt float %paint.w, 0.000000e+00
  %paint.bright = fcmp ogt float %paint.peak, 1.953125e-03
  %paint.apply = and i1 %paint.day, %paint.bright
"""
    for j, i in enumerate(spec):
        extra += f"  %paint.s{j} = fmul float %{i}, %paint.gain\n  %paint.out{j} = select i1 %paint.apply, float %paint.s{j}, float %{i}\n"
        post, n = re.subn(rf"%{i}\b", f"%paint.out{j}", post)
        assert n == 1
    return pre + extra + post, dict(spec=spec, diffuse=diff, exposure=exp, directSums=hosts, bindings=regs)


def prove(sdk, a, b, meta):
    assert sdk.run("validate", b) == b
    check = sdk.run("dump", b)
    assert check.count("= select i1 %paint.apply,") == 3 and sky.trace(a) == sky.trace(check)
    for j, x in enumerate(meta["spec"]):
        assert f"%paint.out{j} = select i1 %paint.apply, float %paint.s{j}, float %{x}" in check
    check = re.sub(r"^  %paint\..*\n", "", check, flags=re.M)
    for j, x in enumerate(meta["spec"]):
        check = once(check, f"%paint.out{j}", f"%{x}")
    assert body(check) == body(a)


def make(sdk, source, stock_dir):
    assert (
        sha((source / PACK).read_bytes()) == "BE9B75B583C5A58D13572C3667448EEA8F4ADC58A1C44CE03F7179F1419D6115"
    )
    assert (
        sha((source / INDEX).read_bytes()) == "2A5DCC3256ABDC38CDF135216B431939355419EBEF1E1C7003E446DC299E11FF"
    )
    assert (
        sha((stock_dir / "render-entries.bin").read_bytes())
        == "F9828CD1C1F7A7CF63039CEFB5F3E55AC7C0854B009CEDF9FF591C3468C077FE"
    )
    before, reads = glass.read(source / PACK, source / INDEX)
    rows = before.copy()
    tables = reads.copy()
    details = {}
    assert len(rows) == 96
    for key, h, b, dx, t in stock(stock_dir, active + old):
        k, st = key
        name = f"{k:016x}"
        assert h[40:48] == tag(dx)
        assert bool(t) == (name in active[4:] + old[2:])
        assert (key in rows) == (name in old)
        assert [
            v[0] for v in struct.iter_unpack("<4I", b[16 : 16 + 16 * struct.unpack_from("<I", b, 12)[0]])
        ] == ([8, 9, 15, 16, 17] if st == 0 else [8, 9, 15, 16])
        ir = sdk.run("dump", dx)
        mod, info = edit(ir, key)
        dx2 = sdk.run("validate", sdk.run("assemble", mod.encode()))
        prove(sdk, ir, dx2, info)
        b2 = sky.bind(b, 12, sky.SBND)
        meta = h[:12] + h[24:40] + h[52:]
        if key in rows:
            assert rows[key][:2] == (meta, b2) and tables.get(key, b"") == t
            prior = sdk.run("dump", rows[key][2])
            assert prior.count("= select i1 %coat.apply,") == 3
            unmodified = re.sub(r"^  %coat\..*\n", "", prior, flags=re.M)
            for j, v in enumerate(info["spec"]):
                unmodified = once(unmodified, f"%coat.out{j}", f"%{v}")
            assert body(unmodified) == body(ir)
        rows[key] = (meta, b2, dx2)
        if t:
            tables[key] = t
        details[name + "-" + str(st)] = dict(stock=sha(h + b + dx), output=sha(dx2), **info)
    assert len(rows) == 112 and len(details) == 24
    assert sum(rows[k] == before[k] for k in before) == 88
    assert all(reads[k] == tables[k] for k in reads)
    hdr = bytearray(sky.PACK.pack(b"HUSTLER2", len(rows), 0))
    pay = bytearray()
    idx = bytearray(sky.PACK.pack(b"HENTRY01", len(tables), sum(map(len, tables.values())) // 2))
    refs = bytearray()
    for key, (meta, b, dx) in sorted(rows.items()):
        off = 16 + len(rows) * 56 + len(pay)
        hdr += (
            meta[:12]
            + struct.pack("<IQ", len(dx), off)
            + meta[12:28]
            + tag(dx)
            + struct.pack("<I", len(b))
            + meta[28:]
        )
        pay += b + dx
        if key in tables:
            t = tables[key]
            idx += sky.ENTRY.pack(key[0], dx[4:12], key[1], 0, len(t) // 2, len(refs) // 2)
            refs += t
    return {PACK: bytes(hdr + pay), INDEX: bytes(idx + refs)}, (rows, tables), details
