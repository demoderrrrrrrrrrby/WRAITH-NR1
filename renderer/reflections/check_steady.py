"""Check the glass instructions in the assembled pack, without running the game."""
from pathlib import Path
import argparse
from contextlib import ExitStack
import re
import struct
import shutil

if not __debug__:
    raise RuntimeError("Run without -O to enable the numerical checks")

import numpy as np
import steady


def run_math(ir):
    # Evaluate the new, straight-line portion of the disassembly in binary32.
    # Inputs are log-spaced radiance values, arbitrary *already clipped* estimates,
    # the engine's sampled-path weight, and all 1025 points on its agreement ramp.
    rng = np.random.default_rng(322)
    t = np.tile(np.linspace(0, 1, 1025, dtype='f4'), 128)
    sampled = np.repeat(np.array([False, True]), t.size//2)
    weight = rng.uniform(.25, 1, t.size).astype('f4')
    stable = np.float32(.98)
    values = {'%2488': t, '%2504': sampled, '%2501': weight}
    for i in range(3):
        raw, clipped = (10.**rng.uniform(-5, 4.8, (2, t.size))).astype('f4')
        clipped[::3] = raw[::3]  # clipping disabled
        values[f'%{2463+i}'] = raw
        values[f'%{2543+i}'] = clipped
        values[f'%{2546+2*i}'] = rng.uniform(0, 5, t.size).astype('f4')

    def read(x):
        if x.startswith('%'):
            return values[x]
        if x.startswith('0x'):
            return np.float32(struct.unpack('>d',bytes.fromhex(x[2:]))[0])
        return np.float32(x)

    def mad(a, b, c):
        return (np.float64(a) * np.float64(b) + np.float64(c)).astype('f4')

    extra = 0
    for row in ir.splitlines():
        if not re.match(r'  %(?:stable\.[^ ]+|2547|2549|255[0-5]) = ', row):
            continue
        lhs, op = row.strip().split('  ;')[0].split(' = ')
        if lhs == '%2550':  # already supplied as current-channel input
            continue
        extra += int(lhs.startswith('%stable.'))
        if op.startswith('call float @dx.op.tertiary.f32(i32 46, '):
            values[lhs] = mad(*(read(x) for x in op[:-1].split(', float ')[1:]))
        elif op.startswith('call float @dx.op.unary.f32(i32 7, '):
            values[lhs] = np.clip(read(op[:-1].split(', float ')[1]), 0, 1)
        elif op.startswith('fcmp oeq float '):
            a,b = op.removeprefix('fcmp oeq float ').split(', ')
            values[lhs] = read(a) == read(b)
        elif op.startswith('fsub '):
            a,b = op.split('float ')[1].split(', ')
            values[lhs] = read(a) - read(b)
        elif op.startswith('select i1 '):
            values[lhs] = np.where(*(read(x) for x in op[10:].split(', float ')))
        else:
            raise AssertionError(row)
    assert extra == steady.GLASS_EXTRA_OPS
    high = (~sampled) & (t >= .75)
    low = (~sampled) & (t <= .25)
    target = np.clip(2*t.astype('f8') - .5, 0, 1)
    w = values['%2552']
    assert np.all(w[high]==stable) and np.all(w[low]==.25)
    assert np.array_equal(w[sampled], weight[sampled])
    assert np.all(np.diff(w[:1025]) >= 0)
    assert np.max(np.abs(w - np.where(sampled,weight,.25+.73*target))) < 1e-7
    for i in range(3):
        raw, clipped, current = [values[f'%{k}'] for k in (2463+i,2543+i,2546+2*i)]
        history = values[f'%stable.{i}']
        output = values[f'%{2553+i}']
        assert np.all(np.isfinite(output))
        assert np.array_equal(history[high],raw[high])
        assert np.array_equal(history[low],clipped[low])
        assert np.array_equal(history[sampled],clipped[sampled])
        assert np.array_equal(output[sampled],mad(clipped-current,weight,current)[sampled])
        assert np.array_equal(output[high],mad(raw-current,stable,current)[high])
        assert np.array_equal(output[low],mad(clipped-current,.25,current)[low])
        expected = np.where(sampled,clipped,clipped*(1-target)+raw*target)
        assert (np.abs(expected-history)<=2e-7*np.maximum(raw,clipped)).all()
    # In repeated complete disagreement, even with clipping disabled and
    # a constant input, bound the retained fraction of initial stale history.
    assert np.float64(w[0])**4 == 1/256
    print(f'{t.size} simulated RGB resolves. Sampled, high and low agreement endpoints exact.')
    print(f'Four consecutive zero-agreement resolves, clipping off, fixed current value: '
          f'old residual {float(stable)**4:.6%}, new {float(w[0])**4:.6%}.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True, help="Stock render.pack")
    parser.add_argument("--out", type=Path, required=True, help="Generated pair directory")
    parser.add_argument("--sdk", type=Path, help="Windows SDK x64 DXC directory")
    args = parser.parse_args()
    if args.sdk is None:
        dxc = shutil.which("dxc.exe")
        if not dxc:
            parser.error("Provide --sdk or put the SDK x64 dxc.exe on PATH")
        args.sdk = Path(dxc).resolve().parent
    for name, expected in steady.RELEASE.items():
        path = args.out / name
        assert path.stat().st_size <= 1 << 20
        assert steady.digest(path.read_bytes()) == expected, f"Unexpected {name}"
    stock = steady.programs(args.pack, True)
    generated = steady.programs(args.out / "render-steady.pack", False)
    reads = steady.table(args.pack.with_name(args.pack.stem + "-entries.bin"), stock)
    assert steady.table(args.out / "render-steady-entries.bin", generated) == reads
    with ExitStack() as stack:
        sdk = steady.SDK(args.sdk, stack)
        for key, (_, bindings, code) in stock.items():
            assert bindings == generated[key][1]
            assert sdk.transform(key, code) == generated[key][2]
        base = sdk.run("dump", stock[steady.GLASS][2])
        new = sdk.run("dump", generated[steady.GLASS][2])
        for marker in ("%2488 =", "%2504 =", "%2543 =", "%2552 =", "%2547 ="):
            try:
                steady.fix_glass(base.replace(marker, "%broken ="))
            except ValueError:
                continue
            raise AssertionError("Matched an altered glass input at " + marker)
        mask = sdk.run("dump", generated[steady.MASKS][2])
        for src, dst in steady.NOISE:
            assert f"%{src} = add i32 %383, 4" in mask
            assert f"%{dst} = and i32 %{src}, 255" in mask
        print("Both compute programs rebuilt identically. Bindings and glass table read preserved.")
        run_math(new)
    print("PASS")


if __name__ == "__main__":
    main()
