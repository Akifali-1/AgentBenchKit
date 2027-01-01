"""Unit tests for recursive secret redaction utilities."""

from __future__ import annotations

import copy
import time
from types import MappingProxyType
from typing import Any

import pytest

from agentbenchkit.reporting import (
    DEFAULT_REDACTION_REPLACEMENT,
    DEFAULT_SENSITIVE_KEYS,
    is_sensitive_key,
    redact_secrets,
)
from agentbenchkit.reporting import redaction as redaction_module


def _fake_sk_key() -> str:
    return "sk-" + "testFAKE000000000000"


def _fake_ghp_token() -> str:
    return "ghp_" + "FAKEtokenExample000000000000"


def _fake_gho_token() -> str:
    return "gho_" + "FAKEoauthExample000000000000"


def _fake_github_pat() -> str:
    return "github_pat_" + "FAKE00000000_000000000000"


def _fake_aws_key() -> str:
    return "AKIA" + "FAKEEXAMPLE00000"


def _fake_aws_sts_key() -> str:
    return "ASIA" + "FAKEEXAMPLE00000"


def _fake_google_key() -> str:
    return "AIza" + "FAKE_EXAMPLE_KEY_000000"


def _fake_slack_token(kind: str = "b") -> str:
    return f"xox{kind}-" + "000000000-FAKEEXAMPLE"


def _fake_gh_token(prefix: str) -> str:
    return f"{prefix}_" + "FAKEtokenExample000000000000"


def _fake_hf_token() -> str:
    return "hf_" + "FAKEhuggingFaceExample0000"


def _fake_jwt() -> str:
    part1 = "eyJ" + "hbGciOiJIUzI1NiJ9"
    part2 = "eyJ" + "zdWIiOiJmYWtlLXVzZXIifQ"
    part3 = "ZmFrZVNpZ25hdHVyZTAwMDA"
    return f"{part1}.{part2}.{part3}"


def _fake_pem_block(label: str = "FAKE ") -> str:
    header = "-----BEGIN " + f"{label}PRIVATE KEY-----"
    footer = "-----END " + f"{label}PRIVATE KEY-----"
    return f"{header}\nMIIFAKE000000000000000000\n{footer}"


def test_public_exports_match_module() -> None:
    assert DEFAULT_REDACTION_REPLACEMENT == "[REDACTED]"
    assert isinstance(DEFAULT_SENSITIVE_KEYS, frozenset)
    assert "api_key" in DEFAULT_SENSITIVE_KEYS
    assert DEFAULT_REDACTION_REPLACEMENT == redaction_module.DEFAULT_REDACTION_REPLACEMENT
    assert DEFAULT_SENSITIVE_KEYS is redaction_module.DEFAULT_SENSITIVE_KEYS
    assert is_sensitive_key is redaction_module.is_sensitive_key
    assert redact_secrets is redaction_module.redact_secrets


@pytest.mark.parametrize(
    "key",
    [
        "api_key",
        "API-Key",
        "api key",
        "x-api-key",
        "X_API_KEY",
        "openai_api_key",
        "openaiApiKey",
        "authorization",
        "Proxy-Authorization",
        "access_token",
        "refresh_token",
        "id_token",
        "auth_token",
        "bearer_token",
        "session_token",
        "csrf_token",
        "xsrf_token",
        "client_secret",
        "secret_key",
        "aws_secret_access_key",
        "password",
        "passwd",
        "passphrase",
        "db_password",
        "cookie",
        "set-cookie",
        "private_key",
        "rsa_private_key",
        "secret",
        "webhook_secret",
        "webhookSecret",
        "signingSecret",
        "myAPISecret",
        "github_token",
        "slack_token",
        "jwt_token",
        "session_cookie",
        "botSlackToken",
        "app_session_cookie",
        "token",
        "credential",
        "credentials",
        "bearer",
        "session_id",
    ],
)
def test_is_sensitive_key_matches_expected_names(key: str) -> None:
    assert is_sensitive_key(key) is True


