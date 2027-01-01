"""Recursive secret redaction utilities for AgentBenchKit reports and traces."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

__all__ = [
    "DEFAULT_REDACTION_REPLACEMENT",
    "DEFAULT_SENSITIVE_KEYS",
    "is_sensitive_key",
    "redact_secrets",
]

DEFAULT_REDACTION_REPLACEMENT = "[REDACTED]"
_CIRCULAR_PLACEHOLDER = "[CIRCULAR]"

DEFAULT_SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "access_token",
        "api_key",
        "api_token",
        "auth_token",
        "authorization",
        "bearer",
        "bearer_token",
        "bot_token",
        "client_secret",
        "cookie",
        "credential",
        "credentials",
        "csrf_token",
        "id_token",
        "oauth_token",
        "passphrase",
        "passwd",
        "password",
        "private_key",
        "proxy_authorization",
        "refresh_token",
        "secret",
        "secret_access_key",
        "secret_key",
        "session_id",
        "session_token",
        "set_cookie",
        "token",
        "x_api_key",
        "xsrf_token",
    }
)

_SEPARATOR_RE = re.compile(r"[\s_-]+")


def _normalize_key(key: str) -> str:
    """Lowercase a key and strip separator characters for conservative matching."""
    return _SEPARATOR_RE.sub("", key).strip().lower()


_NORMALIZED_DEFAULT_KEYS: frozenset[str] = frozenset(
    _normalize_key(key) for key in DEFAULT_SENSITIVE_KEYS
)

# High-confidence compound suffixes matched at the end of normalized keys.
# Intentionally excludes bare "token"/"tokens" to avoid false positives on
# LLM accounting fields (e.g. prompt_tokens, total_tokens, max_tokens) and
# tokenizer names (e.g. eos_token, pad_token).
_SENSITIVE_COMPOUND_SUFFIXES: tuple[str, ...] = (
    "accesstoken",
    "apikey",
    "apitoken",
    "authorization",
    "authtoken",
    "bearertoken",
    "bottoken",
    "clientsecret",
    "credential",
    "credentials",
    "csrftoken",
    "idtoken",
    "oauthtoken",
    "passphrase",
    "passwd",
    "password",
    "privatekey",
    "refreshtoken",
    "secretaccesskey",
    "secretkey",
    "sessionid",
    "sessiontoken",
    "setcookie",
    "xsrftoken",
)

# Headers whose entire value (through end of line) should be redacted when
# encountered inline in formatted logs or raw HTTP dumps.
_WHOLE_LINE_HEADER_KEYS: frozenset[str] = frozenset(
    {
        "authorization",
        "cookie",
        "proxyauthorization",
        "setcookie",
    }
)

_PEM_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)

_SECRET_PREFIX_RE = re.compile(
    r"\b(?:"
    r"sk-[A-Za-z0-9_-]{12,}"
    r"|ghp_[A-Za-z0-9]{16,}"
    r"|gho_[A-Za-z0-9]{16,}"
    r"|github_pat_[A-Za-z0-9_]{16,}"
    r"|AKIA[0-9A-Z]{16}"
    r")\b"
)

_BEARER_AUTH_RE = re.compile(
    r"\b(Bearer)([ \t]+)([A-Za-z0-9._~+/=-]{6,})",
    re.IGNORECASE,
)

_BASIC_AUTH_RE = re.compile(
    r"\b(Basic)([ \t]+)([A-Za-z0-9+/=_-]{8,})",
    re.IGNORECASE,
)

_BASIC_BASE64_INDICATOR_RE = re.compile(r"[A-Z0-9+/=_-]")

_INLINE_KV_RE = re.compile(
    r"(?P<prefix>(?:^|[?&;\s,\"']))"
    r"(?P<key>[A-Za-z][A-Za-z0-9_-]{1,63})"
    r"(?P<sep>[ \t]*=[ \t]*)"
    r"(?P<value>[^\s&;#,\"']+)"
)

_INLINE_HEADER_RE = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"(?P<key>[A-Za-z][A-Za-z0-9_-]{1,63})"
    r"(?P<sep>:[ \t]+)"
    r"(?P<value>[^\r\n]+)"
)

_HEADER_SEGMENT_END_RE = re.compile(r"^[^,;\r\n]+")


def _normalize_extra_keys(extra_keys: Iterable[str]) -> frozenset[str]:
    """Normalize caller-provided extra sensitive key names, ignoring blanks."""
    normalized = (_normalize_key(key) for key in extra_keys)
    return frozenset(key for key in normalized if key)


def _is_sensitive_key_normalized(
    key: str,
    normalized_extra_keys: frozenset[str],
) -> bool:
    """Return True if ``key`` matches default or extra sensitive key rules."""
    normalized = _normalize_key(key)
    if not normalized:
        return False
    if normalized in _NORMALIZED_DEFAULT_KEYS or normalized in normalized_extra_keys:
        return True
    if normalized.endswith(_SENSITIVE_COMPOUND_SUFFIXES):
        return True
    # Match separator-delimited trailing "secret" (e.g. webhook_secret) without
    # matching unrelated substrings such as "notasecret".
    segments = [segment for segment in _SEPARATOR_RE.split(key.strip().lower()) if segment]
    return bool(segments and segments[-1] == "secret")


def is_sensitive_key(key: str, *, extra_keys: Iterable[str] = ()) -> bool:
    """Return whether a mapping or header key name should be redacted.

    Matching is case-insensitive and ignores ``-``, ``_``, and whitespace
    separators. Exact matching is used for :data:`DEFAULT_SENSITIVE_KEYS` and
    ``extra_keys``, plus conservative compound suffix matching so harmless AI
    evaluation fields such as ``prompt_tokens``, ``completion_tokens``,
    ``total_tokens``, and ``max_tokens`` are never falsely redacted.
    """
    return _is_sensitive_key_normalized(key, _normalize_extra_keys(extra_keys))


def _is_already_redacted_header_value(value: str, replacement: str) -> bool:
    """Return True when a header value is already fully redacted."""
    if value == replacement:
        return True
    lowered = value.lower()
    if lowered.startswith(("bearer ", "bearer\t", "basic ", "basic\t")):
        parts = value.split(None, 1)
        return len(parts) == 2 and parts[1] == replacement
    return False


def _redact_string(
    text: str,
    *,
    normalized_extra_keys: frozenset[str],
    replacement: str,
) -> str:
    """Redact known inline credential patterns inside a string value."""
    if not text:
        return text

    redacted = _PEM_PRIVATE_KEY_RE.sub(lambda _match: replacement, text)
    redacted = _SECRET_PREFIX_RE.sub(lambda _match: replacement, redacted)
    redacted = _BEARER_AUTH_RE.sub(
        lambda match: f"{match.group(1)}{match.group(2)}{replacement}",
        redacted,
    )

    def _replace_basic(match: re.Match[str]) -> str:
        credential = match.group(3)
        # Avoid redacting plain English phrases such as "Basic settings".
        if len(credential) >= 12 or _BASIC_BASE64_INDICATOR_RE.search(credential):
            return f"{match.group(1)}{match.group(2)}{replacement}"
        return match.group(0)

    redacted = _BASIC_AUTH_RE.sub(_replace_basic, redacted)

    def _replace_kv(match: re.Match[str]) -> str:
        key = match.group("key")
        value = match.group("value")
        if value == replacement:
            return match.group(0)
        if not _is_sensitive_key_normalized(key, normalized_extra_keys):
            return match.group(0)
        return f"{match.group('prefix')}{key}{match.group('sep')}{replacement}"

    redacted = _INLINE_KV_RE.sub(_replace_kv, redacted)

    def _replace_header(match: re.Match[str]) -> str:
        key = match.group("key")
        if not _is_sensitive_key_normalized(key, normalized_extra_keys):
            return match.group(0)
        value = match.group("value")
        if _is_already_redacted_header_value(value, replacement):
            return match.group(0)
        normalized_key = _normalize_key(key)
        if normalized_key in _WHOLE_LINE_HEADER_KEYS:
            return f"{key}{match.group('sep')}{replacement}"
        segment_match = _HEADER_SEGMENT_END_RE.match(value)
        if segment_match is None:
            return match.group(0)
        segment = segment_match.group(0)
        if segment == replacement:
            return match.group(0)
        remainder = value[segment_match.end() :]
        return f"{key}{match.group('sep')}{replacement}{remainder}"

    return _INLINE_HEADER_RE.sub(_replace_header, redacted)


def _redact_value(
    value: Any,
    *,
    normalized_extra_keys: frozenset[str],
    replacement: str,
    active_ids: set[int],
) -> Any:
    """Recursively redact ``value`` without mutating caller containers."""
    if isinstance(value, str):
        return _redact_string(
            value,
            normalized_extra_keys=normalized_extra_keys,
            replacement=replacement,
        )

    if isinstance(value, Mapping):
        container_id = id(value)
        if container_id in active_ids:
            return _CIRCULAR_PLACEHOLDER
        active_ids.add(container_id)
        try:
            result: dict[Any, Any] = {}
            for key, item in value.items():
                if isinstance(key, str) and _is_sensitive_key_normalized(
                    key, normalized_extra_keys
                ):
                    result[key] = replacement
                else:
                    result[key] = _redact_value(
                        item,
                        normalized_extra_keys=normalized_extra_keys,
                        replacement=replacement,
                        active_ids=active_ids,
                    )
            return result
        finally:
            active_ids.remove(container_id)

    if isinstance(value, list):
        container_id = id(value)
        if container_id in active_ids:
            return _CIRCULAR_PLACEHOLDER
        active_ids.add(container_id)
        try:
            return [
                _redact_value(
                    item,
                    normalized_extra_keys=normalized_extra_keys,
                    replacement=replacement,
                    active_ids=active_ids,
                )
                for item in value
            ]
        finally:
            active_ids.remove(container_id)

    if isinstance(value, tuple):
        container_id = id(value)
        if container_id in active_ids:
            return _CIRCULAR_PLACEHOLDER
        active_ids.add(container_id)
        try:
            return tuple(
                _redact_value(
                    item,
                    normalized_extra_keys=normalized_extra_keys,
                    replacement=replacement,
                    active_ids=active_ids,
                )
                for item in value
            )
        finally:
            active_ids.remove(container_id)

    if isinstance(value, set):
        return {
            _redact_value(
                item,
                normalized_extra_keys=normalized_extra_keys,
                replacement=replacement,
                active_ids=active_ids,
            )
            for item in value
        }

    if isinstance(value, frozenset):
        return frozenset(
            _redact_value(
                item,
                normalized_extra_keys=normalized_extra_keys,
                replacement=replacement,
                active_ids=active_ids,
            )
            for item in value
        )

    return value


def redact_secrets(
    value: Any,
    *,
    extra_keys: Iterable[str] = (),
    replacement: str = DEFAULT_REDACTION_REPLACEMENT,
) -> Any:
    """Return a redacted copy of ``value`` without mutating caller inputs.

    Recursively traverses mappings (returned as new ``dict`` objects), lists,
    tuples, sets, frozensets, and strings:

    - Values whose mapping key satisfies :func:`is_sensitive_key` are replaced
      with ``replacement``.
    - Strings are scanned for inline credentials including PEM private key
      blocks, common key prefixes, ``Bearer``/``Basic`` authorization headers,
      and sensitive ``key=value`` or ``key: value`` pairs.
    - Cyclic container references are broken gracefully by returning
      ``"[CIRCULAR]"`` instead of raising :class:`RecursionError`. Shared
      non-cyclic references (DAGs) are traversed normally.
    """
    normalized_extra_keys = _normalize_extra_keys(extra_keys)
    return _redact_value(
        value,
        normalized_extra_keys=normalized_extra_keys,
        replacement=replacement,
        active_ids=set(),
    )
