import unittest
import warnings
from types import SimpleNamespace
from unittest import mock

import cloudcruise
import cloudcruise._default
import cloudcruise.vault

from cloudcruise import (
    GetVaultEntriesFilters,
    VaultAdditionalField,
    VaultAdditionalFieldWarning,
    VaultEntryInput,
    VaultSecurityQuestion,
    VaultEntry,
    VaultSecurityQuestionWarning,
    SiteSettings,
    SiteSettingsEntry,
    SiteSettingsEntryOverrides,
    SiteSettingsLoginProblems,
    SiteSettingsValues,
)
from cloudcruise.vault.client import VaultClient
from cloudcruise.vault.utils import decrypt_data, encrypt_sensitive_fields

KEY = "0123456789abcdef" * 4

ADDITIONAL_FIELDS = [
    VaultAdditionalField(name="Note", type="Text", value="front desk"),
    VaultAdditionalField(name="Recovery email", type="Email", value="backup@example.com"),
    VaultAdditionalField(name="Portal", type="Url", value="https://portal.example.com"),
    VaultAdditionalField(name="Phone", type="Phone", value="+1 555 0100"),
    VaultAdditionalField(name="Birthday", type="Date", value="1990-04-01"),
    VaultAdditionalField(name="Card expiry", type="MonthYear", value="04/2030"),
    VaultAdditionalField(
        name="Billing address",
        type="Address",
        value={
            "street": "1 Main St",
            "city": "Springfield",
            "state": "IL",
            "zip": "62701",
            "country": "US",
        },
    ),
    VaultAdditionalField(name="PIN", type="Concealed", value="4321"),
    VaultAdditionalField(
        name="Backup authenticator",
        type="Totp",
        value="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP",
    ),
]


class EchoServer:
    """Records each request and answers with the request body, like the API
    answers a create or update with the stored entry."""

    def __init__(self, response=None):
        self.calls = []
        self.response = response

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        return body if self.response is None else self.response


class TestVaultAdditionalFields(unittest.TestCase):
    def test_create_sends_every_additional_field_value_encrypted_and_returns_it_decrypted(self):
        """The API rejects plaintext additional field values, so every value
        of every type must reach the server as ciphertext of the plain value
        (an Address as its JSON object), and the caller gets plain values back."""
        server = EchoServer()
        client = VaultClient(server, KEY)

        result = client.create(
            VaultEntryInput(
                domain="example.com",
                permissioned_user_id="user123",
                additional_fields=ADDITIONAL_FIELDS,
            )
        )

        sent = server.calls[0][2]["additional_fields"]
        self.assertEqual(len(sent), len(ADDITIONAL_FIELDS))
        for sent_field, field in zip(sent, ADDITIONAL_FIELDS):
            self.assertEqual(sent_field["name"], field.name)
            self.assertEqual(sent_field["type"], field.type)
            self.assertIsInstance(sent_field["value"], str)
            self.assertEqual(decrypt_data(sent_field["value"], KEY), field.value)
        self.assertEqual(result.additional_fields, ADDITIONAL_FIELDS)


    def test_create_sends_only_name_type_and_value_of_an_additional_field(self):
        """The API rejects unknown keys on an additional field with 400, so
        extra keys a caller carries on a dict (e.g. a UI id) are not sent."""
        server = EchoServer()
        VaultClient(server, KEY).create(
            VaultEntryInput(
                domain="example.com",
                permissioned_user_id="user123",
                additional_fields=[{"id": 7, "name": "Note", "type": "Text", "value": "x"}],
            )
        )
        self.assertEqual(
            set(server.calls[0][2]["additional_fields"][0]), {"name", "type", "value"}
        )

    def test_create_names_the_additional_field_that_lacks_a_value(self):
        """An item without a value cannot be encrypted; the error says which
        item and key are missing instead of a bare KeyError."""
        client = VaultClient(EchoServer(), KEY)
        with self.assertRaisesRegex(ValueError, r"additional_fields\[0\]\.value is required"):
            client.create(
                VaultEntryInput(
                    domain="example.com",
                    permissioned_user_id="user123",
                    additional_fields=[{"name": "Note", "type": "Text"}],
                )
            )