@pytest.mark.parametrize(
    "key",
    [
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "max_tokens",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "reasoning_tokens",
        "promptTokens",
        "completionTokens",
        "totalTokens",
        "maxTokens",
        "token_count",
        "token_usage",
        "token_limit",
        "tokens",
        "eos_token",
        "pad_token",
        "model",
        "temperature",
        "author",
        "cache_key",
        "notasecret",
        "",
        "   ",
    ],
)
def test_is_sensitive_key_avoids_false_positives(key: str) -> None:
    assert is_sensitive_key(key) is False


def test_token_usage_metrics_are_preserved() -> None:
    payload = {
        "model": "gpt-test",
        "usage": {
            "prompt_tokens": 120,
            "completion_tokens": 45,
            "total_tokens": 165,
            "max_tokens": 1024,
        },
        "summary": "prompt_tokens=120 completion_tokens=45 total_tokens=165",
    }

    result = redact_secrets(payload)

    assert result == payload
    assert result is not payload
    assert result["usage"] is not payload["usage"]


def test_nested_containers_and_mapping_proxy_without_mutation() -> None:
    nested_list = ["ok", {"client_secret": "fake-client-val", "count": 2}]
    proxy = MappingProxyType(
        {
            "API-Key": "fake-key-val",
            "meta": ("safe", {"session_id": "sess-fake-123"}),
        }
    )
    payload: dict[str, Any] = {
        "headers": {"Authorization": "Bearer fakeTokValue123"},
        "items": nested_list,
        "readonly": proxy,
        "tags": {"ok", _fake_sk_key()},
        "frozen": frozenset({"keep", _fake_ghp_token()}),
        "score": 0.95,
        "passed": True,
        "error": None,
        "raw": b"binary-bytes",
    }
    snapshot = {
        "headers": copy.deepcopy(payload["headers"]),
        "items": copy.deepcopy(nested_list),
        "readonly": dict(proxy),
        "tags": set(payload["tags"]),
        "frozen": frozenset(payload["frozen"]),
    }

    result = redact_secrets(payload)

    assert result == {
        "headers": {"Authorization": "[REDACTED]"},
        "items": ["ok", {"client_secret": "[REDACTED]", "count": 2}],
        "readonly": {
            "API-Key": "[REDACTED]",
            "meta": ("safe", {"session_id": "[REDACTED]"}),
        },
        "tags": {"ok", "[REDACTED]"},
        "frozen": frozenset({"keep", "[REDACTED]"}),
        "score": 0.95,
        "passed": True,
        "error": None,
        "raw": b"binary-bytes",
    }

    assert isinstance(result["readonly"], dict)
    assert isinstance(result["readonly"]["meta"], tuple)
    assert isinstance(result["tags"], set)
    assert isinstance(result["frozen"], frozenset)

    # Verify caller inputs were never mutated.
    assert payload["headers"] == snapshot["headers"]
    assert payload["items"] == snapshot["items"]
    assert dict(payload["readonly"]) == snapshot["readonly"]
    assert payload["tags"] == snapshot["tags"]
    assert payload["frozen"] == snapshot["frozen"]
    assert result["items"] is not nested_list
    assert result["items"][1] is not nested_list[1]


def test_extra_keys_and_custom_replacement() -> None:
    payload = {
        "Tenant-Secret-Code": "fake-tenant-01",
        "url": "https://example.invalid/run?tenant_secret_code=fake-tenant-01&mode=eval",
        "plain": "unchanged",
    }

    result = redact_secrets(
        payload,
        extra_keys=("tenant_secret_code", "  ", ""),
        replacement="***",
    )

    assert result == {
        "Tenant-Secret-Code": "***",
        "url": "https://example.invalid/run?tenant_secret_code=***&mode=eval",
        "plain": "unchanged",
    }


