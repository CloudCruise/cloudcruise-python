from __future__ import annotations

import unittest
from typing import get_args, get_type_hints

from cloudcruise import (
    EventType,
    ExecutionStepPayload,
    StepCallOutcome,
    StepComponentPathEntry,
)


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
                "file.uploaded",
                "interaction.failed",
                "interaction.finished",
                "interaction.waiting",
                "screenshot.uploaded",
                "video.uploaded",
            ],
        )


if __name__ == "__main__":
    unittest.main()


class TestExecutionStepPayload(unittest.TestCase):
    # The API only adds component_path and call_outcome to a step inside a
    # component call, so both must be optional keys: a step event without them
    # still has to match the type exactly as before.
    def test_component_path_and_call_outcome_are_optional_and_the_original_keys_stay_required(self):
        self.assertEqual(
            ExecutionStepPayload.__required_keys__,
            frozenset({"session_id", "workflow_id", "current_step", "next_step"}),
        )
        self.assertEqual(
            ExecutionStepPayload.__optional_keys__,
            frozenset({"component_path", "call_outcome"}),
        )
        hints = get_type_hints(ExecutionStepPayload)
        self.assertEqual(get_args(hints["component_path"]), (StepComponentPathEntry,))
        self.assertIs(hints["call_outcome"], StepCallOutcome)

    # A path entry always names the call and its phase; only an entry for a
    # catch carries the catch's position and the error codes it handles.
    def test_a_path_entry_requires_the_call_and_phase_and_only_a_catch_adds_its_index_and_errors(self):
        self.assertEqual(
            StepComponentPathEntry.__required_keys__,
            frozenset({"call_node_id", "call_node_name", "component_id", "component_name", "phase"}),
        )
        self.assertEqual(StepComponentPathEntry.__optional_keys__, frozenset({"catch_index", "errors"}))
        self.assertEqual(
            sorted(get_args(get_type_hints(StepComponentPathEntry)["phase"])),
            ["body", "catch", "finally"],
        )

    # call_outcome always says how the call ended; the error details are only
    # there when the call ended with an error.
    def test_call_outcome_requires_only_the_status_and_lists_the_five_ways_a_call_ends(self):
        self.assertEqual(StepCallOutcome.__required_keys__, frozenset({"status"}))
        self.assertEqual(
            StepCallOutcome.__optional_keys__,
            frozenset({"error_code", "error_message", "failed_step"}),
        )
        self.assertEqual(
            sorted(get_args(get_type_hints(StepCallOutcome)["status"])),
            ["cancelled", "caught", "success", "timeout", "uncaught"],
        )