class TestVaultSecurityQuestions(unittest.TestCase):
    def test_create_sends_questions_and_answers_encrypted_in_order_and_returns_them_decrypted(self):
        """The API stores both the question and the answer encrypted and
        rejects plaintext, so the SDK encrypts both and keeps the caller's order."""
        server = EchoServer()
        client = VaultClient(server, KEY)
        questions = [
            VaultSecurityQuestion(question="What is your mother's maiden name?", answer="Smith"),
            VaultSecurityQuestion(question="What was your first pet called?", answer="Rex"),
        ]

        result = client.create(
            VaultEntryInput(
                domain="example.com",
                permissioned_user_id="user123",
                security_questions=questions,
            )
        )

        sent = server.calls[0][2]["security_questions"]
        self.assertEqual(len(sent), 2)
        for sent_item, item in zip(sent, questions):
            self.assertNotEqual(sent_item["question"], item.question)
            self.assertNotEqual(sent_item["answer"], item.answer)
            self.assertEqual(decrypt_data(sent_item["question"], KEY), item.question)
            self.assertEqual(decrypt_data(sent_item["answer"], KEY), item.answer)
        self.assertEqual(result.security_questions, questions)

    def test_create_names_the_security_question_that_lacks_an_answer(self):
        """A question without an answer cannot be encrypted; the error says
        which item and key are missing instead of a bare KeyError."""
        client = VaultClient(EchoServer(), KEY)
        with self.assertRaisesRegex(ValueError, r"security_questions\[1\]\.answer is required"):
            client.create(
                VaultEntryInput(
                    domain="example.com",
                    permissioned_user_id="user123",
                    security_questions=[
                        {"question": "Pet?", "answer": "Rex"},
                        {"question": "Colour?"},
                    ],
                )
            )


class TestVaultPositionalArguments(unittest.TestCase):
    def test_existing_positional_arguments_keep_their_fields(self):
        """The new fields come after every existing field, so constructors
        called positionally before they existed still fill the same fields."""
        entry_input = VaultEntryInput(
            "example.com", "u1", None, "alice", "pw", None, None, None, "seed", "EMAIL", "agent"
        )
        self.assertEqual(entry_input.tfa_method, "EMAIL")
        self.assertEqual(entry_input.user_agent, "agent")
        self.assertIsNone(entry_input.tfa_methods)

        entry = VaultEntry(
            "example.com", "u1", "id1", None, None, None, None, None, None,
            None, None, None, "seed", "EMAIL", "tfa@example.com",
        )
        self.assertEqual(entry.tfa_method, "EMAIL")
        self.assertEqual(entry.tfa_email, "tfa@example.com")
        self.assertIsNone(entry.tfa_methods)


class TestVaultTfaMethodDeprecation(unittest.TestCase):
    def test_writing_tfa_method_warns_that_it_is_deprecated(self):
        """The API ignores tfa_method when tfa_methods is sent and otherwise
        replaces the whole list with it, so writing it warns callers to move
        to tfa_methods."""
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            VaultClient(EchoServer(), KEY).create(
                VaultEntryInput(
                    domain="example.com", permissioned_user_id="u1", tfa_method="EMAIL"
                )
            )
        self.assertTrue(
            any(issubclass(w.category, DeprecationWarning) and "tfa_methods" in str(w.message)
                for w in caught)
        )

    def test_tfa_method_warning_is_attributed_to_the_callers_file_on_every_entry_point(self):
        """Python's default filters show a DeprecationWarning only when it is
        attributed to __main__, so the warning must point at the caller's line,
        never at an SDK file, whether the caller uses a client or the
        module-level cloudcruise.vault functions."""
        client = VaultClient(EchoServer(), KEY)
        entry = VaultEntryInput(domain="example.com", permissioned_user_id="u1", tfa_method="EMAIL")
        entry_points = {
            "client.create": lambda: client.create(entry),
            "client.update": lambda: client.update(entry),
            "cloudcruise.vault.create": lambda: cloudcruise.vault.create(entry),
            "cloudcruise.vault.update": lambda: cloudcruise.vault.update(entry),
        }
        with mock.patch.object(cloudcruise._default, "_default_client", SimpleNamespace(vault=client)):
            for name, call in entry_points.items():
                with self.subTest(name), warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    call()
                    [warning] = [w for w in caught if issubclass(w.category, DeprecationWarning)]
                    self.assertEqual(warning.filename, __file__)


