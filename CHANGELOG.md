# Changelog

## Unreleased

### Added

- `pinned_settings` on `VaultEntryInput` (a list of `SiteSettingsKey`) stores the named settings on the entry as its own value even when equal to its domain's, so later domain changes do not reach them. Request-only; sent on create and update only when non-empty.
- Domain settings, the defaults every vault entry on a domain inherits: `client.vault.list_site_settings()`, `update_site_settings(domain, **settings)` (`None` clears a default and is sent as an explicit `null`), `list_site_settings_entries(domain)`, `apply_site_settings_defaults(domain, entry_ids=None)`, `get_site_settings_overrides(permissioned_user_id, domain)` and `reset_site_settings_overrides(permissioned_user_id, keys, domain)`, typed as `SiteSettings`, `SiteSettingsValues`, `SiteSettingsEntry`, `SiteSettingsEntryOverrides` and `SiteSettingsKey`. On an entry, `max_concurrency=-1` or a zero interval (`"0 seconds"`) for the two expiry fields turns the limit off although the domain sets one.
- Login settings on domains and entries: `update_site_settings(..., login_config=...)` and `SiteSettingsValues.login_config` (`LoginConfig` with `proactive` renewal before expiry and a `failure_policy` of `max_consecutive_failures` and `pause_on_invalid_credentials`; `None` clears it), `SiteSettings.login_problems` (`SiteSettingsLoginProblems`: paused and failing entries), and `client.vault.update_site_settings_entry_login(domain, entry_id, *, login_workflow_id=UNSET, login_config=UNSET)` for one entry's own login workflow and settings (`None` uses the domain's again; omitted keys stay unchanged). `SiteSettingsEntry` gains `user_alias`, `login_config`, `login_state` (`LoginState`), `renews_without_expiry`, `expiry_time_from_last_use` and `expiry_time_from_session_data_set`; `SiteSettingsEntryOverrides` gains `login_workflow_id`, `login_config` and `login_state`. `SiteSettingsKey` includes `login_config`.
- Event type `execution.waiting_for_login`, typed as `ExecutionWaitingForLoginPayload`: a run waits for its vault entry's login workflow to log in again, then starts another attempt.

- `Workflow` (returned by `client.workflows.get_all_workflows()`) includes the settings the API already returns: `enable_password_update_recovery`, `enable_decision_required_recovery`, `decision_timeout_seconds`, `decision_mention_slack_ids`, `allow_requeue` and `deny_requeue_past_dry_run_marker`. All default to `None`, so existing code that builds a `Workflow` still works, and a field the API omits stays `None`.

## 1.5.0

### Added

- Vault entries carry `additional_fields` (`VaultAdditionalField`, nine types incl. `Address` and `Totp`), `security_questions` (`VaultSecurityQuestion`) and `tfa_methods`. The SDK encrypts every additional field value and every security question and answer before sending and decrypts them on read. A single-entry `get()` of a provider-backed entry returns `additional_field_warnings` and `security_question_warnings` when items were skipped. A payload carrying a provider binding and non-empty `additional_fields` or `security_questions` raises `ValueError`.
- `client.vault.get_tfa_code(permissioned_user_id, domain, method=None, field=None)` picks the 2FA method of an entry with several, or the `Totp` additional field to read. `field` with a `method` other than `AUTHENTICATOR` raises `ValueError`.
- Decision Required events `agent.decision_requested` and `agent.decision_answered`, typed as `AgentDecisionRequestedPayload` and `AgentDecisionAnsweredPayload`. `agent.decision_requested` carries `decision_id`, `answer_by` (the decision deadline), `question`, `context`, `fields` (ids, labels, types, options), `free_text`, `respond_url` (POST the answer there) and, when available, `signed_screenshot_url` / `signed_screenshot_url_expires`; `agent.decision_answered` carries `outcome` (`answered`, `declined`, `expired`, `cancelled`, `failed`) and, when someone answered, `answered_via`, `answered_by` and `answer` (`values`, `text`, `directive`). Session and workflow ids come first, the run's metadata is in the envelope, and optional keys are omitted rather than null.
- `client.runs.get_pending_decision(session_id)` reads the decision a run is waiting on, in the shape of `agent.decision_requested` (`{"decision", "answered_decision_id"}`), through `GET /run/{session_id}/decision/pending`.
- `client.runs.respond_to_decision(session_id, decision_id, answer)` answers a decision through `POST /run/{session_id}/decision/respond`, with the answer typed as `DecisionWebhookAnswer`.
- `StartRunRequest` takes `workflow_version` (an exact semver or a range such as `^2.1.0`) or `workflow_branch_id` (run the latest version on that branch), both already accepted by `POST /run`.
- `RunResult` has `workflow_version_id` (the exact version the run executed), and `workflow_branch_id` / `workflow_branch_name` (the branch the run was started on; `None` for a version-pinned run or a run from before branches were recorded). `get_results()` previously dropped these.

