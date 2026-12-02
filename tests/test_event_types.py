from __future__ import annotations

import unittest
from typing import get_args

from cloudcruise import EventType


class TestEventTypes(unittest.TestCase):
    def test_event_type_lists_the_decision_required_events_and_the_deprecated_execution_input_required(self):
        self.assertEqual(
            sorted(get_args(EventType)),
            [
                "agent.decision_answered",
                "agent.decision_requested",
                "agent.error_analysis",
                "execution.failed",
                "execution.input_required",
                "execution.paused",
                "execution.queued",
                "execution.requeued",
                "execution.start",
                "execution.step",
                "execution.stopped",
                "execution.success",
                "execution.waiting_for_login",
                "file.uploaded",
                "interaction.failed",
                "interaction.finished",
                "interaction.waiting",
                "screenshot.uploaded",
                "video.uploaded",
            ],
        )

    def test_event_type_accepts_execution_waiting_for_login_so_runs_can_subscribe_to_it(self):
        """The API sends execution.waiting_for_login when a run waits for its
        vault entry's login workflow; a run-specific webhook can only subscribe
        to events EventType names."""
        self.assertIn("execution.waiting_for_login", get_args(EventType))


if __name__ == "__main__":
    unittest.main()