class TestVaultProviderBackedLists(unittest.TestCase):
    PROVIDER = {"secret_provider_id": "provider-1", "secret_ref": "op://vault/item"}

    def test_create_rejects_additional_fields_on_a_provider_backed_entry(self):
        """A provider-backed entry takes its additional fields from the bound
        item and the API rejects stored ones, so the SDK fails before sending."""
        client = VaultClient(EchoServer(), KEY)
        with self.assertRaisesRegex(ValueError, "cannot include additional_fields"):
            client.create(
                VaultEntryInput(
                    domain="example.com",
                    permissioned_user_id="user123",
                    additional_fields=[ADDITIONAL_FIELDS[7]],
                    **self.PROVIDER,
                )
            )

    def test_create_rejects_security_questions_on_a_provider_backed_entry(self):
        """Security questions of a provider-backed entry come from the bound
        item, so the SDK rejects stored ones like the API does."""
        client = VaultClient(EchoServer(), KEY)
        with self.assertRaisesRegex(ValueError, "cannot include security_questions"):
            client.create(
                VaultEntryInput(
                    domain="example.com",
                    permissioned_user_id="user123",
                    security_questions=[VaultSecurityQuestion(question="Q?", answer="A")],
                    **self.PROVIDER,
                )
            )

    def test_create_accepts_empty_lists_on_a_provider_backed_entry(self):
        """Empty lists are what the API itself expects on a provider-backed
        entry, so they pass through."""
        server = EchoServer()
        VaultClient(server, KEY).create(
            VaultEntryInput(
                domain="example.com",
                permissioned_user_id="user123",
                additional_fields=[],
                security_questions=[],
                **self.PROVIDER,
            )
        )
        body = server.calls[0][2]
        self.assertEqual(body["additional_fields"], [])
        self.assertEqual(body["security_questions"], [])


class TestVaultRead(unittest.TestCase):
    def _encrypted_entry(self):
        return encrypt_sensitive_fields(
            {
                "domain": "example.com",
                "permissioned_user_id": "user123",
                "tfa_methods": ["AUTHENTICATOR", "EMAIL"],
                "tfa_method": "AUTHENTICATOR",
                "additional_fields": [
                    {"name": f.name, "type": f.type, "value": f.value}
                    for f in ADDITIONAL_FIELDS
                ],
                "security_questions": [{"question": "Pet?", "answer": "Rex"}],
            },
            KEY,
        )

    def test_get_decrypts_lists_and_keeps_warnings_and_tfa_methods(self):
        """GET returns additional field values and security questions
        encrypted; warnings and TFA methods are plaintext and stay untouched.
        Every list item becomes its dataclass."""
        response = {
            **self._encrypted_entry(),
            "additional_field_warnings": [{"name": "Dup", "reason": "duplicate_name"}],
            "security_question_warnings": [
                {"question": "Long?", "reason": "question_too_long"}
            ],
        }
        client = VaultClient(EchoServer(response=[response]), KEY)

        [entry] = client.get()

        self.assertEqual(entry.additional_fields, ADDITIONAL_FIELDS)
        self.assertEqual(
            entry.security_questions,
            [VaultSecurityQuestion(question="Pet?", answer="Rex")],
        )
        self.assertEqual(entry.tfa_methods, ["AUTHENTICATOR", "EMAIL"])
        self.assertEqual(
            entry.additional_field_warnings,
            [VaultAdditionalFieldWarning(name="Dup", reason="duplicate_name")],
        )
        self.assertEqual(
            entry.security_question_warnings,
            [VaultSecurityQuestionWarning(question="Long?", reason="question_too_long")],
        )

    def test_get_keeps_an_entry_whose_list_item_lacks_a_key(self):
        """A list item missing a key must not fail the whole read; the key
        reads as None, like any other absent field of the entry."""
        response = {
            "domain": "example.com",
            "permissioned_user_id": "user123",
            "additional_field_warnings": [{"name": "Dup"}],
        }
        [entry] = VaultClient(EchoServer(response=[response]), KEY).get()
        self.assertEqual(
            entry.additional_field_warnings,
            [VaultAdditionalFieldWarning(name="Dup", reason=None)],
        )

    def test_get_without_decryption_returns_lists_as_ciphertext(self):
        """decryptCredentials=False promises the raw API values, so the
        encrypted lists stay ciphertext too."""
        encrypted = self._encrypted_entry()
        client = VaultClient(EchoServer(response=[encrypted]), KEY)

        [entry] = client.get(GetVaultEntriesFilters(decryptCredentials=False))

        self.assertEqual(
            [f.value for f in entry.additional_fields],
            [f["value"] for f in encrypted["additional_fields"]],
        )
        self.assertEqual(
            entry.security_questions[0].answer,
            encrypted["security_questions"][0]["answer"],
        )