def test_custom_replacement_with_regex_backslash() -> None:
    text = "Bearer fakeHeaderToken123"
    assert redact_secrets(text, replacement=r"\1<masked>") == r"Bearer \1<masked>"


def test_inline_secret_prefixes_are_redacted() -> None:
    text = (
        f"openai={_fake_sk_key()} "
        f"ghp={_fake_ghp_token()} "
        f"gho={_fake_gho_token()} "
        f"pat={_fake_github_pat()} "
        f"aws={_fake_aws_key()}"
    )

    assert redact_secrets(text) == (
        "openai=[REDACTED] ghp=[REDACTED] gho=[REDACTED] pat=[REDACTED] aws=[REDACTED]"
    )


def test_non_secret_prefix_like_words_are_untouched() -> None:
    text = "task-1234567890123456 risk-assessment-checklist Basic settings ok"
    assert redact_secrets(text) == text


def test_bearer_and_basic_auth_headers_inline() -> None:
    fake_basic = "dXNlcjp" + "mYWtlLXBhc3M="
    assert redact_secrets("Authorization: Bearer fakeTokenValue12345") == (
        "Authorization: Bearer [REDACTED]"
    )
    assert redact_secrets(f"Authorization: Basic {fake_basic}") == (
        "Authorization: Basic [REDACTED]"
    )
    assert redact_secrets("Authorization: CustomScheme fakeRawValue") == (
        "Authorization: [REDACTED]"
    )


def test_pem_private_key_block_redacted_multiline() -> None:
    text = f"prefix\n{_fake_pem_block()}\nsuffix"
    assert redact_secrets(text) == "prefix\n[REDACTED]\nsuffix"


def test_url_query_and_header_key_value_redaction() -> None:
    url = "https://example.invalid/v1/run?api_key=abc123&mode=test&total_tokens=99"
    assert redact_secrets(url) == (
        "https://example.invalid/v1/run?api_key=[REDACTED]&mode=test&total_tokens=99"
    )

    headers = (
        "X-API-Key: fake-header-val\n"
        "Cookie: session_id=fake123; theme=dark\n"
        "Set-Cookie: session_id=fake123; HttpOnly\n"
        "Content-Type: application/json"
    )
    assert redact_secrets(headers) == (
        "X-API-Key: [REDACTED]\n"
        "Cookie: [REDACTED]\n"
        "Set-Cookie: [REDACTED]\n"
        "Content-Type: application/json"
    )

    note = "api_key: fake123, mode: eval"
    assert redact_secrets(note) == "api_key: [REDACTED], mode: eval"
    assert redact_secrets("api_key: , mode=eval") == "api_key: , mode=eval"


def test_empty_string_and_idempotency() -> None:
    assert redact_secrets("") == ""
    payload = {
        "url": "https://example.invalid/run?api_key=abc123&mode=test",
        "auth": "Authorization: Bearer fakeTokenValue12345",
        "header": "X-API-Key: fake-header-val",
        "note": "api_key: fake123, mode: eval",
        "key": _fake_sk_key(),
    }
    once = redact_secrets(payload)
    twice = redact_secrets(once)
    assert twice == once


def test_non_string_mapping_keys_preserved_and_values_redacted() -> None:
    payload: dict[Any, Any] = {1: "ok", 2: _fake_aws_key()}
    result = redact_secrets(payload)
    assert result == {1: "ok", 2: "[REDACTED]"}


