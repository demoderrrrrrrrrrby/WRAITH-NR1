# WRAITH NR1 · D3D12 source patch

This patch is based on [GITC-Uplift v2.1.0](https://github.com/ghostinthecamera/GITC-Uplift/tree/82db9512097c50057676f134e1bbc45a002764ca) by Hussain Abdullah. Its MIT notice is reproduced below. The eight-file patch and the standalone bridge are separate pieces.

- **uplift.patch** changes shader generation, color processing and resource planning in the upstream source tree.
- **native.cpp** is a provider-neutral adaptation of the renderer bridge. The application must register its own authorized implementation of `uplift::nr::Host` before use. The module contains no inference backend or model. With no provider registered, `sn_prepare` and `sn_record` return zero.
- **Build-Uplift.cmd** compiles only the bridge, its selected D3D12 dependencies and 12 shader variants. It downloads nothing. It does not build or install the upstream add-on, runtime loader or hooks.

## What changes on the GPU

The decoder falls back to the source pixel when its neighborhood has no usable support. It attenuates positive brightness corrections as confidence falls to protect edges and isolated highlights.

On compatible whole-image RGBA16F surfaces the pass reads the source through an SRV, then changes it to a UAV for pointwise decode only after the neighborhood passes finish. The shader reads and writes the same pixel through one typed UAV. A format capability check, shader creation check and resource constraints guard this path. Other targets retain a source copy. The target returns in UAV state, including on early exit.

The linear HDR path specializes color conversion. The edge-aware decoder uses a shared tile at eligible reductions, including partial thread groups. Larger ratios use the general sampling path. The encoder bounds its common reduction footprint. The descriptor table remembers null slots without caching live resource pointers.

The bridge supplies its own motion vectors. This lets the pipeline omit a spare zero-motion texture when vectors are present. Other callers retain the original default. GPU cost and image quality depend on the host, resolution and workload.

## Build the standalone module

Use an x64 Visual Studio Native Tools command prompt with a C++20 MSVC toolset, Windows SDK, DXC, Git, [NGX headers](https://github.com/NVIDIA/DLSS/tree/374959484e79a640feaba44c93ac8cfb0a03f5b5/include) and [Vulkan headers](https://github.com/KhronosGroup/Vulkan-Headers). The shared header graph uses SDK types. The build links no Vulkan runtime. Obtain SDK headers under their respective licenses.

From the folder containing these files, use a fresh checkout. Replace the two example include folders with the directories containing `nvsdk_ngx.h` and `vulkan/vulkan.h`, respectively. The example uses the Windows SDK DXC on PATH. Set the `DXC` environment variable to an executable path to select another compiler.

```bat
git clone --no-checkout https://github.com/ghostinthecamera/GITC-Uplift.git uplift-src
git -C uplift-src -c core.autocrlf=false checkout --detach 82db9512097c50057676f134e1bbc45a002764ca
git -C uplift-src -c core.autocrlf=false apply --check --whitespace=error-all ../uplift.patch
git -C uplift-src -c core.autocrlf=false apply --index --whitespace=error-all ../uplift.patch
git -C uplift-src diff --cached --check
Build-Uplift.cmd uplift-src "sdk\dlss\include" "sdk\vulkan\include" build-wraith-nr
dumpbin /exports /dependents build-wraith-nr\WraithNR.dll
```

Use a dedicated output directory. The command produces `WraithNR.dll`, its import library, shader headers and build intermediates. No build output belongs in the source package.

## Renderer contract

1. Compile the provider against the same patched headers, x64 MSVC ABI and shared release CRT (`/MD`). Call `sn_set_provider(host, device)` once with valid, borrowed objects. Keep both alive until shutdown succeeds. Use the same D3D12 device for all resources and command lists. A successful `sn_prepare` confirms registration only.
2. Call `sn_record` after reconstruction on a direct graphics command list. Supply linear BT.709 RGBA16F output in UAV state, readable RG16F motion vectors and a matching depth surface. Depth dimensions are validated. No depth texture enters the model through this adapter. Supply the output and input dimensions, a temporal reset flag and work scale (50, 58, 75 or 100 percent). Restore renderer bindings after the pass.
3. Pair every recording attempt with `sn_before_submit(queue, list)` before execution and `sn_submitted(queue, list)` after submission, even when no pass was applied. For a discarded list call `sn_submitted(nullptr, list)` instead. Keep at most one outstanding list. These calls maintain fence ordering across queue changes. A positive recording result indicates a pass was recorded, zero means skipped and a negative result signals an error.
4. Poll `sn_idle` while disabling the pass. At teardown, `sn_shutdown` returns one on successful release. On zero, retain the module, provider and device until a successful retry or process exit.

The public module requires application integration. It cannot replace a running renderer by copying in a DLL. Validate a new backend with the D3D12 debug layer, compare HDR captures with the reference copy path and measure real frame times separately from generated frames.

## Upstream license

```text
MIT License

Copyright (c) 2026 Hussain Abdullah

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