class TestVaultUpdate(unittest.TestCase):
    def test_update_sends_tfa_methods_as_given_and_replacement_lists_encrypted(self):
        """PUT replaces the stored lists, so an update carries the full new
        lists: tfa_methods as plaintext enum values, additional fields and
        security questions encrypted like on create."""
        server = EchoServer()
        result = VaultClient(server, KEY).update(
            VaultEntryInput(
                domain="example.com",
                permissioned_user_id="user123",
                tfa_methods=["AUTHENTICATOR", "SMS"],
                additional_fields=[ADDITIONAL_FIELDS[6], ADDITIONAL_FIELDS[8]],
                security_questions=[VaultSecurityQuestion(question="Colour?", answer="Teal")],
            )
        )

        method, path, body = server.calls[0]
        self.assertEqual((method, path), ("PUT", "/vault"))
        self.assertEqual(body["tfa_methods"], ["AUTHENTICATOR", "SMS"])
        self.assertEqual(
            decrypt_data(body["additional_fields"][0]["value"], KEY),
            ADDITIONAL_FIELDS[6].value,
        )
        self.assertEqual(decrypt_data(body["security_questions"][0]["answer"], KEY), "Teal")
        self.assertEqual(result.additional_fields, [ADDITIONAL_FIELDS[6], ADDITIONAL_FIELDS[8]])


class TestVaultTfaCode(unittest.TestCase):
    CODE = {"type": "authenticator", "code": "123456", "expires_in_seconds": 20}

    def test_get_tfa_code_sends_method_and_field_as_query_parameters(self):
        """An entry with several TFA methods needs ``method`` (else the API
        answers 400), and ``field`` selects a Totp additional field instead of
        the built-in seed."""
        server = EchoServer(response=self.CODE)
        client = VaultClient(server, KEY)

        client.get_tfa_code("user123", "example.com", method="EMAIL")
        client.get_tfa_code(
            "user123", "example.com", method="AUTHENTICATOR", field="Backup authenticator"
        )

        self.assertEqual(
            [path for _, path, _ in server.calls],
            [
                "/vault/tfa-code?permissioned_user_id=user123&domain=example.com&method=EMAIL",
                "/vault/tfa-code?permissioned_user_id=user123&domain=example.com"
                "&method=AUTHENTICATOR&field=Backup+authenticator",
            ],
        )

    def test_get_tfa_code_without_options_sends_only_the_entry_identity(self):
        """Without method or field the request is unchanged, so single-method
        entries keep working."""
        server = EchoServer(response=self.CODE)

        code = VaultClient(server, KEY).get_tfa_code("user123", "example.com")

        self.assertEqual(
            server.calls[0][1],
            "/vault/tfa-code?permissioned_user_id=user123&domain=example.com",
        )
        self.assertEqual(code.code, "123456")

    def test_get_tfa_code_rejects_field_with_a_method_other_than_authenticator(self):
        """A Totp field is an authenticator seed, so the API always answers
        400 for field with another method; the SDK fails before sending."""
        server = EchoServer(response=self.CODE)
        with self.assertRaisesRegex(ValueError, "field requires method AUTHENTICATOR"):
            VaultClient(server, KEY).get_tfa_code(
                "user123", "example.com", method="EMAIL", field="Backup authenticator"
            )
        self.assertEqual(server.calls, [])

    def test_get_tfa_code_sends_an_empty_field_instead_of_dropping_it(self):
        """Dropping an empty field would silently return the built-in seed's
        code; sending it lets the API reject the unknown field."""
        server = EchoServer(response=self.CODE)
        VaultClient(server, KEY).get_tfa_code("user123", "example.com", field="")
        self.assertTrue(server.calls[0][1].endswith("&field="))


