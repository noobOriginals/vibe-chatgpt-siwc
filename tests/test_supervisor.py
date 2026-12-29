from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / ".vibe" / "plugins" / "chatgpt-siwc"
sys.path.insert(0, str(PLUGIN))

import gateway_process as supervisor


class SupervisorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        data = Path(self.temporary.name)
        supervisor.PLUGIN_DATA = data
        supervisor.STATE_PATH = data / "gateway-state.json"
        supervisor.LOCK_PATH = data / "gateway.lock"
        supervisor.LOG_PATH = data / "gateway.log"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_last_session_stops_only_owned_gateway(self) -> None:
        supervisor.save_state(
            {"pid": 4242, "owned": True, "sessions": ["one", "two"]}
        )
        with (
            patch.object(supervisor, "owned_process", return_value=True),
            patch.object(supervisor.os, "kill") as kill,
        ):
            supervisor.stop("one")
            self.assertEqual(supervisor.load_state()["sessions"], ["two"])
            kill.assert_not_called()
            supervisor.stop("two")
            kill.assert_called_once_with(4242, 15)
        state = supervisor.load_state()
        self.assertIsNone(state["pid"])
        self.assertFalse(state["owned"])
        self.assertEqual(state["sessions"], [])

    def test_start_records_the_launched_process(self) -> None:
        class FakeProcess:
            pid = 4242

            def poll(self) -> None:
                return None

        with (
            patch.object(supervisor, "healthy", side_effect=[False, True]),
            patch.object(supervisor, "launch_gateway", return_value=FakeProcess()) as launch,
        ):
            supervisor.start("session")
        state = supervisor.load_state()
        self.assertEqual(state["pid"], 4242)
        self.assertTrue(state["owned"])
        self.assertEqual(state["sessions"], ["session"])
        launch.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
