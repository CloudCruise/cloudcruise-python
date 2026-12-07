import inspect
import threading
import unittest

import cloudcruise.runs as runs_module
from cloudcruise.runs.client import RunsClient
from cloudcruise.runs.types import (
    FlattenedRunEvent,
    LiveViewConnection,
    RunResult,
    StartRunRequest,
    VideoUrl,
    WebhookEvent,
    WebhookReplayResponse,
)
from cloudcruise.utils.events import SimpleEventEmitter
from cloudcruise.utils.types import to_dataclass
from cloudcruise.workflows.client import WorkflowsClient
from cloudcruise.workflows.types import (
    InputValidationError,
    Workflow,
    WorkflowInputSchema,
    WorkflowMetadata,
    WorkflowVaultSchemaEntry,
)


class TestWorkflowDataclassResponses(unittest.TestCase):
    def test_get_all_workflows_returns_dataclasses_and_keeps_unknown_fields(self):
        client = WorkflowsClient(
            lambda *_: [
                {
                    "id": "wf-1",
                    "name": "Workflow",
                    "description": None,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                    "workspace_id": "workspace-1",
                    "created_by": "user-1",
                    "enable_popup_handling": True,
                    "enable_xpath_recovery": True,
                    "enable_error_code_generation": False,
                    "enable_service_unavailable_recovery": False,
                    "enable_action_timing_recovery": True,
                    "future_field": "kept",
                }
            ]
        )

        workflows = client.get_all_workflows()

        self.assertIsInstance(workflows[0], Workflow)
        self.assertEqual(workflows[0].id, "wf-1")
        self.assertEqual(workflows[0].future_field, "kept")

    def test_get_all_workflows_reads_recovery_and_requeue_settings(self):
        client = WorkflowsClient(
            lambda *_: [
                {
                    "id": "wf-1",
                    "name": "Workflow",
                    "description": None,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                    "workspace_id": "workspace-1",
                    "created_by": "user-1",
                    "enable_popup_handling": True,
                    "enable_xpath_recovery": True,
                    "enable_error_code_generation": False,
                    "enable_service_unavailable_recovery": False,
                    "enable_action_timing_recovery": True,
                    "enable_password_update_recovery": True,
                    "enable_decision_required_recovery": True,
                    "decision_timeout_seconds": 120,
                    "decision_mention_slack_ids": ["U123"],
                    "allow_requeue": False,
                    "deny_requeue_past_dry_run_marker": True,
                }
            ]
        )

        workflow = client.get_all_workflows()[0]

        self.assertTrue(workflow.enable_password_update_recovery)
        self.assertTrue(workflow.enable_decision_required_recovery)
        self.assertEqual(workflow.decision_timeout_seconds, 120)
        self.assertEqual(workflow.decision_mention_slack_ids, ["U123"])
        self.assertFalse(workflow.allow_requeue)
        self.assertTrue(workflow.deny_requeue_past_dry_run_marker)

    def test_get_all_workflows_leaves_new_settings_none_when_the_api_omits_them(self):
        client = WorkflowsClient(
            lambda *_: [
                {
                    "id": "wf-1",
                    "name": "Workflow",
                    "description": None,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                    "workspace_id": "workspace-1",
                    "created_by": "user-1",
                    "enable_popup_handling": True,
                    "enable_xpath_recovery": True,
                    "enable_error_code_generation": False,
                    "enable_service_unavailable_recovery": False,
                    "enable_action_timing_recovery": True,
                }
            ]
        )

        workflow = client.get_all_workflows()[0]

        self.assertIsNone(workflow.enable_password_update_recovery)
        self.assertIsNone(workflow.allow_requeue)

    def test_get_workflow_metadata_returns_complete_api_response(self):
        client = WorkflowsClient(
            lambda *_: {
                "input_schema": {
                    "type": "object",
                    "properties": {"url": {"type": "string"}},
                    "required": ["url"],
                    "definitions": {
                        "url": {"type": "string", "pattern": "^https://"},
                    },
                },
                "workspace_id": "workspace-1",
                "vault_schema": {
                    "USER": {
                        "type": "credential",
                        "domain": "https://example.com",
                        "example": "vault-entry-1",
                    }
                },
            }
        )

        metadata = client.get_workflow_metadata("wf-1")

        self.assertIsInstance(metadata, WorkflowMetadata)
        self.assertEqual(metadata.workspace_id, "workspace-1")
        self.assertIsInstance(metadata.input_schema, WorkflowInputSchema)
        self.assertIn("definitions", metadata.input_schema._raw_schema)
        self.assertIsInstance(
            metadata.vault_schema["USER"],
            WorkflowVaultSchemaEntry,
        )
        self.assertEqual(
            metadata.vault_schema["USER"].domain,
            "https://example.com",
        )

    def test_get_workflow_metadata_returns_nested_dataclass(self):
        client = WorkflowsClient(
            lambda *_: {
                "metadata": {
                    "input_schema": {
                        "type": "object",
                        "properties": {"url": {"type": "string"}},
                        "required": ["url"],
                        "additionalProperties": False,
                        "definitions": {
                            "url": {"type": "string", "pattern": "^https://"},
                        },
                    }
                }
            }
        )

        metadata = client.get_workflow_metadata("wf-1")

        self.assertIsInstance(metadata, WorkflowMetadata)
        self.assertIsInstance(metadata.input_schema, WorkflowInputSchema)
        self.assertEqual(metadata.input_schema.required, ["url"])
        self.assertIn("definitions", metadata.input_schema._raw_schema)
        self.assertIsNone(metadata.workspace_id)
        self.assertEqual(metadata.vault_schema, {})