class TestPinnedSettings(unittest.TestCase):
    def test_create_and_update_send_pinned_settings_to_the_api(self):
        """Both POST and PUT bodies carry pinned_settings when given."""
        server = EchoServer(response={"permissioned_user_id": "u1", "domain": "example.com"})
        client = VaultClient(server, KEY)
        entry = VaultEntryInput(
            domain="example.com",
            permissioned_user_id="u1",
            persist_cookies=True,
            pinned_settings=["persist_cookies"],
        )
        client.create(entry)
        client.update(entry)
        self.assertEqual([c[0] for c in server.calls], ["POST", "PUT"])
        for _, _, body in server.calls:
            self.assertEqual(body["pinned_settings"], ["persist_cookies"])

    def test_create_omits_pinned_settings_when_empty(self):
        server = EchoServer()
        VaultClient(server, KEY).create(
            VaultEntryInput(domain="example.com", permissioned_user_id="u1", pinned_settings=[])
        )
        self.assertNotIn("pinned_settings", server.calls[0][2])


SITE_SETTINGS = {
    "id": "00000000-0000-0000-0000-000000000001",
    "domain": "example.com",
    "settings": {"max_concurrency": 3, "persist_cookies": True},
    "entry_count": 4,
    "overrides": {"max_concurrency": 1},
    "unknown_future_key": 1,
}