def test_cyclic_references_and_shared_dags() -> None:
    cyclic_dict: dict[str, Any] = {"name": "root"}
    cyclic_dict["self"] = cyclic_dict

    cyclic_list: list[Any] = ["ok"]
    cyclic_list.append(cyclic_list)

    inner: list[Any] = []
    cyclic_tuple = (inner,)
    inner.append(cyclic_tuple)

    result_dict = redact_secrets(cyclic_dict)
    assert result_dict == {"name": "root", "self": "[CIRCULAR]"}

    result_list = redact_secrets(cyclic_list)
    assert result_list == ["ok", "[CIRCULAR]"]

    result_tuple = redact_secrets(cyclic_tuple)
    assert result_tuple == (["[CIRCULAR]"],)

    # Shared non-cyclic references must still be fully traversed.
    shared = {"password": "fake-password-value", "mode": "test"}
    dag = [shared, shared]
    result_dag = redact_secrets(dag)
    assert result_dag == [
        {"password": "[REDACTED]", "mode": "test"},
        {"password": "[REDACTED]", "mode": "test"},
    ]
    assert result_dag[0] is not result_dag[1]
    assert shared == {"password": "fake-password-value", "mode": "test"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("error: api_key: secret123", "error: api_key: [REDACTED]"),
        ("note: ok, api_key: fake123", "note: ok, api_key: [REDACTED]"),
        (
            "Headers: Authorization: CustomScheme rawval",
            "Headers: Authorization: [REDACTED]",
        ),
        (
            "Request failed: X-API-Key: fake-header-val",
            "Request failed: X-API-Key: [REDACTED]",
        ),
        ("status: 401, password: myvalue123", "status: 401, password: [REDACTED]"),
        ("INFO: client_secret: supersecret", "INFO: client_secret: [REDACTED]"),
        ("X-API-Key:fake-val", "X-API-Key:[REDACTED]"),
        ('api_key: "quoted secret, value"', 'api_key: "[REDACTED]"'),
        ("api_key: 'single quoted'", "api_key: '[REDACTED]'"),
        ("token://example.invalid/path", "token://example.invalid/path"),
    ],
)
def test_inline_headers_same_line_and_no_space(raw: str, expected: str) -> None:
    assert redact_secrets(raw) == expected


def test_pem_unclosed_headers_are_linear_time() -> None:
    unclosed = ("-----BEGIN " + "PRIVATE KEY-----") * 4000
    start = time.perf_counter()
    assert redact_secrets(unclosed) == unclosed
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 20.0

    mixed = ("-----BEGIN " + "PRIVATE KEY-----") * 2000 + ("-----END " + "PRIVATE KEY-----")
    assert redact_secrets(mixed) == "[REDACTED]"

    cert = "-----BEGIN CERTIFICATE-----\nMIIFAKE0000\n-----END CERTIFICATE-----"
    assert redact_secrets(cert) == cert
    assert redact_secrets(_fake_pem_block("RSA ")) == "[REDACTED]"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('password="my secret pass"', 'password="[REDACTED]"'),
        ("api_key='abc 123'", "api_key='[REDACTED]'"),
        (
            '{"api_key": "fake123456", "password": "hunter2"}',
            '{"api_key": "[REDACTED]", "password": "[REDACTED]"}',
        ),
        (
            '{"api_key": "fake123456", "total_tokens": 42, "prompt_tokens": "10"}',
            '{"api_key": "[REDACTED]", "total_tokens": 42, "prompt_tokens": "10"}',
        ),
        (
            '{"password": "my \\"secret\\" pass"}',
            '{"password": "[REDACTED]"}',
        ),
        (
            '{"authorization": "Bearer fakeTok123"}',
            '{"authorization": "[REDACTED]"}',
        ),
        (
            "{'api_key': 'fake123456', 'password': 'hunter2'}",
            "{'api_key': '[REDACTED]', 'password': '[REDACTED]'}",
        ),
        ("(api_key=abc123)", "(api_key=[REDACTED])"),
        ("[password=hunter2]", "[password=[REDACTED]]"),
        ("{client_secret=fake123}", "{client_secret=[REDACTED]}"),
        ('(api_key="abc 123")', '(api_key="[REDACTED]")'),
    ],
)
def test_quoted_kv_json_strings_and_grouped_delimiters(raw: str, expected: str) -> None:
    assert redact_secrets(raw) == expected


