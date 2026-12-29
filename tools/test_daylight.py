"""Synthetic daylight-launcher tests. No installed game or SDK required."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "renderer"))
try:
    import daylight
finally:
    sys.path.pop(0)


class LaunchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.host = self.root / "host folder"
        self.mods = self.root / "active mods"
        self.host.mkdir()
        self.mods.mkdir()
        self.data = self.root / "existing data"
        self.title = self.data / "7952987A"
        self.title.mkdir(parents=True)
        self.ini = self.title / "settings.ini"
        self.ini.write_text("neural_rendering = off\n", encoding="utf-8")
        (self.title / "bindings.ini").write_text("custom bindings")
        (self.title / "saves").mkdir()
        (self.title / "saves" / "test").write_text("original save")
        self.enter_patch(patch.dict(os.environ, {"LARP_DATA_DIR": str(self.data)}, clear=True))
        for name in ["larp.exe", "render.pack", "render-entries.bin", *daylight.PACKS]:
            (self.host / name).write_bytes(name.encode())
        (self.mods / "ViceHook.dll").touch()
        markers = b"WraithDaylightWeight\0WraithRoomWeight\0"
        fake = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0\x64\x86" + markers
        self.previous = fake + b"hustler_start\0WRAITH_CHROME/WRAITH_READ_WORKERS/"
        (self.host / "hustler_game.dll").write_bytes(self.previous + b"WRAITH_PARALLAX/WRAITH_SHADING/WRAITH_TILEnext/WRAITH RR grid/WRAITH_FSR_MATERIAL")
        (self.mods / "WraithRoom.asi").write_bytes(fake + b"daylight collision probes enabled with ramp fallback"
            + "WRAITH_SHELTER".encode("utf-16le"))
        hashes = {name: hashlib.sha256(name.encode()).hexdigest() for name in daylight.PACKS}
        self.enter_patch(patch.dict(daylight.PACKS, hashes))
        self.enter_patch(patch.object(sys, "platform", "win32"))

    def enter_patch(self, ctx):
        self.addCleanup(ctx.stop)
        return ctx.start()

    def invoke(self, action, *extra):
        with patch.object(sys, "argv", ["daylight.py", action, "--bin", str(self.host),
                                       "--mods", str(self.mods), *extra]):
            daylight.main()

    @patch("daylight.subprocess.Popen")
    def test_check_does_not_start_host(self, start):
        self.invoke("check")
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_child_only(self, start):
        with patch.dict(os.environ, {"LARP_PC_RENDER_CORRECTED": "0", "LARP_CACHE_DIR": "test",
                                     "WRAITH_TILE": "0", "WRAITH_READ_WORKERS": "8", "WRAITH_ROAD_TRAFFIC": "0",
                                     "LARP_PC_RENDER_SWAP": "earlier test"}):
            before = dict(os.environ)
            self.invoke("run", "--game", str(self.root))
            self.assertEqual(dict(os.environ), before)
        start.assert_called_once()
        args, kwargs = start.call_args
        self.assertEqual(args, ([str(self.host / "larp.exe")],))
        self.assertEqual(kwargs["cwd"], self.host)
        env = kwargs["env"]
        self.assertEqual(env["LARP_MODS_DIR"], str(self.mods))
        self.assertEqual(env["LARP_GAME_DIR"], str(self.root))
        self.assertEqual(env["LARP_CACHE_DIR"], "test")
        self.assertEqual(env["LARP_STEADY_REFLECTIONS"], "1")
        self.assertEqual(env["LARP_PC_RENDER_CORRECTED"], "1")
        self.assertEqual(env["LARP_CLEAN_REFLECTIONS"], "off")
        self.assertEqual(env["WRAITH_CHROME"], "2")
        self.assertEqual(env["WRAITH_TILE"], "1")
        self.assertEqual(env["WRAITH_SHELTER"], "1")
        self.assertEqual(env["WRAITH_READ_WORKERS"], "6")
        self.assertEqual(env["WRAITH_ROAD_TRAFFIC"], "0")
        self.assertEqual(env["WRAITH_SHADING"], "127")
        self.assertEqual(env["WRAITH_PARALLAX"], "0")
        self.assertEqual(env["LARP_MNK_BINDINGS"], str(self.title / "bindings.ini"))
        self.assertEqual(env["LARP_FRAME_GENERATION"], "off")
        self.assertEqual(env["LARP_RR"], "on")
        self.assertEqual(env["LARP_UPSCALER_SCALE"], "quality")
        self.assertEqual(env["LARP_HDR_TONEMAP"], "game")
        for key in ("LARP_DRAW_SCALE", "LARP_CROWD_DENSITY", "LARP_TRAFFIC_DENSITY"):
            self.assertEqual(env[key], "100%")
        self.assertNotIn("LARP_PC_RENDER_SWAP", env)

    @patch("daylight.subprocess.Popen")
    def test_fsr_preserves_rays_without_rr_and_never_changes_default(self, start):
        folder = self.root / "test fsr"
        folder.mkdir()
        expected = {}
        for name in daylight.FSR_FILES:
            (folder / name).write_bytes(name.encode())
            expected[name] = hashlib.sha256(name.encode()).hexdigest()
        with patch.object(daylight, "FSR_FILES", expected):
            self.invoke("run", "--data", str(self.data), "--fsr", str(folder))
        env = start.call_args.kwargs["env"]
        self.assertEqual(env["LARP_UPSCALER"], "fsr")
        self.assertEqual(env["WRAITH_FSR_MATERIAL"], "1")
        self.assertEqual(env["LARP_UPSCALER_SCALE"], "quality")
        self.assertEqual(env["LARP_FSR_PATH"], str(folder))
        self.assertEqual(env["LARP_RR"], "off")
        self.assertEqual(env["LARP_FRAME_GENERATION"], "off")
        self.assertEqual(env["LARP_PC_RENDER_RAYS"], "1")
        self.invoke("run", "--data", str(self.data))
        self.assertEqual(start.call_args.kwargs["env"]["LARP_UPSCALER"], "dlss")
        self.assertNotIn("LARP_FSR_PATH", start.call_args.kwargs["env"])
        self.assertNotIn("WRAITH_FSR_MATERIAL", start.call_args.kwargs["env"])

    @patch("daylight.subprocess.Popen")
    def test_fsr_rejects_wrong_or_incomplete_libraries(self, start):
        with patch.object(sys, "stderr"):
            for action in ("check","run"):
                with self.assertRaises(SystemExit):
                    self.invoke(action, "--fsr", str(self.root))
                for name in daylight.FSR_FILES:
                    (self.root / name).write_bytes(b"wrong")
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_explicit_data_keeps_controls_display_mods_and_saves(self, start):
        (self.mods / "custom.asi").write_bytes(b"local")
        local = {"LARP_MNK_BINDINGS": str(self.root / "keys.ini"), "LARP_HDR": "on",
                 "LARP_RESOLUTION": "2560x1440", "LARP_TRUEKEYS": "1", "LARP_MNK": "0"}
        files = {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        stale = {"WRAITH_TRACE_DIR": "ignored", "LARP_INPUT_SCRIPT": "ignored",
                 "LARP_DATA_DIR": "unused", "WRAITH_ROAD_TRAFFIC": "1"}
        with patch.dict(os.environ, dict(local, **stale)):
            self.invoke("run", "--data", str(self.data))
        env = start.call_args.kwargs["env"]
        self.assertEqual(env["LARP_DATA_DIR"], str(self.data))
        self.assertEqual({k: env[k] for k in local}, local)
        self.assertNotIn("WRAITH_TRACE_DIR", env)
        self.assertNotIn("LARP_INPUT_SCRIPT", env)
        self.assertEqual(env["WRAITH_ROAD_TRAFFIC"], "0")
        self.assertEqual(files, {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()})

    @patch("daylight.subprocess.Popen")
    def test_conflicting_ini_or_missing_data_never_launch(self, start):
        with patch.object(sys, "stderr"):
            for key in ("lighting_quality", "bvh_quality", "water_quality", "hair_gpu_memory_budget",
                        "lod_scale", "neural_rendering", "frame_warp"):
                with self.subTest(key=key):
                    value = "on" if key in ("neural_rendering", "frame_warp") else "ultra"
                    raw = f"\ufeff[untested]\n{key} = {value} ; local\n".encode()
                    self.ini.write_bytes(raw)
                    for action in ("check", "run"):
                        with self.assertRaises(SystemExit):
                            self.invoke(action, "--data", str(self.data))
                    self.assertEqual(self.ini.read_bytes(), raw)
            with self.assertRaises(SystemExit):
                self.invoke("run", "--data", str(self.title))
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_profile_check_and_portable_data(self, start):
        self.ini.write_text("lighting_quality = high\nlighting_quality = default\n"
                            "neural_rendering = on\nneural_rendering = off # local\n")
        self.invoke("check", "--data", str(self.data))
        start.assert_not_called()
        self.data.rename(self.host / "data")
        with patch.dict(os.environ, {}, clear=True):
            self.invoke("run")
        self.assertEqual(start.call_args.kwargs["env"]["LARP_DATA_DIR"], str(self.host / "data"))

    @patch("daylight.subprocess.Popen")
    def test_old_plugin_and_no_mod_guard(self, start):
        with patch.object(sys, "stderr"):
            with patch.dict(os.environ, {"LARP_NO_MODS": "1"}), self.assertRaises(SystemExit):
                self.invoke("run")
            plugin = self.mods / "WraithRoom.asi"
            plugin.write_bytes(plugin.read_bytes().replace(b"with ramp fallback", b""))
            with self.assertRaises(SystemExit):
                self.invoke("run")
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_rejects_mixed_versions(self, start):
        with patch.object(sys, "stderr"):
            for name in [*daylight.PACKS, "hustler_game.dll"]:
                with self.subTest(name=name):
                    target = self.host / name
                    old = target.read_bytes()
                    target.write_bytes(b"wrong")
                    with self.assertRaises(SystemExit) as error:
                        self.invoke("run")
                    self.assertEqual(error.exception.code, 1)
                    target.write_bytes(old)
            (self.mods / "WraithRoom.asi").unlink()
            with self.assertRaises(SystemExit):
                self.invoke("run")
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_rejects_older_renderer_with_the_same_room_exports(self, start):
        dll = self.host / "hustler_game.dll"
        current = dll.read_bytes()
        for name in (b"WRAITH_TILE", b"WRAITH_PARALLAX", b"WRAITH_SHADING", b"WRAITH_READ_WORKERS", b"WRAITH_CHROME"):
            with self.subTest(name=name), patch.object(sys, "stderr"):
                dll.write_bytes(current.replace(name, b""))
                with self.assertRaises(SystemExit):
                    self.invoke("run")
        start.assert_not_called()

    @patch("daylight.subprocess.Popen")
    def test_partial_rollback_is_rejected_without_repairing_files(self, start):
        index = self.host / "render-corrected-entries.bin"
        index.unlink()
        snapshot = {p: p.read_bytes() for p in self.host.iterdir()}
        with patch.object(sys, "stderr"), self.assertRaises(SystemExit):
            self.invoke("run")
        self.assertEqual({p: p.read_bytes() for p in self.host.iterdir()}, snapshot)
        start.assert_not_called()

    def fake_build(self, missing_index=False):
        sdk = self.root / "sdk"
        (sdk / "inc").mkdir(parents=True)
        (sdk / "inc" / "natives.h").touch()
        room = self.root / "reflections" / "room"
        room.mkdir(parents=True)
        for name in ("Build-Room.cmd", "room.cpp", "room.h", "check.cpp"):
            (room / name).touch()
        self.enter_patch(patch.object(daylight, "ROOT", room.parent))
        self.enter_patch(patch.dict(os.environ, {"VSCMD_ARG_TGT_ARCH": "x64", "COMSPEC": "cmd.exe"}))

        def run(cmd, **kwargs):
            self.assertTrue(kwargs["check"])
            if cmd[-1] == "Build-Room.cmd":
                folder = kwargs["cwd"] / "build"
                folder.mkdir()
                (folder / "WraithRoom.asi").write_bytes((self.mods / "WraithRoom.asi").read_bytes())
                return
            builder = Path(cmd[2]).stem
            folder = Path(cmd[cmd.index("--out") + 1])
            folder.mkdir()
            for name in daylight.PAIR_FILES[builder]:
                if not (missing_index and name == "render-corrected-entries.bin"):
                    (folder / name).write_bytes(name.encode())

        self.enter_patch(patch.object(daylight.subprocess, "run", side_effect=run))
        return SimpleNamespace(dll=self.host / "hustler_game.dll", sdk=sdk, dxc=None,
                               pack=self.host / "render.pack", out=self.root / "fresh update")

    def test_build_stages_two_pairs_and_preserves_existing_destination(self):
        args = self.fake_build()
        daylight.build(args)
        files = {p.relative_to(args.out).as_posix(): p.read_bytes()
                 for p in args.out.rglob("*") if p.is_file()}
        self.assertEqual(set(files), {"bin/hustler_game.dll", "mods/WraithRoom.asi",
                                      "bin/render-steady.pack", "bin/render-steady-entries.bin",
                                      "bin/render-corrected.pack", "bin/render-corrected-entries.bin"})
        with self.assertRaises(ValueError):
            daylight.build(args)
        for name, data in files.items():
            self.assertEqual((args.out / name).read_bytes(), data)

    def test_partial_builder_output_never_reaches_destination(self):
        args = self.fake_build(missing_index=True)
        with self.assertRaisesRegex(ValueError, "sunlock must produce"):
            daylight.build(args)
        self.assertFalse(args.out.exists())


if __name__ == "__main__":
    unittest.main()
