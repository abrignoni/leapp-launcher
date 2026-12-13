""" Settings and the history shared with the LEAPPs, in a private folder. """

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from launcher import store


class StoreTest(unittest.TestCase):
    """ The shared files. """

    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        patch = mock.patch.dict(os.environ, {"LEAPP_LAUNCHER_HOME": home.name})
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name, data):
        """ Put a file in the shared folder. """
        (self.home / name).write_text(data if isinstance(data, str) else json.dumps(data))

    def test_switch_keeps_everything_else(self):
        before = {"schema_version": 7, "appearance": {"aleapp": "light"}, "run_history_limit": 3, "other": 1}
        self.write("settings.json", before)
        store.set_history(True)
        self.assertTrue(store.history_on())
        self.assertEqual(json.loads((self.home / "settings.json").read_text()),
                         {**before, "history_enabled": True, "path_history_limit": 10})
        self.assertEqual([p.name for p in self.home.iterdir()], ["settings.json"])

    def test_damaged_settings_are_not_overwritten(self):
        self.write("settings.json", "{broken")
        with self.assertRaises(ValueError):
            store.set_history(True)
        self.assertEqual((self.home / "settings.json").read_text(), "{broken")

    def test_runs(self):
        self.write("history.json", {"runs": [
            {"leapp_id": "ileapp", "lava_file_path": "/a/_lava_data.lava", "recorded_at": "2026-12-13T15:00:00Z"},
            {"leapp_id": "aleapp", "lava_file_path": "/b/x.lava", "recorded_at": "nonsense"}, "bad", {}]})
        self.assertEqual(store.recent_runs(), [])  # the history is off
        store.set_history(True)
        runs = store.recent_runs()
        self.assertEqual([run[0] for run in runs], ["ileapp", "aleapp"])
        self.assertEqual(runs[0][2], datetime(2026, 12, 13, 15, tzinfo=timezone.utc))
        self.assertIsNone(runs[1][2])

    def test_names(self):
        report = self.home / "Report folder"
        report.mkdir()
        lava = report / "_lava_data.lava"
        self.assertIsNone(store.report_name(lava))
        for data, name in (({"case_data": {"Case Number": " 12 "}}, "12"), ({"case_data": {}}, "Report folder"),
                           ({"a": 1}, "Report folder"), ([], "Report folder")):
            lava.write_text(json.dumps(data))
            self.assertEqual(store.report_name(lava), name)
        lava.write_text(json.dumps({"param_input": "Case 7", "case_data": {}}))
        self.assertEqual(store.report_name(lava, "gleapp"), "Case 7")
        self.assertEqual(store.report_name(lava, "ileapp"), "Report folder")

    def test_times(self):
        now = datetime(2026, 12, 13, 0, 5).astimezone()
        self.assertEqual(store.describe_time(now - timedelta(minutes=4), now), "Today, 00:01")
        self.assertEqual(store.describe_time(now - timedelta(minutes=6), now), "Yesterday, 23:59")
        self.assertEqual(store.describe_time(now - timedelta(days=5), now), "8 December")
        self.assertEqual(store.describe_time(now - timedelta(days=365), now), "13 December 2025")
        self.assertEqual(store.describe_time(None, now), "Time not recorded")

    def test_own_settings(self):
        store.put("appearance", "light")
        store.put("folder", "/x")
        self.assertEqual((store.get("appearance"), store.tools_folder()), ("light", Path("/x")))


if __name__ == "__main__":
    unittest.main()