class TestSiteSettings(unittest.TestCase):
    def test_list_site_settings_returns_dataclasses_with_unset_values_as_none(self):
        """A domain default the API reports as null (or omits) means the
        platform default applies, and is None on the dataclass."""
        server = EchoServer(response=[SITE_SETTINGS])
        result = VaultClient(server, KEY).list_site_settings()

        self.assertEqual(server.calls[0], ("GET", "/vault/site-settings", None))
        self.assertIsInstance(result[0], SiteSettings)
        self.assertIsInstance(result[0].settings, SiteSettingsValues)
        self.assertEqual(result[0].settings.max_concurrency, 3)
        self.assertIs(result[0].settings.persist_cookies, True)
        self.assertIsNone(result[0].settings.login_workflow_id)
        self.assertEqual(result[0].entry_count, 4)
        self.assertEqual(result[0].overrides, {"max_concurrency": 1})

    def test_update_site_settings_sends_only_the_settings_that_were_given(self):
        """A setting that is not passed must stay out of the PATCH body so the
        domain keeps its value."""
        server = EchoServer(response=SITE_SETTINGS)
        result = VaultClient(server, KEY).update_site_settings(
            "example.com", max_concurrency=3, persist_cookies=False
        )
        self.assertEqual(
            server.calls[0],
            (
                "PATCH",
                "/vault/site-settings",
                {"domain": "example.com", "max_concurrency": 3, "persist_cookies": False},
            ),
        )
        self.assertIsInstance(result, SiteSettings)

    def test_update_site_settings_sends_none_as_an_explicit_null(self):
        """None clears a default so the platform default applies; it only
        reaches the API as a null, not as an omitted key."""
        server = EchoServer(response=SITE_SETTINGS)
        VaultClient(server, KEY).update_site_settings(
            "example.com",
            max_concurrency=None,
            expiry_time_from_last_use=None,
            login_workflow_id=None,
        )
        self.assertEqual(
            server.calls[0][2],
            {
                "domain": "example.com",
                "max_concurrency": None,
                "expiry_time_from_last_use": None,
                "login_workflow_id": None,
            },
        )

    def test_update_site_settings_requires_a_domain(self):
        server = EchoServer(response=SITE_SETTINGS)
        with self.assertRaisesRegex(ValueError, "domain is required"):
            VaultClient(server, KEY).update_site_settings("")
        self.assertEqual(server.calls, [])

    def test_list_site_settings_entries_queries_by_domain_and_parses_entries(self):
        server = EchoServer(
            response=[
                {"id": "e1", "permissioned_user_id": "u1", "overridden": ["max_concurrency"]},
                {"id": "e2", "permissioned_user_id": "u2", "overridden": []},
            ]
        )
        result = VaultClient(server, KEY).list_site_settings_entries("example.com")
        self.assertEqual(
            server.calls[0], ("GET", "/vault/site-settings/entries?domain=example.com", None)
        )
        self.assertEqual(
            result,
            [
                SiteSettingsEntry(id="e1", permissioned_user_id="u1", overridden=["max_concurrency"]),
                SiteSettingsEntry(id="e2", permissioned_user_id="u2", overridden=[]),
            ],
        )

    def test_apply_site_settings_defaults_without_entry_ids_omits_the_key(self):
        """Omitting entry_ids resets every entry on the domain."""
        server = EchoServer(response=SITE_SETTINGS)
        result = VaultClient(server, KEY).apply_site_settings_defaults("example.com")
        self.assertEqual(
            server.calls[0],
            ("PATCH", "/vault/site-settings/entries", {"domain": "example.com"}),
        )
        self.assertIsInstance(result, SiteSettings)

    def test_apply_site_settings_defaults_sends_the_given_entry_ids(self):
        server = EchoServer(response=SITE_SETTINGS)
        VaultClient(server, KEY).apply_site_settings_defaults("example.com", ["e1", "e2"])
        self.assertEqual(server.calls[0][2], {"domain": "example.com", "entry_ids": ["e1", "e2"]})

    def test_apply_site_settings_defaults_rejects_an_empty_entry_id_list(self):
        """The API requires at least one id when entry_ids is present; an empty
        list must not silently mean "every entry" either."""
        server = EchoServer(response=SITE_SETTINGS)
        with self.assertRaisesRegex(ValueError, "entry_ids must not be empty"):
            VaultClient(server, KEY).apply_site_settings_defaults("example.com", [])
        self.assertEqual(server.calls, [])

    def test_get_site_settings_overrides_queries_by_user_id_and_domain(self):
        server = EchoServer(
            response={"id": "e1", "domain": "example.com", "overridden": ["max_concurrency"]}
        )
        result = VaultClient(server, KEY).get_site_settings_overrides("user123", "example.com")

        self.assertEqual(
            server.calls[0][1],
            "/vault/site-settings/overrides?permissioned_user_id=user123&domain=example.com",
        )
        self.assertEqual(
            result,
            SiteSettingsEntryOverrides(
                id="e1", domain="example.com", overridden=["max_concurrency"]
            ),
        )

    def test_get_site_settings_overrides_requires_a_domain(self):
        server = EchoServer()
        with self.assertRaisesRegex(ValueError, "domain is required"):
            VaultClient(server, KEY).get_site_settings_overrides("user123", "")
        self.assertEqual(server.calls, [])

    def test_reset_site_settings_overrides_sends_user_id_keys_and_domain(self):
        server = EchoServer(response={"id": "e1", "domain": "example.com", "overridden": []})
        VaultClient(server, KEY).reset_site_settings_overrides(
            "user123", ["persist_cookies", "login_workflow_id"], domain="example.com"
        )
        self.assertEqual(
            server.calls[0],
            (
                "PATCH",
                "/vault/site-settings/overrides",
                {
                    "permissioned_user_id": "user123",
                    "keys": ["persist_cookies", "login_workflow_id"],
                    "domain": "example.com",
                },
            ),
        )

    def test_reset_site_settings_overrides_requires_a_domain(self):
        server = EchoServer()
        with self.assertRaisesRegex(ValueError, "domain is required"):
            VaultClient(server, KEY).reset_site_settings_overrides(
                "user123", ["max_concurrency"], ""
            )
        self.assertEqual(server.calls, [])

    def test_reset_site_settings_overrides_requires_at_least_one_key(self):
        server = EchoServer()
        with self.assertRaisesRegex(ValueError, "keys must name at least one"):
            VaultClient(server, KEY).reset_site_settings_overrides("user123", [], "example.com")
        self.assertEqual(server.calls, [])

    def test_module_level_helpers_delegate_to_the_default_client(self):
        fake = SimpleNamespace(vault=mock.Mock())
        with mock.patch.object(cloudcruise._default, "get_client", return_value=fake):
            cloudcruise.vault.update_site_settings("example.com", max_concurrency=None)
            cloudcruise.vault.apply_site_settings_defaults("example.com", ["e1"])
        update_kwargs = fake.vault.update_site_settings.call_args
        self.assertEqual(update_kwargs.args, ("example.com",))
        self.assertIsNone(update_kwargs.kwargs["max_concurrency"])
        self.assertIs(
            update_kwargs.kwargs["persist_cookies"], cloudcruise.vault.UNSET
        )
        fake.vault.apply_site_settings_defaults.assert_called_once_with("example.com", ["e1"])


LOGIN_CONFIG = {
    "proactive": {
        "enabled": True,
        "lead_time_seconds": 600,
        "window": {"timezone": "UTC", "days": [1, 2, 3]},
    },
    "failure_policy": {"max_consecutive_failures": 5, "pause_on_invalid_credentials": True},
}

