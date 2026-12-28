"""Synthetic daylight-launcher tests. No installed game or SDK required."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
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
        for name in ["larp.exe", "render.pack", "render-entries.bin", *daylight.PACKS]:
            (self.host / name).write_bytes(b"test")
        (self.mods / "ViceHook.dll").touch()
        markers = b"WraithDaylightWeight\0WraithRoomWeight\0"
        fake = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0\x64\x86" + markers
        (self.host / "hustler_game.dll").write_bytes(fake + b"hustler_start\0")
        (self.mods / "WraithRoom.asi").write_bytes(fake)
        hashes = {name: hashlib.sha256(b"test").hexdigest() for name in daylight.PACKS}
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
        with patch.dict(os.environ, {"LARP_PC_RENDER_CORRECTED": "0", "LARP_CACHE_DIR": "test"}):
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
        self.assertEqual(env["LARP_CLEAN_REFLECTIONS"], "medium")
        self.assertEqual(env["WRAITH_CHROME"], "1")

    @patch("daylight.subprocess.Popen")
    def test_rejects_mixed_versions(self, start):
        with patch.object(sys, "stderr"):
            for name in [*daylight.PACKS, "hustler_game.dll", "render-corrected-entries.bin"]:
                with self.subTest(name=name):
                    target = self.host / name
                    old = target.read_bytes() if target.exists() else None
                    target.write_bytes(b"wrong")
                    with self.assertRaises(SystemExit) as error:
                        self.invoke("run")
                    self.assertEqual(error.exception.code, 1)
                    if old is not None:
                        target.write_bytes(old)
                    else:
                        target.unlink()
            (self.mods / "WraithRoom.asi").unlink()
            with self.assertRaises(SystemExit):
                self.invoke("run")
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