@pytest.mark.parametrize("bad_extra", ["secret", b"secret"])
def test_extra_keys_rejects_bare_str_or_bytes(bad_extra: Any) -> None:
    with pytest.raises(TypeError):
        is_sensitive_key("secret", extra_keys=bad_extra)
    with pytest.raises(TypeError):
        redact_secrets({"secret": "val"}, extra_keys=bad_extra)


def test_extended_secret_prefix_and_jwt_patterns() -> None:
    text = (
        f"google={_fake_google_key()} "
        f"slackb={_fake_slack_token('b')} "
        f"slackp={_fake_slack_token('p')} "
        f"sts={_fake_aws_sts_key()} "
        f"ghs={_fake_gh_token('ghs')} "
        f"ghu={_fake_gh_token('ghu')} "
        f"ghr={_fake_gh_token('ghr')} "
        f"hf={_fake_hf_token()} "
        f"jwt={_fake_jwt()}"
    )
    assert redact_secrets(text) == (
        "google=[REDACTED] slackb=[REDACTED] slackp=[REDACTED] sts=[REDACTED] "
        "ghs=[REDACTED] ghu=[REDACTED] ghr=[REDACTED] hf=[REDACTED] jwt=[REDACTED]"
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://alice:fakePass123@example.invalid/path",
            "https://alice:[REDACTED]@example.invalid/path",
        ),
        (
            "redis://:fakeRedisPass@cache.internal:6379/0",
            "redis://:[REDACTED]@cache.internal:6379/0",
        ),
        (
            "https://api_key:fakePass@example.invalid/path",
            "https://api_key:[REDACTED]@example.invalid/path",
        ),
        (
            "https://example.invalid:8443/path",
            "https://example.invalid:8443/path",
        ),
        (
            "https://example.invalid/path?email=user@host",
            "https://example.invalid/path?email=user@host",
        ),
    ],
)
def test_url_userinfo_redaction(raw: str, expected: str) -> None:
    assert redact_secrets(raw) == expected


@pytest.mark.parametrize(
    "phrase",
    [
        "Basic Settings",
        "Basic configuration",
        "Basic Information",
        "basic parameters",
        "BASIC OVERVIEW",
    ],
)
def test_basic_auth_ignores_plain_english_phrases(phrase: str) -> None:
    assert redact_secrets(phrase) == phrase


def test_basic_auth_redacts_unpadded_mixed_case_base64() -> None:
    unpadded = "dXNlcj" + "pwYXNz"
    assert redact_secrets(f"Authorization: Basic {unpadded}") == ("Authorization: Basic [REDACTED]")


@pytest.mark.parametrize(
    "replacement",
    ["[REDACTED]", "[REDACTED BY POLICY]", "REDACTED BY POLICY"],
)
def test_idempotency_with_spaced_replacements_and_auth_kv(replacement: str) -> None:
    auth_kv = "Authorization=Bearer fakeToken12345"
    once_auth = redact_secrets(auth_kv, replacement=replacement)
    assert once_auth == f"Authorization=Bearer {replacement}"
    assert redact_secrets(once_auth, replacement=replacement) == once_auth

    fake_basic = "dXNlcjp" + "mYWtlLXBhc3M="
    samples = [
        "https://example.invalid/run?api_key=abc123&mode=test",
        'password="my secret pass"',
        '{"api_key": "fake123456", "password": "hunter2"}',
        "error: api_key: fake123, mode: eval",
        "Authorization: Bearer fakeToken12345",
        f"Authorization: Basic {fake_basic}",
        "https://alice:fakePass123@example.invalid/path",
        "(api_key=abc123)",
    ]
    for sample in samples:
        once = redact_secrets(sample, replacement=replacement)
        twice = redact_secrets(once, replacement=replacement)
        assert twice == once, f"Not idempotent for {sample!r} with {replacement!r}"
