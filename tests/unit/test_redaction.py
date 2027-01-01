"""Unit tests for recursive secret redaction utilities."""

from __future__ import annotations

import copy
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


def _fake_pem_block() -> str:
    header = "-----BEGIN " + "FAKE PRIVATE KEY-----"
    footer = "-----END " + "FAKE PRIVATE KEY-----"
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
