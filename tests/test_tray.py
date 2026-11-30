"""Tests for portguard-tray without GTK. tests/run.sh runs them: python3 -B -m unittest tests/test_tray.py"""

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

TRAY = pathlib.Path(__file__).resolve().parent.parent / "portguard-tray"
_loader = importlib.machinery.SourceFileLoader("portguard_tray", str(TRAY))
_spec = importlib.util.spec_from_loader(_loader.name, _loader)
assert _spec is not None
tray = importlib.util.module_from_spec(_spec)
_loader.exec_module(tray)

NOW = 1_800_000_000.0
FRESH = NOW - 30
ALERT = "TCP port 7777 (192.0.2.10) was reachable from the network; new connections to it are now dropped"


def clock(t: float) -> str:
    return time.strftime(tray.CLOCK, time.localtime(t))


class Status(unittest.TestCase):
    def test_ok_when_started_recently_without_alerts(self) -> None:
        self.assertEqual(
            tray.status(FRESH, NOW, []),
            (tray.ICON_OK, [f"Last run started: {clock(FRESH)}"]),
        )

    def test_alerted_lists_the_alerts(self) -> None:
        self.assertEqual(
            tray.status(FRESH, NOW, [ALERT]),
            (tray.ICON_ALERTED, [f"Last run started: {clock(FRESH)}", ALERT]),
        )

    def test_unreadable_journal_is_an_alert(self) -> None:
        self.assertEqual(
            tray.status(FRESH, NOW, None),
            (
                tray.ICON_ALERTED,
                [f"Last run started: {clock(FRESH)}", tray.TEXT_UNREADABLE],
            ),
        )

    def test_still_running_at_the_stale_limit(self) -> None:
        self.assertEqual(
            tray.status(NOW - tray.STALE_AFTER_S, NOW, [])[0], tray.ICON_OK
        )

    def test_stopped_past_the_stale_limit_keeps_the_alerts(self) -> None:
        old = NOW - tray.STALE_AFTER_S - 1
        self.assertEqual(
            tray.status(old, NOW, [ALERT]),
            (
                tray.ICON_STOPPED,
                [f"Not running. Last run started: {clock(old)}", ALERT],
            ),
        )

    def test_stopped_when_not_run_since_boot(self) -> None:
        self.assertEqual(
            tray.status(None, NOW, []), (tray.ICON_STOPPED, [tray.TEXT_NEVER])
        )


class Readers(unittest.TestCase):
    def test_last_run_is_the_lock_mtime(self) -> None:
        with tempfile.NamedTemporaryFile() as lock:
            os.utime(lock.name, (FRESH, FRESH))
            with mock.patch.object(tray, "LOCK", lock.name):
                self.assertEqual(tray.last_run(), FRESH)

    def test_last_run_none_without_the_lock(self) -> None:
        with tempfile.TemporaryDirectory() as empty:
            missing = os.path.join(empty, "no.lock")
            with mock.patch.object(tray, "LOCK", missing):
                self.assertIsNone(tray.last_run())

    def read(self, script: str) -> tuple[list[str] | None, str]:
        err = io.StringIO()
        cmd = ["sh", "-c", script]
        with (
            mock.patch.object(tray, "ALERTS_CMD", cmd),
            contextlib.redirect_stderr(err),
        ):
            return tray.read_alerts(), err.getvalue()

    def test_read_alerts_returns_the_lines(self) -> None:
        self.assertEqual(self.read(f"printf '%s\\n' '{ALERT}' b"), ([ALERT, "b"], ""))

    def test_read_alerts_none_on_failure(self) -> None:
        alerts, err = self.read("exit 1")
        self.assertIsNone(alerts)
        self.assertIn("failed", err)

    def test_read_alerts_none_on_a_stderr_hint(self) -> None:
        alerts, err = self.read("echo a; echo 'Hint: no access' >&2")
        self.assertIsNone(alerts)
        self.assertIn("Hint: no access", err)


if __name__ == "__main__":
    unittest.main()
