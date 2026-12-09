from __future__ import annotations

from typing import Any, Dict, Optional

from ..events.types import DecisionWebhookAnswer, PendingDecisionResponse
from .types import *  # re-export types for convenience

def _client():
    # Lazy import to avoid circular imports during package initialization
    from .._default import get_client as _get_client
    return _get_client()

__all__ = [
    "EventType",
    "DryRun",
    "Metadata",
    "RunSpecificWebhook",
    "PayloadWebhook",
    "StartRunRequest",
    "StartRunResponse",
    "UserInteractionData",
    "VideoUrl",
    "FileUrl",
    "ScreenshotUrl",
    "RunError",
    "RunResult",
    "WebhookEvent",
    "WebhookReplayResponse",
    "FlattenedRunEvent",
    "RunHandle",
    "RunStreamOptions",
    "SseEventName",
    "SseMessage",
    "RunEventEnvelope",
    # Convenience APIs
    "start",
    "subscribe_to_session",
    "submit_user_interaction",
    "get_pending_decision",
    "respond_to_decision",
    "get_results",
    "interrupt",
    "replay_webhooks",
]


def start(request: StartRunRequest | Dict[str, Any], options: Optional[RunStreamOptions] = None) -> RunHandle:
    return _client().runs.start(request, options)


def subscribe_to_session(session_id: str, options: Optional[RunStreamOptions] = None) -> RunHandle:
    return _client().runs.subscribe_to_session(session_id, options)


def submit_user_interaction(session_id: str, data: UserInteractionData) -> None:
    return _client().runs.submit_user_interaction(session_id, data)


def get_pending_decision(session_id: str) -> PendingDecisionResponse:
    return _client().runs.get_pending_decision(session_id)


def respond_to_decision(session_id: str, decision_id: str, answer: DecisionWebhookAnswer) -> Dict[str, Any]:
    return _client().runs.respond_to_decision(session_id, decision_id, answer)


def get_results(session_id: str) -> RunResult:
    return _client().runs.get_results(session_id)


def interrupt(session_id: str) -> None:
    return _client().runs.interrupt(session_id)


def replay_webhooks(session_id: str) -> WebhookReplayResponse:
    return _client().runs.replay_webhooks(session_id)
