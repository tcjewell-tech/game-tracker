import unittest

import gametracker as gt


class GameTrackerTest(unittest.TestCase):
    def test_game_for_longest_prefix_case_insensitive(self):
        folders = {gt.norm(r"M:\Battle.net"): "Battle.net", gt.norm(r"M:\Battle.net\Overwatch"): "Overwatch",
                   gt.norm(r"M:\StarCraft II"): "StarCraft II"}
        self.assertEqual(gt.game_for(r"m:\battle.net\overwatch\Overwatch.exe", folders), "Overwatch")
        self.assertEqual(gt.game_for(r"m:/battle.net/overwatch/Overwatch.exe", folders), "Overwatch")
        self.assertEqual(gt.game_for(r"M:\StarCraft II\Versions\SC2_x64.exe", folders), "StarCraft II")
        self.assertIsNone(gt.game_for(r"M:\StarCraft II Editor\x.exe", folders))  # prefix of name, not folder
        self.assertIsNone(gt.game_for(r"C:\Windows\explorer.exe", folders))
        self.assertIsNone(gt.game_for(r"M:\StarCraft II\SC2.exe", {}))

    def test_running_exes_matches_enum_and_caches(self):
        from unittest import mock
        with gt._proc_lock:
            gt._proc_cache.clear()
        first = set(gt.running_exes())
        self.assertTrue(first)
        # Warm call should hit cache and match the EnumProcesses fallback closely
        with mock.patch.object(gt, "_exe_for_pid", wraps=gt._exe_for_pid) as spy:
            second = set(gt.running_exes())
            self.assertLess(spy.call_count, max(5, len(first) // 2))
        enum_set = set(gt._running_exes_enum())
        # Our own python.exe must appear in both snapshots
        import sys
        self.assertIn(sys.executable, second)
        self.assertIn(sys.executable, enum_set)

    def test_running_exes_falls_back_on_ntquery_error(self):
        from unittest import mock
        with mock.patch.object(gt.ntdll, "NtQuerySystemInformation", return_value=0xC0000001), \
                mock.patch.object(gt, "_running_exes_enum", return_value=[r"C:\fallback.exe"]) as fb:
            self.assertEqual(gt.running_exes(), [r"C:\fallback.exe"])
            fb.assert_called_once()

    def test_gui_tick_skips_redundant_tray_updates(self):
        import types
        from unittest import mock
        fake_pystray = types.ModuleType("pystray")
        fake_pystray.Icon = object
        fake_pystray.Menu = object
        fake_pystray.MenuItem = object
        fake_pil = types.ModuleType("PIL")
        fake_pil.Image = types.SimpleNamespace(new=lambda *a, **kw: None)
        fake_pil.ImageDraw = types.SimpleNamespace(Draw=lambda *a, **kw: types.SimpleNamespace(ellipse=lambda *a, **kw: None))
        with mock.patch.dict("sys.modules", {"pystray": fake_pystray, "PIL": fake_pil}):
            import importlib
            import gui
            importlib.reload(gui)

        app = object.__new__(gui.App)
        app.stop = object()
        app._last_playing = "no game running"
        calls = []
        app.ui = lambda fn, *args: calls.append((fn, args))
        app.status = mock.Mock()
        app.status_label = mock.Mock()
        app.tray = types.SimpleNamespace(title="Game Tracker: no game running")

        # Unchanged idle tick: no UI dispatch
        app.tick(set(), app.stop)
        self.assertEqual(calls, [])

        # Game starts: dispatches once, then unchanged repeat tick skips
        app.tick({"StarCraft II"}, app.stop)
        self.assertEqual(len(calls), 1)
        fn, args = calls.pop()
        fn(*args)
        self.assertEqual(app.tray.title, "Game Tracker: StarCraft II")
        app.tick({"StarCraft II"}, app.stop)
        self.assertEqual(calls, [])

        # Stale watcher thread stop token is ignored
        app.tick({"Other Game"}, object())
        self.assertEqual(calls, [])

    def test_steam_parsers(self):
        vdf = '"libraryfolders" { "0" { "path" "C:\\\\Program Files (x86)\\\\Steam" } "1" { "path" "D:\\\\SteamLibrary" } }'
        self.assertEqual(gt.steam_libraries(vdf), [r"C:\Program Files (x86)\Steam", r"D:\SteamLibrary"])
        acf = '"AppState" { "appid" "730" "name" "Counter-Strike 2" "installdir" "Counter-Strike Global Offensive" }'
        self.assertEqual(gt.steam_app(acf), ("Counter-Strike 2", "Counter-Strike Global Offensive"))

    def test_parse_extras(self):
        self.assertEqual(gt.parse_extras("# comment\nRetroArch = C:\\RetroArch\n\n"), {gt.norm(r"C:\RetroArch"): "RetroArch"})

    def test_daily_hours(self):
        rows = [("2026-11-09T20:00:00", "A", 1800), ("2026-11-09T20:30:00", "A", 1800), ("2026-11-10T01:00:00", "B", 60)]
        out = gt.daily_hours(rows)
        self.assertEqual(out["2026-11-09"]["A"], 1.0)
        self.assertAlmostEqual(out["2026-11-10"]["B"], 1 / 60)

    def test_watch_stops_and_records(self):
        import os, tempfile, threading
        from unittest import mock
        stop, ticks = threading.Event(), []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(gt, "DB", os.path.join(d, "t.db")), \
                mock.patch.object(gt, "discover_games", lambda: {gt.norm(r"M:\StarCraft II"): "StarCraft II"}), \
                mock.patch.object(gt, "running_exes", lambda: [r"M:\StarCraft II\SC2.exe"] * 2):
            gt.watch(5, stop, lambda g: (ticks.append(g), stop.set()))
            db = gt.open_db()
            rows = db.execute("SELECT game, secs FROM samples").fetchall()
            db.close()
        self.assertEqual(ticks, [{"StarCraft II"}])
        self.assertEqual(rows, [("StarCraft II", 5)])  # two processes, one sample


if __name__ == "__main__":
    unittest.main()
