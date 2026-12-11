import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import players  # noqa: E402


def chosen(choice, *, wsl, wslg, powershell, paplay="/env/bin/paplay", pulse_env=False):
    """Which player class make_player picks, without starting any process."""
    paths = {players.WSLG_PULSE: wslg, players.POWERSHELL: powershell}
    environ = {"PULSE_SERVER": "unix:/x"} if pulse_env else {}
    with mock.patch.object(players, "is_wsl", return_value=wsl), \
            mock.patch.object(players, "paplay_binary", return_value=paplay), \
            mock.patch.object(players.os.path, "exists", side_effect=lambda p: paths.get(p, False)), \
            mock.patch.dict(players.os.environ, environ, clear=True), \
            mock.patch.object(players, "WindowsPlayer", lambda *a: "windows"), \
            mock.patch.object(players, "PaplayPlayer", lambda *a: "paplay"):
        return players.make_player(choice, "/env", None, None)


class MakePlayerTest(unittest.TestCase):
    def test_auto_prefers_paplay_on_linux(self):
        self.assertEqual(chosen("auto", wsl=False, wslg=False, powershell=False), "paplay")

    def test_auto_prefers_paplay_on_wslg(self):
        self.assertEqual(chosen("auto", wsl=True, wslg=True, powershell=True), "paplay")

    def test_auto_uses_windows_on_wsl_without_a_sound_server(self):
        self.assertEqual(chosen("auto", wsl=True, wslg=False, powershell=True), "windows")

    def test_auto_uses_paplay_on_wsl_with_pulse_server_set(self):
        self.assertEqual(chosen("auto", wsl=True, wslg=False, powershell=True, pulse_env=True), "paplay")

    def test_explicit_choice_wins(self):
        self.assertEqual(chosen("windows", wsl=True, wslg=True, powershell=True), "windows")

    def test_missing_paplay_is_an_error(self):
        with self.assertRaises(RuntimeError):
            chosen("paplay", wsl=False, wslg=False, powershell=False, paplay=None)


if __name__ == "__main__":
    unittest.main()