class _FakeSubscription:
    def __init__(self):
        self.emitter = SimpleEventEmitter()

    def on(self, event, handler):
        return self.emitter.on(event, handler)

    def close(self):
        pass

    def emit_terminal_event(self, payload=None):
        self.emitter.emit(
            "run.event",
            {
                "event": "run.event",
                "data": {
                    "event": "execution.success",
                    "payload": payload or {},
                    "timestamp": 1,
                    "expires_at": 2,
                },
            },
        )


class _FakeConnectionManager:
    def __init__(self):
        self.subscription = _FakeSubscription()

    def ensure_client_id(self):
        return "client-1"

    def connect_if_needed(self):
        pass

    def subscribe(self, session_id):
        return self.subscription


class _RequiredInputWorkflows:
    def validate_workflow_input(self, workflow_id, payload):
        if "url" not in payload:
            raise InputValidationError("missing required: url", ["url"])


class TestRunDataclassResponses(unittest.TestCase):
    def test_get_results_returns_nested_dataclasses_and_keeps_unknown_fields(self):
        client = RunsClient(
            _FakeConnectionManager(),
            lambda *_: {
                "session_id": "session-1",
                "workflow_id": "wf-1",
                "status": "execution.success",
                "input_variables": {"url": "https://example.com"},
                "data": {"ok": True},
                "video_urls": [
                    {
                        "timestamp": "now",
                        "session_id": "session-1",
                        "signed_screen_recording_url": "https://example.com/video",
                        "signed_screen_recording_url_expires": "later",
                        "extra_video_meta": 7,
                    }
                ],
                "unknown": "kept",
                "finalized_at": "2026-12-06T12:00:43.000Z",
                "was_recovered": True,
            },
        )

        result = client.get_results("session-1")

        self.assertIsInstance(result, RunResult)
        self.assertEqual(result.status, "execution.success")
        self.assertEqual(result.workflow_id, "wf-1")
        self.assertIsInstance(result.video_urls[0], VideoUrl)
        self.assertEqual(result.video_urls[0].extra_video_meta, 7)
        self.assertEqual(result.unknown, "kept")
        self.assertEqual(result.finalized_at, "2026-12-06T12:00:43.000Z")
        self.assertTrue(result.was_recovered)

    def test_get_results_reads_run_timing_fields_and_defaults_to_none_when_omitted(self):
        client = RunsClient(
            _FakeConnectionManager(),
            lambda *_: {
                "session_id": "session-1",
                "status": "execution.success",
                "execution_start": "2026-12-06T12:00:00.000Z",
                "execution_end": "2026-12-06T12:00:42.500Z",
                "cumulative_duration": 42.5,
            },
        )

        result = client.get_results("session-1")

        self.assertEqual(result.execution_start, "2026-12-06T12:00:00.000Z")
        self.assertEqual(result.execution_end, "2026-12-06T12:00:42.500Z")
        self.assertEqual(result.cumulative_duration, 42.5)

        minimal = to_dataclass(
            {"session_id": "session-2", "status": "execution.queued"},
            RunResult,
        )
        self.assertIsNone(minimal.execution_start)
        self.assertIsNone(minimal.execution_end)
        self.assertIsNone(minimal.cumulative_duration)

    def test_to_dataclass_skips_unsafe_and_non_identifier_unknown_keys(self):
        result = to_dataclass(
            {
                "session_id": "session-1",
                "status": "execution.success",
                "__class__": "nope",
                "__dict__": "nope",
                "bad-key": 1,
                "safe_extra": "ok",
            },
            RunResult,
        )

        self.assertIsInstance(result, RunResult)
        self.assertEqual(result.safe_extra, "ok")
        self.assertFalse(hasattr(result, "bad-key"))

        schema = to_dataclass({"type": "object", "_raw_schema": {"injected": True}}, WorkflowInputSchema)
        self.assertIsNone(schema._raw_schema)

    def test_removed_new_input_variables_helpers_are_absent(self):
        removed = (
            "submit_modal_action",
            "submit_input_variables",
            "on_popup_decision_required",
            "on_input_variables_required",
        )
        for name in removed:
            self.assertFalse(hasattr(RunsClient, name), f"{name} must be removed from RunsClient")
            self.assertFalse(hasattr(runs_module, name), f"{name} must be removed from cloudcruise.runs")
            self.assertNotIn(name, runs_module.__all__)
        self.assertNotIn("new_input_variables", inspect.getsource(RunsClient))

    def test_get_results_keeps_the_version_and_branch_the_run_used(self):
        client = RunsClient(
            _FakeConnectionManager(),
            lambda *_: {
                "session_id": "session-1",
                "status": "execution.success",
                "workflow_version_id": "version-1",
                "workflow_branch_id": "branch-1",
                "workflow_branch_name": "fix-login",
            },
        )

        result = client.get_results("session-1")

        self.assertEqual(result.workflow_version_id, "version-1")
        self.assertEqual(result.workflow_branch_id, "branch-1")
        self.assertEqual(result.workflow_branch_name, "fix-login")

    def test_replay_webhooks_returns_nested_dataclasses(self):
        client = RunsClient(
            _FakeConnectionManager(),
            lambda *_: {
                "status": "ok",
                "info": "replayed",
                "nr_success": 1,
                "nr_failed": 0,
                "webhook_events": [
                    {"success": True, "response": "200", "error": ""},
                ],
            },
        )

        replay = client.replay_webhooks("session-1")

        self.assertIsInstance(replay, WebhookReplayResponse)
        self.assertIsInstance(replay.webhook_events[0], WebhookEvent)

    def test_get_live_view_connection_maps_camel_case_response(self):
        requests = []

        def make_request(method, path, body=None):
            requests.append((method, path))
            return {
                "url": "https://live-view.cloudcruise.com/viewer?authToken=tok#session-1",
                "sessionId": "session-1",
                "authToken": "tok",
            }

        client = RunsClient(_FakeConnectionManager(), make_request)

        connection = client.get_live_view_connection("session-1")

        self.assertEqual(requests, [("GET", "/live/sessions/session-1/connection")])
        self.assertIsInstance(connection, LiveViewConnection)
        self.assertEqual(connection.url, "https://live-view.cloudcruise.com/viewer?authToken=tok#session-1")
        self.assertEqual(connection.session_id, "session-1")
        self.assertEqual(connection.auth_token, "tok")

    def test_wait_returns_run_result_dataclass(self):
        conn = _FakeConnectionManager()

        def make_request(method, path, body=None):
            if method == "GET":
                return {
                    "session_id": "session-1",
                    "status": "execution.success",
                    "input_variables": {},
                    "data": {"done": True},
                }
            raise AssertionError(f"unexpected request: {method} {path}")

        client = RunsClient(conn, make_request)
        handle = client.subscribe_to_session("session-1")
        result_holder = {}
        waiter = threading.Thread(
            target=lambda: result_holder.setdefault("result", handle.wait())
        )
        waiter.start()

        conn.subscription.emit_terminal_event()
        waiter.join(timeout=1)

        self.assertFalse(waiter.is_alive())
        self.assertIsInstance(result_holder["result"], RunResult)
        self.assertEqual(result_holder["result"].data["done"], True)

    def test_run_event_callbacks_receive_flattened_dataclasses(self):
        conn = _FakeConnectionManager()
        client = RunsClient(conn, lambda *_: {})
        handle = client.subscribe_to_session("session-1")
        events = []

        handle.on("run.event", events.append)

        conn.subscription.emit_terminal_event({"session_id": "session-1", "status": "ok"})

        self.assertIsInstance(events[0], FlattenedRunEvent)
        self.assertEqual(events[0].type, "execution.success")
        self.assertEqual(events[0].payload["status"], "ok")
        self.assertEqual(events[0].timestamp, 1)
        self.assertEqual(events[0].expires_at, 2)
        self.assertEqual(events[0].raw["event"], "run.event")

    def test_start_dict_without_inputs_normalizes_to_empty_dict_before_validation(self):
        client = RunsClient(
            _FakeConnectionManager(),
            lambda *_: {"session_id": "session-1"},
            _RequiredInputWorkflows(),
        )

        with self.assertRaises(InputValidationError) as ctx:
            client.start({"workflow_id": "wf-1"})

        self.assertEqual(ctx.exception.missingRequired, ["url"])

    def test_start_dict_requires_workflow_id(self):
        client = RunsClient(_FakeConnectionManager(), lambda *_: {"session_id": "session-1"})

        with self.assertRaisesRegex(ValueError, "workflow_id is required"):
            client.start({})

    def test_start_dict_requires_dict_run_input_variables(self):
        client = RunsClient(_FakeConnectionManager(), lambda *_: {"session_id": "session-1"})

        with self.assertRaisesRegex(ValueError, "run_input_variables must be a dict"):
            client.start({"workflow_id": "wf-1", "run_input_variables": ["not", "a", "dict"]})

    def test_start_dict_sends_normalized_empty_inputs(self):
        captured = {}

        def make_request(method, path, body=None):
            captured["body"] = body
            return {"session_id": "session-1"}

        client = RunsClient(_FakeConnectionManager(), make_request)

        client.start({"workflow_id": "wf-1"})

        self.assertEqual(captured["body"]["run_input_variables"], {})

    def test_start_dataclass_sends_the_branch_pin(self):
        captured = {}

        def make_request(method, path, body=None):
            captured["body"] = body
            return {"session_id": "session-1"}

        client = RunsClient(_FakeConnectionManager(), make_request)

        client.start(
            StartRunRequest(
                workflow_id="wf-1",
                run_input_variables={},
                workflow_branch_id="branch-1",
            )
        )

        self.assertEqual(captured["body"]["workflow_branch_id"], "branch-1")
        self.assertIsNone(captured["body"]["workflow_version"])


if __name__ == "__main__":
    unittest.main()