LOGIN_STATE = {
    "consecutive_failures": 3,
    "last_login_run_id": "run-1",
    "last_login_status": "execution.failed",
    "paused_at": "2026-12-01T00:00:00Z",
    "paused_reason": "max_consecutive_failures",
}

SITE_ENTRY = {
    "id": "e1",
    "permissioned_user_id": "u1",
    "user_alias": "Front desk",
    "overridden": ["login_config"],
    "login_config": {"failure_policy": {"max_consecutive_failures": 2}},
    "login_state": LOGIN_STATE,
    "renews_without_expiry": True,
    "expiry_time_from_last_use": "0 seconds",
    "expiry_time_from_session_data_set": None,
    "unknown_future_key": 1,
}


class TestLoginSettings(unittest.TestCase):
    def test_update_site_settings_sends_login_workflow_id_and_login_config_as_given(self):
        """A domain's login workflow and login settings travel in the same
        PATCH body as its other defaults, with the config dict unchanged."""
        server = EchoServer(response=SITE_SETTINGS)
        VaultClient(server, KEY).update_site_settings(
            "example.com", login_workflow_id="wf-1", login_config=LOGIN_CONFIG
        )
        self.assertEqual(
            server.calls[0],
            (
                "PATCH",
                "/vault/site-settings",
                {
                    "domain": "example.com",
                    "login_workflow_id": "wf-1",
                    "login_config": LOGIN_CONFIG,
                },
            ),
        )

    def test_update_site_settings_sends_none_login_config_as_an_explicit_null(self):
        """None clears the domain's login settings; the API only clears on a
        null, an omitted key would keep the stored value."""
        server = EchoServer(response=SITE_SETTINGS)
        VaultClient(server, KEY).update_site_settings("example.com", login_config=None)
        self.assertEqual(server.calls[0][2], {"domain": "example.com", "login_config": None})

    def test_update_site_settings_leaves_login_config_out_when_not_given(self):
        """Changing another default must not touch the domain's login settings."""
        server = EchoServer(response=SITE_SETTINGS)
        VaultClient(server, KEY).update_site_settings("example.com", persist_cookies=True)
        self.assertNotIn("login_config", server.calls[0][2])

    def test_list_site_settings_parses_login_config_and_login_problems(self):
        """The domain's login_config is returned as sent, and login_problems
        counts paused and failing entries."""
        response = dict(
            SITE_SETTINGS,
            settings={"login_workflow_id": "wf-1", "login_config": LOGIN_CONFIG},
            login_problems={"paused": 1, "failing": 2},
        )
        result = VaultClient(EchoServer(response=[response]), KEY).list_site_settings()[0]
        self.assertEqual(result.settings.login_workflow_id, "wf-1")
        self.assertEqual(result.settings.login_config, LOGIN_CONFIG)
        self.assertEqual(result.login_problems, SiteSettingsLoginProblems(paused=1, failing=2))

    def test_list_site_settings_defaults_missing_login_fields_to_none_and_zero_counts(self):
        """A response without the login fields (an API from before them) must
        still parse: no login settings and no login problems."""
        result = VaultClient(EchoServer(response=[SITE_SETTINGS]), KEY).list_site_settings()[0]
        self.assertIsNone(result.settings.login_config)
        self.assertEqual(result.login_problems, SiteSettingsLoginProblems(paused=0, failing=0))

    def test_list_site_settings_entries_parses_login_and_expiry_fields(self):
        """Each entry carries its own login settings, the read-only login
        record, the renews-without-expiry warning and its own expiry values;
        unknown keys are ignored."""
        server = EchoServer(response=[SITE_ENTRY])
        result = VaultClient(server, KEY).list_site_settings_entries("example.com")
        self.assertEqual(
            result,
            [
                SiteSettingsEntry(
                    id="e1",
                    permissioned_user_id="u1",
                    overridden=["login_config"],
                    user_alias="Front desk",
                    login_config={"failure_policy": {"max_consecutive_failures": 2}},
                    login_state=LOGIN_STATE,
                    renews_without_expiry=True,
                    expiry_time_from_last_use="0 seconds",
                    expiry_time_from_session_data_set=None,
                )
            ],
        )

    def test_list_site_settings_entries_defaults_missing_login_fields(self):
        """An entry without the login fields uses the domain's login settings
        (None), has no login record ({}) and no warning (False)."""
        server = EchoServer(response=[{"id": "e1", "permissioned_user_id": "u1"}])
        entry = VaultClient(server, KEY).list_site_settings_entries("example.com")[0]
        self.assertIsNone(entry.login_config)
        self.assertEqual(entry.login_state, {})
        self.assertIs(entry.renews_without_expiry, False)
        self.assertIsNone(entry.expiry_time_from_last_use)

    def test_get_site_settings_overrides_parses_the_entry_login_fields(self):
        """The overrides of one entry include its own login workflow, login
        settings and login record."""
        server = EchoServer(
            response={
                "id": "e1",
                "domain": "example.com",
                "overridden": ["login_workflow_id"],
                "login_workflow_id": "wf-2",
                "login_config": None,
                "login_state": LOGIN_STATE,
            }
        )
        result = VaultClient(server, KEY).get_site_settings_overrides("u1", "example.com")
        self.assertEqual(
            result,
            SiteSettingsEntryOverrides(
                id="e1",
                domain="example.com",
                overridden=["login_workflow_id"],
                login_workflow_id="wf-2",
                login_config=None,
                login_state=LOGIN_STATE,
            ),
        )

    def test_update_site_settings_entry_login_sends_only_the_given_keys(self):
        """A key that is not passed must stay out of the body so the entry
        keeps its value; the response is parsed as the updated entry."""
        server = EchoServer(response=SITE_ENTRY)
        result = VaultClient(server, KEY).update_site_settings_entry_login(
            "example.com", "e1", login_config=LOGIN_CONFIG
        )
        self.assertEqual(
            server.calls[0],
            (
                "PATCH",
                "/vault/site-settings/entries/login",
                {"domain": "example.com", "entry_id": "e1", "login_config": LOGIN_CONFIG},
            ),
        )
        self.assertIsInstance(result, SiteSettingsEntry)
        self.assertIs(result.renews_without_expiry, True)

    def test_update_site_settings_entry_login_sends_none_as_an_explicit_null(self):
        """None makes the entry use the domain's login workflow and settings
        again; the API only does that on a null, not on an omitted key."""
        server = EchoServer(response=SITE_ENTRY)
        VaultClient(server, KEY).update_site_settings_entry_login(
            "example.com", "e1", login_workflow_id=None, login_config=None
        )
        self.assertEqual(
            server.calls[0][2],
            {
                "domain": "example.com",
                "entry_id": "e1",
                "login_workflow_id": None,
                "login_config": None,
            },
        )

    def test_update_site_settings_entry_login_without_any_setting_raises_before_the_request(self):
        """The API rejects a request with neither login_workflow_id nor
        login_config, so the SDK fails early without a network call."""
        server = EchoServer(response=SITE_ENTRY)
        with self.assertRaisesRegex(ValueError, "login_workflow_id or login_config"):
            VaultClient(server, KEY).update_site_settings_entry_login("example.com", "e1")
        self.assertEqual(server.calls, [])

    def test_update_site_settings_entry_login_requires_domain_and_entry_id(self):
        """Both identify the entry in the request body; without them the API
        cannot find it, so the SDK fails early without a network call."""
        server = EchoServer(response=SITE_ENTRY)
        client = VaultClient(server, KEY)
        with self.assertRaisesRegex(ValueError, "domain is required"):
            client.update_site_settings_entry_login("", "e1", login_config=None)
        with self.assertRaisesRegex(ValueError, "entry_id is required"):
            client.update_site_settings_entry_login("example.com", "", login_config=None)
        self.assertEqual(server.calls, [])

    def test_module_level_update_site_settings_entry_login_passes_unset_through(self):
        """The module-level helper forwards UNSET for a key not given, so the
        client leaves it out of the request instead of sending a null."""
        fake = SimpleNamespace(vault=mock.Mock())
        with mock.patch.object(cloudcruise._default, "get_client", return_value=fake):
            cloudcruise.vault.update_site_settings_entry_login(
                "example.com", "e1", login_workflow_id=None
            )
        call = fake.vault.update_site_settings_entry_login.call_args
        self.assertEqual(call.args, ("example.com", "e1"))
        self.assertIsNone(call.kwargs["login_workflow_id"])
        self.assertIs(call.kwargs["login_config"], cloudcruise.vault.UNSET)


if __name__ == "__main__":
    unittest.main()