### Deprecated

- `tfa_method` on `VaultEntryInput` and `VaultEntry`. Use `tfa_methods`; `tfa_method` reads as its first entry. Writing it emits a `DeprecationWarning`.
- `execution.input_required` is no longer sent by the API, and `POST /run/{session_id}/new_input_variables` no longer exists. The `execution.input_required` event type, `ExecutionInputRequiredPayload`, `PopupContext`, `AvailableAction`, `PopupRetry` and the `runs` helpers `submit_modal_action`, `submit_input_variables`, `on_popup_decision_required` and `on_input_variables_required` stay importable so existing code keeps running, and the helpers emit a `DeprecationWarning`: the submit helpers get an error response and the listeners never fire. Consequential popups arrive as `agent.decision_requested`; answer them at the event's `respond_url` (see `cloudcruise/runs/README.md`, Decision Required). They will be removed in 2.0.0.

## 1.4.1

### Fixed

- The paused run event is `execution.paused`, matching what the API sends. It was typed as `execution.pause`, so handlers comparing against the SDK value never matched.

## 1.4.0

### Added

- Requests send `X-CloudCruise-Client: sdk-python/<version>`.

## 1.3.1

### Fixed

- Return `workspace_id` and typed `vault_schema` entries from `get_workflow_metadata()` instead of discarding them from the API response.

## 1.3.0

### Added

- Full JSON Schema Draft-07 validation for workflow inputs, including nested schemas, patterns, arrays, limits, combinators, enums, and local references.
- Structured `InputValidationError.schemaErrors` details for both local and backend validation failures.

### Changed

- Backend `run_input_variables_errors` are surfaced as `InputValidationError` instead of a generic `RuntimeError`.
- Added `jsonschema` as a runtime dependency.

## 1.2.1

### Added

- `runs.get_live_view_connection(session_id)` fetches a fresh live-view URL + single-use auth token for watching an active session's browser stream. Call it again to renew after a previously issued token has been consumed.

## 1.1.0

### Added

- Vault entries support `proxy_setting` (`random`/`static`/`country`/`custom`) and `proxy_value`. For the Enterprise `custom` (bring-your-own) proxy, `proxy_value` is encrypted client-side with the workspace key (like `password`/`tfa_secret`) and decrypted on read; for `static`/`country` it is sent as plaintext (target IP / country code).

## 1.0.0

First stable release of the CloudCruise Python SDK.

### Changed

- Return dataclass instances from workflow and run response APIs so runtime behavior matches the public type hints.
- Return `RunResult` from `handle.wait()` and `runs.get_results()`.
- Return `Workflow` and `WorkflowMetadata` from workflow APIs.
- Return `WebhookReplayResponse` from webhook replay APIs.
- Return `WebhookPayload` from webhook signature verification.
- Deliver typed `FlattenedRunEvent` objects to run event callbacks.

### Added

- Live E2E scripts for local and PyPI-installed SDK smoke testing.
- Unit coverage for dataclass response conversion and typed run event callbacks.
