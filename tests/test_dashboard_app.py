"""Headless Streamlit AppTest suite for dashboard/app.py (Phase 6 Task 3)."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from backend import BinStatus

_APP_PATH = str(Path(__file__).resolve().parent.parent / "dashboard" / "app.py")


class TestDashboardApp(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self._env_patch = mock.patch.dict(
            os.environ,
            {"SQLITE_DB_PATH": str(Path(self._tmpdir.name) / "test_app.db")},
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._tmpdir.cleanup()

    def _load(self) -> AppTest:
        at = AppTest.from_file(_APP_PATH)
        at.run()
        return at

    def test_initial_load_no_exceptions_no_auto_sample_and_banner(self) -> None:
        at = self._load()
        self.assertFalse(at.exception)
        self.assertEqual(len(at.session_state["latest_snapshots"]), 0)

        # Simulation-only indicator must be visible.
        info_titles = [getattr(i, "title", "") for i in at.info]
        info_bodies = [i.value for i in at.info]
        self.assertTrue(
            any("SIMULATION ONLY" in t or "SIMULATION ONLY" in b for t, b in zip(info_titles, info_bodies))
        )

        # Expected KPI labels must exist.
        metric_labels = {m.label for m in at.metric}
        for label in ("Total bins", "NORMAL", "WARNING", "FULL", "UNKNOWN"):
            self.assertIn(label, metric_labels)

    def test_manual_sample_renders_all_four_statuses_and_na_for_unknown(self) -> None:
        at = self._load()
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()

        self.assertFalse(at.exception)
        snaps = at.session_state["latest_snapshots"]
        self.assertEqual(len(snaps), 4)
        self.assertEqual(
            [s.status for s in snaps],
            [BinStatus.NORMAL, BinStatus.WARNING, BinStatus.FULL, BinStatus.UNKNOWN],
        )

        # Unknown bin must show N/A rather than 0%.
        metric_values = [m.value for m in at.metric]
        self.assertIn("N/A", metric_values)
        self.assertTrue(len(at.error) >= 1)
        # Live overview + per-bin operational summary + historical telemetry + historical notifications.
        self.assertEqual(len(at.dataframe), 4)

    def test_ordinary_rerun_keeps_snapshots_and_single_adapter(self) -> None:
        at = self._load()
        adapter_ref = at.session_state["dashboard_adapter"]
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()

        first_snaps = at.session_state["latest_snapshots"]
        # Ordinary rerun must NOT sample or replace adapter instance.
        at.run()
        self.assertFalse(at.exception)
        self.assertIs(at.session_state["dashboard_adapter"], adapter_ref)
        self.assertEqual(at.session_state["latest_snapshots"], first_snaps)

    def test_auto_refresh_defaults_off_and_interval_is_bounded(self) -> None:
        at = self._load()
        self.assertEqual(len(at.toggle), 1)
        self.assertFalse(at.toggle[0].value)

        self.assertEqual(len(at.number_input), 1)
        ni = at.number_input[0]
        self.assertEqual(ni.min, 1)
        self.assertEqual(ni.max, 60)

    def test_reset_pipeline_history_button_does_not_sample(self) -> None:
        at = self._load()
        sample_btn = next(b for b in at.button if "Sample / refresh" in b.label)
        sample_btn.click().run()
        before = at.session_state["latest_snapshots"]

        reset_btn = next(b for b in at.button if "Reset pipeline history" in b.label)
        reset_btn.click().run()

        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["latest_snapshots"], before)

    def test_enabling_auto_refresh_toggle_runs_without_exception(self) -> None:
        at = self._load()
        at.toggle[0].set_value(True).run()
        self.assertFalse(at.exception)
        # Note: real wall-clock @st.fragment(run_every=...) cadence requires manual browser verification.
        self.assertEqual(len(at.session_state["latest_snapshots"]), 4)


if __name__ == "__main__":
    unittest.main()
