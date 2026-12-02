# Vault Client (Python)

The Vault client provides secure credential storage with client-side
AES-256-GCM encryption. Create, fetch, update, and delete credentials while the
SDK transparently encrypts/decrypts sensitive fields.

---

## Usage

### Basic Operations

```python
from cloudcruise import (
    CloudCruise,
    CloudCruiseParams,
    VaultEntryInput,
    GetVaultEntriesFilters,
    ProxyConfig,
)

client = CloudCruise(
    CloudCruiseParams(
        api_key="your-api-key",
        encryption_key="your-hex-encryption-key",  # required for vault ops
    )
)
# Alternatively, export CLOUDCRUISE_API_KEY and CLOUDCRUISE_ENCRYPTION_KEY and
# create the client with `client = CloudCruise()`.

# Create a vault entry
# Sensitive values (user_name, password, tfa_secret) are encrypted before transport.
entry = client.vault.create(
    VaultEntryInput(
        domain="https://example.com",
        permissioned_user_id="user123",
        user_name="john_doe",
        password="secure_password",
        tfa_secret="ABCDEF123456",
        user_alias="John's Main Account",
    )
)

# Get all vault entries (decrypted by default)
all_entries = client.vault.get()

# Retrieve filtered vault entries (permissioned_user_id + domain together)
filtered_entries = client.vault.get(
    GetVaultEntriesFilters(
        permissioned_user_id="user123",
        domain="https://example.com",
    )
)

# Fetch entries without decrypting sensitive fields on the client
encrypted_entries = client.vault.get(
    GetVaultEntriesFilters(
        permissioned_user_id="user123",
        domain="https://example.com",
        decryptCredentials=False,
    )
)

# Update a vault entry. ``domain`` and ``permissioned_user_id`` identify it.
updated_entry = client.vault.update(
    VaultEntryInput(
        domain=entry.domain,
        permissioned_user_id=entry.permissioned_user_id,
        user_name=entry.user_name,
        password="new_secure_password",
        user_alias="Updated Account Name",
        allow_multiple_sessions=True,
    )
)

# Delete a vault entry
client.vault.delete(
    {
        "permissioned_user_id": "user123",
        "domain": "https://example.com",
    }
)

# Get the current 2FA code for an entry with one 2FA method
tfa = client.vault.get_tfa_code("user123", "https://example.com")
# authenticator -> VaultTfaCode(type="authenticator", code="123456", expires_in_seconds=23)
# email         -> VaultTfaCode(type="email", code="884512", received_at="...")
# (SMS and magic-link codes are not supported.)

# Entry with several 2FA methods: pick one
client.vault.get_tfa_code("user123", "https://example.com", method="EMAIL")

# Code of a Totp additional field instead of the built-in seed (implies AUTHENTICATOR)
client.vault.get_tfa_code("user123", "https://example.com", field="Backup authenticator")
```

### Domain Settings and Inheritance

