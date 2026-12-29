"""Adjust the sampled glare on three two-stage windshield variants.
Validate unchanged transmission dependencies, output alpha, coverage and branches.
"""

import hashlib
import re
import struct

import sky
from blake3 import blake3

PACK = "render-corrected.pack"
INDEX = "render-corrected-entries.bin"
PIN = {
    "c5d4ff74b695d1f20": "b677055920829778def0e04db6cc68ff58d68247b19bec77a4fa1af804a90b5c",
    "c5d4ff74b695d1f22": "9906430950b1efea56e9afc9d51b8bea6dda8626b1aa06dcc2aad43b84a9d602",
    "4cde906781d9b0430": "ae17ef2fa507ee8ec9d1d3645cf65080932b8e7469c31af5e7291afaf52038c1",
    "4cde906781d9b0432": "7870e45d026d9acb3badc5856799d25800eea4f17ad6d52e132263f0a1e598af",
    "b37565055f2f7d3b0": "10ef44248d856287b4a2fd4f895090d752f6a098a2bf55d4027a2a73fd802dff",
    "b37565055f2f7d3b2": "9a0f07bfcf5ffa15218ead9428c548854d668da7a22d1c2062e5c15a420c82e3",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def key(t):
    return f"{t[0]:016x}{t[1]}"


def dependencies(ir):
    defs = dict(re.findall(r"^  %([\w.]+) = (.+)$", ir, re.M))
    out = re.findall(
        r"call void @dx.op.storeOutput.f32\(i32 5, i32 ([01]), i32 0, i8 ([0-3]), float %([\w.]+)\)", ir
    )
    assert len(out) == 8

    def visit(val):
        todo = {val}
        seen = set()
        while todo:
            v = todo.pop()
            if v in seen:
                continue
            seen.add(v)
            todo.update(re.findall(r"%([\w.]+)", defs.get(v, "")))
        return seen

    return {(int(rt), int(ch)): visit(v) for rt, ch, v in out}


def transform(ir, b, k):
    d = {int(i): v.split("  ;")[0] for i, v in re.findall(r"^  %(\d+) = (.+)$", ir, re.M)}
    row = next(n + 1 for n, v in d.items() if v == "add i32 3, %4")
    assert d[row].endswith(f"@dx.op.cbufferLoadLegacy.i32(i32 59, %dx.types.Handle %2, i32 %{row - 1})")
    assert f"extractvalue %dx.types.CBufRet.i32 %{row}, 0" not in ir
    reg = 31 if k.startswith("c5") else 29
    assert b.count(struct.pack("<4I", reg, 0, 154, 2)) == 1
    [n] = [i for i, r in d.items() if f"ResBind {{ i32 {reg}, i32 {reg}, i32 2, i8 0" in r]
    [s] = [i for i, r in d.items() if f"Handle %{n + 1}," in r and "sampleLevel.f32" in r]
    rgb = [i for i, r in d.items() if r.startswith(f"extractvalue %dx.types.ResRet.f32 %{s}, ")]
    assert [d[i][-1] for i in rgb] == list("012")

    def args(x):
        return [int(v) for v in re.findall(r"%(\d+)\b", x)]

    mul = [i for i, r in d.items() if r.startswith("fmul fast float") and args(r)[-1] in rgb]
    assert len(mul) == 3 and min(mul) > max(rgb) and len({args(d[i])[0] for i in mul}) == 1
    # Clone shared arithmetic only. The renderer computes its own alpha from
    # brightness. A direct substitution at the sample would change that too.
    outputs = dependencies(ir)
    color = set().union(*(outputs[0, i] for i in range(3)))
    rest = set().union(*(v for (rt, ch), v in outputs.items() if rt or ch == 3))
    tainted = set(mul)
    for i, r in d.items():
        if tainted.intersection(args(r)):
            tainted.add(i)
    live = {i for i in tainted if str(i) in color}
    shared = {i for i in live if str(i) in rest}
    assert set(mul) <= shared and len(shared) in (39, 41, 42)
    # t0.154 carries the temporal reflection before the native inverse
    # exposure multiply. Knee 1/512 and shoulder 1/256. The full-strength
    # asymptote in the sampled space is 3/512. One gain preserves RGB ratios.
    x, y, z = rgb
    extra = f"""  %wr.bits = extractvalue %dx.types.CBufRet.i32 %{row}, 0
  %wr.day = bitcast i32 %wr.bits to float
  %wr.xy = call float @dx.op.binary.f32(i32 35, float %{x}, float %{y})
  %wr.peak = call float @dx.op.binary.f32(i32 35, float %wr.xy, float %{z})
  %wr.hi = fcmp ogt float %wr.peak, 1.953125e-03
  %wr.en = fcmp ogt float %wr.day, 0.000000e+00
  %wr.apply = and i1 %wr.hi, %wr.en
  %wr.p = call float @dx.op.binary.f32(i32 35, float %wr.peak, float 1.953125e-03)
  %wr.d = fsub float %wr.p, 1.953125e-03
  %wr.a = call float @dx.op.tertiary.f32(i32 46, float %wr.d, float 5.859375e-03, float 0x3EE0000000000000)
  %wr.square = fmul float %wr.d, %wr.d
  %wr.den = call float @dx.op.tertiary.f32(i32 46, float %wr.day, float %wr.square, float %wr.a)
  %wr.gain = fdiv float %wr.a, %wr.den
"""

    def replace(m):
        i = int(m[1])
        return f"%wr.v{i}" if i in shared else m[0]

    result = []
    for line in ir.splitlines(True):
        m = re.match(r"^  %(\d+) = ", line)
        if not m or int(m[1]) not in live:
            result.append(line)
            continue
        i = int(m[1])
        if i == mul[0]:
            result.append(extra)
        if i in shared:
            assert d[i].startswith(
                (
                    "phi ",
                    "bitcast ",
                    "select ",
                    "fmul ",
                    "fadd ",
                    "fsub ",
                    "call float @dx.op.tertiary.f32(i32 46,",
                )
            )
            result.append(line)
        if i in mul:
            result.append(
                f"  %wr.m{i} = fmul float %{i}, %wr.gain\n  %wr.v{i} = select i1 %wr.apply, float %wr.m{i}, float %{i}\n"
            )
        else:
            result.append(re.sub(r"%(\d+)\b", replace, line))
    return "".join(result)


def compile_one(ir, b, k, sdk):
    edited = transform(ir, b, k)
    dx = sdk.run("validate", sdk.run("assemble", edited.encode()))
    assert sdk.run("validate", dx) == dx
    after = sdk.run("dump", dx)
    assert sky.trace(after) == sky.trace(ir)
    old = dependencies(ir)
    new = dependencies(after)
    for (rt, ch), seen in new.items():
        if rt or ch == 3:
            assert old[rt, ch] == seen and "wr.gain" not in seen
        else:
            assert "wr.gain" in seen
    stores = lambda x: [l for l in x.splitlines() if "call void @dx.op." in l or l.startswith("  br ")]
    assert stores(after) == stores(ir)
    return sky.bind(b, 12, sky.SKY1), dx


def read(pack, index, select=None):
    rows = {}
    with pack.open("rb") as f:
        magic, count, res = sky.PACK.unpack(f.read(16))
        assert magic == b"HUSTLER2" and not res
        data = f.read(count * sky.RECORD.size)
        for i in range(count):
            record = data[i * sky.RECORD.size : (i + 1) * sky.RECORD.size]
            h, st, form, size, off, n = sky.RECORD.unpack(record)
            t = (h, st)
            if select and key(t) not in select:
                continue
            assert not form and t not in rows
            f.seek(off)
            b = f.read(n)
            dx = f.read(size)
            if select:
                assert sha(record + b + dx) == select[key(t)]
            assert b[:4] == b"VSH5"
            if not select:
                assert blake3(b[:-32]).digest() == b[-32:]
            assert dx[:4] == b"DXBC" and blake3(dx).digest()[:8] == record[40:48]
            rows[t] = (record[:12] + record[24:40] + record[52:], b, dx)
    if select:
        assert set(map(key, rows)) == set(select)
    idx = index.read_bytes()
    magic, count, n = sky.PACK.unpack_from(idx)
    start = 16 + sky.ENTRY.size * count
    assert magic == b"HENTRY01" and len(idx) == start + 2 * n
    tables = {}
    for h, token, st, res, length, at in sky.ENTRY.iter_unpack(idx[16:start]):
        t = (h, st)
        if select and t not in rows:
            continue
        assert t in rows and not res and t not in tables and token == rows[t][2][4:12]
        assert length > 0 and at + length <= n
        tables[t] = idx[start + 2 * at : start + 2 * (at + length)]
    return rows, tables


def combine(src, stock, sdk):
    rows, tables = read(src / PACK, src / INDEX)
    select = PIN
    add, refs = read(stock / "render.pack", stock / "render-entries.bin", select)
    assert set(add) == set(refs) and not set(add) & set(rows)
    for t, (meta, b, dx) in add.items():
        b2, dx2 = compile_one(sdk.run("dump", dx), b, key(t), sdk)
        rows[t] = meta, b2, dx2
    tables.update(refs)
    hdr = bytearray(sky.PACK.pack(b"HUSTLER2", len(rows), 0))
    pay = bytearray()
    idx = bytearray(sky.PACK.pack(b"HENTRY01", len(tables), sum(map(len, tables.values())) // 2))
    body = bytearray()
    for t, (meta, b, dx) in sorted(rows.items()):
        off = 16 + len(rows) * sky.RECORD.size + len(pay)
        hdr += (
            meta[:12]
            + struct.pack("<IQ", len(dx), off)
            + meta[12:28]
            + blake3(dx).digest()[:8]
            + struct.pack("<I", len(b))
            + meta[28:]
        )
        pay += b + dx
        if t in tables:
            ix = tables[t]
            idx += sky.ENTRY.pack(t[0], dx[4:12], t[1], 0, len(ix) // 2, len(body) // 2)
            body += ix
    return {PACK: bytes(hdr + pay), INDEX: bytes(idx + body)}, (rows, tables)
