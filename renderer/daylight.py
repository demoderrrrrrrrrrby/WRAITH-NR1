"""Stage, check or launch the WRAITH NR1 daylight update on Windows x64.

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
PACKS = {
    "render-corrected.pack": "78bc21938f0b59264a85121bd1def5505370f81f7feb4d376c766d465f828694",
    "render-steady.pack": "2148ae5a294334d0b5fbcb87ef8f24e705a43b3e46b7da6c80ae3ecff08f8387",
    "render-steady-entries.bin": "d2caabeebc74afb2445e37e3662d40d98a935f4a4e2a85a0af58bf3efd462220",
}
PROFILE = {
    "LARP_PC_RENDER_CORRECTED": "1",
    "LARP_STEADY_REFLECTIONS": "1",
    "LARP_CLEAN_REFLECTIONS": "medium",
    "WRAITH_CHROME": "1",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def check_binary(path: Path, *markers: bytes):
    """Compatibility hints only. Never load the DLL to inspect it."""
    data = path.read_bytes()
    require(data[:2] == b"MZ" and len(data) >= 64, f"Invalid image {path.name}")
    offset = struct.unpack_from("<I", data, 60)[0]
    require(data[offset:offset+6] == b"PE\0\0\x64\x86", f"Expected x64 image {path.name}")
    for name in markers:
        require(name + b"\0" in data, f"{path.name} lacks {name.decode()}")


def check_renderer(path):
    check_binary(path, b"hustler_start", b"WraithRoomWeight", b"WraithDaylightWeight")


def verify(bin_dir, mods, installed=True):
    check_renderer(bin_dir / "hustler_game.dll")
    check_binary(mods / "WraithRoom.asi", b"WraithRoomWeight", b"WraithDaylightWeight")
    for name, expected in PACKS.items():
        digest = hashlib.sha256((bin_dir / name).read_bytes()).hexdigest()
        require(digest == expected, f"Unexpected shader file {name}")
    require(not (bin_dir / "render-corrected-entries.bin").exists(),
            "A conflicting corrected index exists. Use a separate clean test installation.")
    if installed:
        for file in [bin_dir / "larp.exe", mods / "ViceHook.dll",
                     bin_dir / "render.pack", bin_dir / "render-entries.bin"]:
            require(file.is_file(), f"Required local file is missing: {file.name}")
    print("Daylight renderer and plugin markers present. All three shader files match.")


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
        for builder in ("steady", "sky"):
            folder = work / builder
            cmd = [sys.executable, "-B", ROOT / (builder + ".py"), "--pack", pack, "--out", folder]
            if args.dxc:
                cmd.extend(["--sdk", args.dxc.resolve(strict=True)])
            subprocess.run(cmd, check=True)
            for item in folder.iterdir():
                require(item.name in PACKS, "Unexpected shader output")
                shutil.copyfile(item, bin_dir / item.name)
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
    print(f"Staged five update files in {dest}. See renderer/DAYLIGHT.md for installation.")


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
        if args.action == "run":
            env = dict(os.environ, **PROFILE, LARP_MODS_DIR=str(mods))
            if args.game:
                game = args.game.resolve(strict=True)
                require(game.is_dir(), "Game path must be a directory")
                env["LARP_GAME_DIR"] = str(game)
            child = subprocess.Popen([str(bin_dir / "larp.exe")], cwd=bin_dir, env=env)
            print(f"Started WRAITH host process {child.pid}")
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Daylight update failed: {error}\n")


if __name__ == "__main__":
    main()
