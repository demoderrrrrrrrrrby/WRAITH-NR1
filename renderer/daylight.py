"""Stage, check or launch WRAITH NR1 on Windows x64.

Build from a locally compiled, patched renderer and the original shader inputs.
No downloads, in-place installation, save edits or persistent environment changes.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent / "reflections"
FSR_FILES = {
    "amd_fidelityfx_loader_dx12.dll": "e2191d3c0828be45eb8affd4e3ec0378f2293adc345b772a7170edcf3b021ecb",
    "amd_fidelityfx_upscaler_dx12.dll": "aad4fccccb29084a655f9a4f9f613bd22c8c03fb4a0f8840148cc6543b4ccace",
}
PACKS = {
    "render-corrected.pack": "831e8dc47469ef33f24876ee872d10d627ab51813e4d2d15d8450cae59c5a782",
    "render-corrected-entries.bin": "c4f3817b0b32596f276289a61f272dbe485cc2934e9b75b6855781cc940b22f4",
    "render-steady.pack": "c0a7ad0506184b2ce5ce597943a8844eaa94b87d05fd859d2f40fa71bb75a7c3",
    "render-steady-entries.bin": "1e3cb61e54e6ecc444c51d8555cd77a57c7b4726be1bc9eb70bc5908b268ccec",
}
PAIR_FILES = {
    "steady": ("render-steady.pack", "render-steady-entries.bin"),
    "sunlock": ("render-corrected.pack", "render-corrected-entries.bin"),
}
PROFILE = {
    "LARP_PC_RENDER_CORRECTED": "1",
    "LARP_STEADY_REFLECTIONS": "1",
    "LARP_CLEAN_REFLECTIONS": "off",
    "LARP_PC_RENDER_RAYS": "1",
    "LARP_PC_RENDER_LEARN": "0",
    "LARP_NATIVE_PC_CONFIG": "1",
    "LARP_HAIR_TILE_SHADOWS": "0",
    "LARP_RAIN_FIX": "1",
    "LARP_WEATHER_FIX": "1",
    "LARP_DRAW_SCALE": "100%",
    "LARP_CROWD_DENSITY": "100%",
    "LARP_TRAFFIC_DENSITY": "100%",
    "LARP_UPSCALER": "dlss",
    "LARP_UPSCALER_SCALE": "quality",
    "LARP_RR": "on",
    "LARP_FRAME_GENERATION": "off",
    "LARP_FG_TARGET": "off",
    "LARP_FG_MIN_FPS": "off",
    "LARP_FRAME_CAP": "off",
    "LARP_FRAME_RATE": "auto",
    "LARP_VSYNC": "off",
    "LARP_REFLEX": "on",
    "LARP_HDR_TONEMAP": "game",
    "HUSTLER_UNPACK_REUSE": "1",
    "WRAITH_SHADING": "127",
    "WRAITH_PARALLAX": "0",
    "WRAITH_CHROME": "2",
    "WRAITH_TILE": "1",
    "WRAITH_SHELTER": "1",
    "WRAITH_READ_WORKERS": "6",
    "WRAITH_ROAD_TRAFFIC": "0",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fsr_directory(folder):
    """Validate the pinned FidelityFX 2.4.0 upscaling components without loading them."""
    folder = folder.resolve(strict=True)
    for name, expected in FSR_FILES.items():
        path = folder / name
        require(path.is_file() and not path.is_symlink(), f"Missing or redirected FSR component: {name}")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == expected,
                f"Use the supported FidelityFX 2.4.0 component: {name}")
    return folder


def check_binary(path: Path, *markers: bytes):
    """Compatibility hints only. Never load the DLL to inspect it."""
    data = path.read_bytes()
    require(data[:2] == b"MZ" and len(data) >= 64, f"Invalid image {path.name}")
    offset = struct.unpack_from("<I", data, 60)[0]
    require(data[offset:offset+6] == b"PE\0\0\x64\x86", f"Expected x64 image {path.name}")
    for name in markers:
        require(name + b"\0" in data, f"{path.name} lacks {name.decode()}")
    return data


def check_renderer(path):
    data = check_binary(path, b"hustler_start", b"WraithRoomWeight", b"WraithDaylightWeight")
    # Older builds share the room exports. Rust string literals for feature
    # switches have explicit lengths and need no trailing NUL.
    for name in (b"WRAITH_CHROME", b"WRAITH_TILE", b"WRAITH_READ_WORKERS", b"WRAITH_SHADING",
                 b"WRAITH_PARALLAX", b"WRAITH RR grid", b"WRAITH_FSR_MATERIAL"):
        require(name in data, f"{path.name} lacks {name.decode()}. Rebuild the WRAITH renderer.")


def verify(bin_dir, mods, installed=True):
    check_renderer(bin_dir / "hustler_game.dll")
    room = check_binary(mods / "WraithRoom.asi", b"WraithRoomWeight", b"WraithDaylightWeight")
    require(b"daylight collision probes enabled with ramp fallback" in room,
            "Active room plugin lacks ramp support")
    require("WRAITH_SHELTER".encode("utf-16le") in room, "Rebuild the room plugin for this renderer")
    for name, expected in PACKS.items():
        file = bin_dir / name
        require(file.is_file(), f"Missing {name}. Keep each pack and its index together.")
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        require(digest == expected, f"Unexpected {name}. Restore both files of the matching pair.")
    if installed:
        for file in [bin_dir / "larp.exe", mods / "ViceHook.dll",
                     bin_dir / "render.pack", bin_dir / "render-entries.bin"]:
            require(file.is_file(), f"Required local file is missing: {file.name}")
    print("WRAITH renderer and plugin markers present. Both shader packs and both indices match.")


def build(args):
    dll = args.dll.resolve(strict=True)
    sdk = args.sdk.resolve(strict=True)
    pack = args.pack.resolve(strict=True)
    dest = args.out.absolute()
    require(not os.path.lexists(dest), "Choose an output directory that does not exist")
    require(pack.name.lower() == "render.pack" and pack.with_name("render-entries.bin").is_file(),
            "Supply the stock render.pack with render-entries.bin beside it")
    require((sdk / "inc" / "natives.h").is_file(), "Supply the ViceHook SDK root")
    require(os.environ.get("VSCMD_ARG_TGT_ARCH", "").lower() == "x64",
            "Use the Visual Studio x64 Native Tools Command Prompt")
    check_renderer(dll)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        work = Path(temp)
        package = work / "update"
        bin_dir, mods = package / "bin", package / "mods"
        bin_dir.mkdir(parents=True)
        mods.mkdir()
        for builder, names in PAIR_FILES.items():
            folder = work / builder
            cmd = [sys.executable, "-B", ROOT / (builder + ".py"), "--pack", pack, "--out", folder]
            if args.dxc:
                cmd.extend(["--sdk", args.dxc.resolve(strict=True)])
            subprocess.run(cmd, check=True)
            require({item.name for item in folder.iterdir()} == set(names),
                    f"{builder} must produce exactly its own pack and index")
            for name in names:
                shutil.copyfile(folder / name, bin_dir / name)
        for name in ("Build-Room.cmd", "room.cpp", "room.h", "check.cpp"):
            shutil.copyfile(ROOT / "room" / name, work / name)
        # Keep all user paths out of the command string. The batch file
        # reads the SDK directory from the environment and builds in work.
        subprocess.run([os.environ["COMSPEC"], "/d", "/v:off", "/c", "Build-Room.cmd"],
                       cwd=work, env=dict(os.environ, VICEHOOK_SDK=str(sdk)), check=True)
        shutil.copyfile(work / "build" / "WraithRoom.asi", mods / "WraithRoom.asi")
        shutil.copyfile(dll, bin_dir / "hustler_game.dll")
        verify(bin_dir, mods, installed=False)
        # On Windows this rename also fails if another writer created dest.
        package.rename(dest)
    print(f"Staged six update files in {dest}. See renderer/DAYLIGHT.md for installation.")


# Keep the configured installation, controls, display calibration and profile.
# Leave test inputs, executable overrides and unlisted graphics switches out.
INHERIT = {
    "LARP_GAME_DIR", "LARP_CACHE_DIR", "LARP_CONSOLE", "LARP_DLSS_PATH",
    "LARP_MNK_BINDINGS", "LARP_MNK", "LARP_TRUEKEYS", "LARP_ULTRAWIDE",
    "LARP_RESOLUTION", "LARP_OUTPUT_SIZE", "LARP_HDR", "LARP_HDR_MAX_NITS",
    "LARP_HDR_PAPER_WHITE", "LARP_HDR_GAME_NITS", "LARP_PERF_OVERLAY",
    "LARP_LOG", "LARP_LOG_FILE", "LARP_PC_RESIZABLE_BAR", "LARP_GPU_UPLOAD_EXPERIMENTAL",
}


def check_stock(ini: Path):
    """Title fields and the separate neural pass have no environment override.

    Read every section like the host. Refuse a conflicting profile without
    touching its contents. An invalid late entry cannot undo a prior value.
    """
    conflicts = set()
    for line in ini.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith((";", "#", "[")) or "=" not in line:
            continue
        key, text = line.split("=", 1)
        key = key.strip().lower()
        value = text.split("#", 1)[0].split(";", 1)[0].strip().lower()
        if value == "default":
            conflicts.discard(key)
        elif key in {"neural_rendering", "frame_warp"}:
            if value in {"off", "0"}:
                conflicts.discard(key)
            else:
                conflicts.add(key)
        elif (key.endswith("_quality") or key.startswith("tex_lod_scale_")
              or key in {"hair_gpu_memory_budget", "grass_lod", "lod_scale", "small_cull_threshold"}):
            conflicts.add(key)
    require(not conflicts, "Reset these settings to default in your test profile first: "
            + ", ".join(sorted(conflicts)) + ". See DAYLIGHT.md.")


def child_environment(bin_dir, mods, data=None, game=None, *, fsr=None):
    require(os.environ.get("LARP_NO_MODS", "").strip() != "1",
            "The stock gameplay profile needs the room plugin. Mods are disabled in this shell.")
    # Match the portable and per-user fallback paths of the Windows host.
    if data is None:
        if os.environ.get("LARP_DATA_DIR"):
            data = bin_dir / os.environ["LARP_DATA_DIR"]
        elif (bin_dir / "data").is_dir():
            data = bin_dir / "data"
        else:
            require(os.environ.get("LOCALAPPDATA"), "Pass --data pointing to the host data root")
            data = Path(os.environ["LOCALAPPDATA"]) / "larp" / "data"
    data = data.resolve(strict=True)
    title = data / "7952987A"
    require((title / "settings.ini").is_file(),
            "Pass --data pointing to the existing data root containing the title folder")
    check_stock(title / "settings.ini")
    env = {k: v for k, v in os.environ.items()
           if k.upper() in INHERIT or not k.upper().startswith(("LARP_", "WRAITH_", "HUSTLER_"))}
    env.update(PROFILE, LARP_MODS_DIR=str(mods), LARP_DATA_DIR=str(data))
    if fsr is not None:
        env.update(LARP_UPSCALER="fsr", WRAITH_FSR_MATERIAL="1", LARP_RR="off", LARP_FSR_PATH=str(fsr_directory(fsr)))
    # Existing controls win. Select the supplied profile's bindings only when
    # no explicit bindings path was configured.
    if (title / "bindings.ini").is_file():
        env.setdefault("LARP_MNK_BINDINGS", str(title / "bindings.ini"))
    env.setdefault("LARP_MNK", "1")
    env.setdefault("LARP_TRUEKEYS", "0")
    if game is not None:
        game = game.resolve(strict=True)
        require(game.is_dir(), "Game path must be a directory")
        env["LARP_GAME_DIR"] = str(game)
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    stage = subs.add_parser("build", help="Build the plugin and sidecars into a fresh directory")
    stage.add_argument("--dll", required=True, type=Path, help="Patched hustler_game.dll")
    stage.add_argument("--sdk", required=True, type=Path, help="ViceHook SDK root")
    stage.add_argument("--pack", required=True, type=Path, help="Stock render.pack")
    stage.add_argument("--dxc", type=Path, help="SDK folder containing x64 dxc.exe")
    stage.add_argument("--out", required=True, type=Path, help="New staging directory")
    for action in ("check", "run"):
        command = subs.add_parser(action, help="Check a local installation" if action == "check"
                                  else "Check and start a configured local host")
        command.add_argument("--bin", required=True, type=Path, help="Directory containing larp.exe")
        command.add_argument("--mods", required=True, type=Path, help="Active ViceHook directory")
        command.add_argument("--data", type=Path, help="Existing data root containing the title folder")
        command.add_argument("--fsr", type=Path, metavar="FOLDER",
                             help="Select FSR Quality using a local FidelityFX 2.4.0 directory")
        if action == "run":
            command.add_argument("--game", type=Path, help="Optional game directory override")
    args = parser.parse_args()
    if sys.platform != "win32" or struct.calcsize("P") != 8:
        parser.error("Use 64-bit Python on Windows")
    try:
        if args.action == "build":
            build(args)
            return
        bin_dir = args.bin.resolve(strict=True)
        mods = args.mods.resolve(strict=True)
        verify(bin_dir, mods)
        if args.action == "check" and args.data is None:
            if args.fsr is not None:
                fsr_directory(args.fsr)
            print("Files only. Add --data to check the gameplay profile.")
            return
        env = child_environment(bin_dir, mods, args.data, getattr(args, "game", None), fsr=args.fsr)
        mode = "FSR Quality, RR off" if args.fsr is not None else "DLSS Quality, RR on"
        print(f"Stock gameplay profile checked. Requested {mode}, frame generation off. Saved settings unchanged.")
        if args.action == "run":
            child = subprocess.Popen([str(bin_dir / "larp.exe")], cwd=bin_dir, env=env)
            print(f"Started WRAITH host process {child.pid}")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"WRAITH update failed: {error}\n")


if __name__ == "__main__":
    main()