Session persistence, concurrency, expiry and the login workflow can be set once
per domain. Every vault entry on the domain inherits them unless it sets its own
value ([Domain settings](https://docs.cloudcruise.com/concepts/vault#domain-settings)).

```python
# Every domain with its defaults, entry count and how many entries override each setting
for site in client.vault.list_site_settings():
    print(site.domain, site.entry_count, site.settings.max_concurrency, site.overrides)

# Change defaults. Only the settings you pass change; None clears a default
# (sent as an explicit null) so the platform default applies.
site = client.vault.update_site_settings(
    "example.com",
    max_concurrency=3,
    persist_cookies=True,
    expiry_time_from_last_use=None,
)

# Entries on a domain and the settings each one sets itself
for entry in client.vault.list_site_settings_entries("example.com"):
    print(entry.id, entry.permissioned_user_id, entry.overridden)

# Settings of one entry that differ from the domain
overrides = client.vault.get_site_settings_overrides("user123", "example.com")

# Make an entry read the domain again for the listed settings
client.vault.reset_site_settings_overrides("user123", ["max_concurrency"], domain="example.com")

# Remove every own setting of the listed entries (all entries on the domain without entry_ids)
client.vault.apply_site_settings_defaults("example.com", entry_ids=[entry.id])
```

On an entry, `None` means "inherit the domain's value". `max_concurrency=-1` or a
zero interval (`"0 seconds"`) for `expiry_time_from_last_use` /
`expiry_time_from_session_data_set` is an own value that turns the limit off
although the domain sets one. `keys` for `reset_site_settings_overrides` are
`max_concurrency`, `allow_multiple_sessions`, `prevent_concurrency_during_login`,
`expiry_time_from_last_use`, `expiry_time_from_session_data_set`,
`persist_cookies`, `persist_local_storage`, `persist_session_storage`,
`skip_csrf_cookies`, `cookie_domain_to_store`, `login_workflow_id` and
`login_config`. `max_concurrency` on a domain must be at least 1.

### Login Workflow and Login Settings

A domain's `login_workflow_id` names the workflow that logs a vault entry in
again when its session expired. It must be a browser or desktop workflow with a
vault credential for the domain; the API rejects any other workflow (400).
`login_config` (`LoginConfig`) sets how those logins run:

- `proactive` — `enabled` renews a session before it expires instead of waiting
  for a run to find it expired. `lead_time_seconds` is how long before expiry
  the login starts (60 to 86400, 900 when unset). `window` is the hours in which
  a renewal login may start, in the same format as a workflow Run window
  (`None` means any time).
- `failure_policy` — `max_consecutive_failures` is the number of failed logins
  in a row after which the entry's credential is paused (1 to 10, 3 when unset).
  `pause_on_invalid_credentials` pauses it on the first login that fails
  because the site rejects the username or password (off when unset).

```python
client.vault.update_site_settings(
    "example.com",
    login_workflow_id="5b0d3c8e-...",
    login_config={
        "proactive": {"enabled": True, "lead_time_seconds": 600},
        "failure_policy": {"max_consecutive_failures": 5},
    },
)

# None clears the login workflow or the login settings of the domain
client.vault.update_site_settings("example.com", login_config=None)

for site in client.vault.list_site_settings():
    print(site.domain, site.settings.login_config, site.login_problems.paused, site.login_problems.failing)
```

`login_config` is replaced as a whole. A single entry can use its own login
workflow or login settings; its `login_config` is shallow-merged over the
domain's, so a top-level key it sets (`proactive` or `failure_policy`) replaces
the domain's. Passing `None` makes the entry use the domain's value again, and
a key you do not pass keeps its value:

```python
entry = client.vault.update_site_settings_entry_login(
    "example.com",
    entry_id,  # id from list_site_settings_entries
    login_config={"failure_policy": {"max_consecutive_failures": 2}},
)

client.vault.update_site_settings_entry_login("example.com", entry_id, login_workflow_id=None)
```

Entries from `list_site_settings_entries` (and `update_site_settings_entry_login`)
carry `login_config` (their own, `None` when they use the domain's),
`login_state` (read-only: `consecutive_failures`, `last_login_run_id`,
`last_login_started_at`, `last_login_finished_run_id`, `last_login_status`,
`last_login_at`, and `paused_at` / `paused_reason` once failed logins paused the
credential), `renews_without_expiry` (renewal is on but neither the entry nor
its domain sets a session expiry, so the entry is never renewed) and their own
`expiry_time_from_last_use` / `expiry_time_from_session_data_set`.
`get_site_settings_overrides` returns `login_workflow_id`, `login_config` and
`login_state` of the entry the same way.

A run whose vault entry session expired while a login workflow is set sends
`execution.waiting_for_login` (`ExecutionWaitingForLoginPayload`) and starts
another attempt once the login finished.

### Pinning Settings on an Entry

An entry stores a value only for a setting you changed on it, so a value equal to
its domain's still follows later domain changes. List the settings in
`pinned_settings` on `create` or `update` to store them as the entry's own value
even when they equal the domain's:

```python
client.vault.update(
    VaultEntryInput(
        domain="example.com",
        permissioned_user_id="user123",
        max_concurrency=2,
        pinned_settings=["max_concurrency"],  # same keys as reset_site_settings_overrides
    )
)
```

A setting listed without a value is ignored. `pinned_settings` is request-only
(not returned on `VaultEntry`) and is left out of the request when empty.

### Additional Fields, 2FA Methods and Security Questions

```python
from cloudcruise import VaultAdditionalField, VaultSecurityQuestion

client.vault.create(
    VaultEntryInput(
        domain="https://example.com",
        permissioned_user_id="user123",
        user_name="john_doe",
        password="secure_password",
        tfa_methods=["AUTHENTICATOR", "EMAIL"],
        additional_fields=[VaultAdditionalField(name="Member ID", type="Text", value="A-1029")],
        security_questions=[VaultSecurityQuestion(question="What was your first pet called?", answer="Rex")],
    )
)
```

Field values, questions and answers are encrypted client-side. Each list replaces
the stored one. `tfa_method` is deprecated in favour of `tfa_methods`. Field
types and limits: [Additional fields](https://docs.cloudcruise.com/concepts/vault#additional-fields).

### Provider-Backed Credentials

Use `secret_providers` to find a connected 1Password account and item ref, then
bind a vault entry to that item instead of sending `user_name` / `password`.

```python
providers = client.secret_providers.list()
items = client.secret_providers.list_items(providers[0].id)

entry = client.vault.create(
    VaultEntryInput(
        domain="https://example.com",
        permissioned_user_id="user123",
        secret_provider_id=providers[0].id,
        secret_ref=items[0].ref,
        secret_cache_ttl_seconds=300,
    )
)
```

### Advanced Configuration

```python
entry = client.vault.create(
    VaultEntryInput(
        domain="https://app.example.com",
        permissioned_user_id="user123",
        user_name="john_doe",
        password="secure_password",
        tfa_secret="JBSWY3DPEHPK3PXP",
        tfa_methods=["AUTHENTICATOR"],
        user_alias="Production Account",
        allow_multiple_sessions=False,
        # Browser state persistence
        persist_cookies=True,
        persist_local_storage=True,
        persist_session_storage=True,
        # Proxy configuration
        proxy=ProxyConfig(enable=True, target_ip="192.168.1.100"),
    )
)
```

### Input vs. response types

- `VaultEntryInput` — fields you can set on create/update. Omits server-managed
  and server-computed fields (`id`, `created_at`, `workspace_id`,
  `organization_id`, `site_identifier`, `tfa_email`, `tfa_phone_number`,
  `session_data_set_at`, `effective_expires_at`).
- `VaultEntry` — full shape returned by the API, including the fields above.
- `SiteSettings`, `SiteSettingsValues`, `SiteSettingsEntry`,
  `SiteSettingsEntryOverrides`, `SiteSettingsLoginProblems` — domain settings
  responses.
- `LoginConfig`, `LoginProactiveConfig`, `LoginFailurePolicy`, `LoginState` —
  login settings and the login record of an entry (TypedDicts).

### Low-level Encryption Helpers

If you need direct access to the encryption primitives, see
`cloudcruise/vault/utils.py` for AES-256-GCM helpers and KDF utilities.

---

## Official API Documentation

For the authoritative list of parameters and behaviors, refer to the CloudCruise
API docs:

- [Create Vault Entry](https://docs.cloudcruise.com/vault-api/create-vault-entry.md)
- [Get Vault Entries](https://docs.cloudcruise.com/vault-api/get-vault-entries.md)
- [Update Vault Entry](https://docs.cloudcruise.com/vault-api/update-vault-entry.md)
- [Delete Vault Entry](https://docs.cloudcruise.com/vault-api/delete-vault-entry.md)
- [Get 2FA Code](https://docs.cloudcruise.com/vault-api/get-vault-tfa-code.md)

SDK capabilities may evolve with the API; consult the docs for the latest
support matrix.
