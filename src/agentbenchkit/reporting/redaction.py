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
        "github_token",
        "id_token",
        "jwt_token",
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
        "session_cookie",
        "session_id",
        "session_token",
        "set_cookie",
        "slack_token",
        "token",
        "x_api_key",
        "xsrf_token",
    }
)

_SEPARATOR_RE = re.compile(r"[\s_-]+")
_CAMEL_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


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
    "githubtoken",
    "idtoken",
    "jwttoken",
    "oauthtoken",
    "passphrase",
    "passwd",
    "password",
    "privatekey",
    "refreshtoken",
    "secretaccesskey",
    "secretkey",
    "sessioncookie",
    "sessionid",
    "sessiontoken",
    "setcookie",
    "slacktoken",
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

_PEM_BEGIN_PREFIX = "-----BEGIN "
_PEM_END_PREFIX = "-----END "
_PEM_KEY_TYPE = "PRIVATE KEY"
_PEM_KEY_SUFFIX = f"{_PEM_KEY_TYPE}-----"
_PEM_LABEL_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ")

_URL_USERINFO_RE = re.compile(r"(?P<scheme>://)(?P<user>[^\s/:@?#\"']*):(?P<pass>[^\s@/?#\"']+)@")

_INLINE_JSON_KV_RE = re.compile(
    r"(?P<key_quote>[\"'])"
    r"(?P<key>[A-Za-z][A-Za-z0-9_ -]{0,63})"
    r"(?P=key_quote)"
    r"(?P<sep>[ \t]*:[ \t]*)"
    r"(?:"
    r'"(?P<dval>(?:\\.|[^"\\])*)"'
    r"|'(?P<sval>(?:\\.|[^'\\])*)'"
    r")"
)

_SECRET_PREFIX_NEEDLES: tuple[str, ...] = (
    "sk-",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "github_pat_",
    "AKIA",
    "ASIA",
    "AIza",
    "xox",
    "hf_",
    "eyJ",
)

_SECRET_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"sk-[A-Za-z0-9_-]{12,}"
    r"|gh[opusr]_[A-Za-z0-9]{16,}"
    r"|github_pat_[A-Za-z0-9_]{16,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|ASIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{20,}"
    r"|xox[baprs]-[0-9A-Za-z-]{10,}"
    r"|hf_[A-Za-z0-9]{16,}"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r")(?![A-Za-z0-9_-])"
)

_BEARER_AUTH_RE = re.compile(
    r"\b(Bearer)([ \t]+)([A-Za-z0-9._~+/=-]{6,})",
    re.IGNORECASE,
)

_BASIC_AUTH_RE = re.compile(
    r"\b(Basic)([ \t]+)([A-Za-z0-9+/=_-]{8,})",
    re.IGNORECASE,
)

_BASIC_STRONG_INDICATOR_RE = re.compile(r"[0-9+/=]")
_LOWER_CHAR_RE = re.compile(r"[a-z]")
_UPPER_CHAR_RE = re.compile(r"[A-Z]")

_INLINE_KV_RE = re.compile(
    r"(?P<prefix>(?:^|[?&;\s,\"'(\[{]))"
    r"(?P<key>[A-Za-z][A-Za-z0-9_-]{1,63})"
    r"(?P<sep>[ \t]*=[ \t]*)"
    r"(?:"
    r'"(?P<dval>(?:\\.|[^"\\])*)"'
    r"|'(?P<sval>(?:\\.|[^'\\])*)'"
    r"|(?P<uval>[^\s&;#,\"')\]}]+)"
    r")"
)

_HEADER_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])"
    r"(?P<key>[A-Za-z][A-Za-z0-9_-]{1,63})"
    r"(?P<sep>:[ \t]*)"
)

_HEADER_SEGMENT_END_RE = re.compile(r"[^,;\r\n]+")

_TOKEN_DELIMITERS = frozenset(" \t\r\n&;#,\"')}]")


def _normalize_extra_keys(extra_keys: Iterable[str]) -> frozenset[str]:
    """Normalize caller-provided extra sensitive key names, ignoring blanks."""
    if isinstance(extra_keys, (str, bytes)):
        msg = "extra_keys must be an iterable of key names, not a str or bytes"
        raise TypeError(msg)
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
    # Match separator- or camelCase-delimited trailing "secret" (e.g.
    # webhook_secret, webhookSecret, signingSecret) without matching unrelated
    # substrings such as "notasecret".
    spaced = _CAMEL_BOUNDARY_RE.sub(" ", key.strip())
    segments = [segment.lower() for segment in _SEPARATOR_RE.split(spaced) if segment]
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


def _is_already_redacted_at(text: str, start: int, replacement: str) -> bool:
    """Return True if ``replacement`` appears cleanly at ``text[start:]``."""
    if not replacement or not text.startswith(replacement, start):
        return False
    end = start + len(replacement)
    return end == len(text) or text[end] in _TOKEN_DELIMITERS


def _is_scheme_followed_by_redaction(
    text: str,
    value: str,
    value_end: int,
    replacement: str,
) -> bool:
    """Return True when ``value`` is Bearer/Basic followed by ``replacement``."""
    if not replacement or value.lower() not in {"bearer", "basic"}:
        return False
    pos = value_end
    length = len(text)
    while pos < length and text[pos] in " \t":
        pos += 1
    if pos == value_end:
        return False
    return _is_already_redacted_at(text, pos, replacement)


def _is_already_redacted_header_value(value: str, replacement: str) -> bool:
    """Return True when a header value is already fully redacted."""
    if not replacement:
        return False
    stripped = value.rstrip(" \t")
    if stripped == replacement:
        return True
    lowered = stripped.lower()
    if lowered.startswith(("bearer ", "bearer\t", "basic ", "basic\t")):
        parts = stripped.split(None, 1)
        return len(parts) == 2 and parts[1] == replacement
    return False


def _looks_like_basic_credential(credential: str) -> bool:
    """Return True if ``credential`` resembles a base64-encoded Basic auth token."""
    if _BASIC_STRONG_INDICATOR_RE.search(credential):
        return True
    # Avoid redacting plain lowercase, UPPERCASE, or Capitalized English words
    # such as "Settings" or "configuration" while catching mixed-case base64
    # tokens such as "dXNlcjpwYXNz".
    return bool(_LOWER_CHAR_RE.search(credential) and _UPPER_CHAR_RE.search(credential[1:]))


def _match_pem_marker_end(text: str, start: int, prefix: str) -> int:
    """Return index immediately after a valid PEM private-key marker, or -1.

    Returns ``-2`` when no ``-`` appears after the prefix, signaling callers
    that no further PEM markers can exist in ``text``.
    """
    label_start = start + len(prefix)
    dash_pos = text.find("-", label_start)
    if dash_pos == -1:
        return -2
    suffix_start = dash_pos - len(_PEM_KEY_TYPE)
    if suffix_start < label_start:
        return -1
    if text[suffix_start : dash_pos + 5] != _PEM_KEY_SUFFIX:
        return -1
    label = text[label_start:suffix_start]
    if not all(ch in _PEM_LABEL_CHARS for ch in label):
        return -1
    return dash_pos + 5


def _find_next_pem_end_marker(text: str, search_from: int) -> int:
    """Return end index of the next valid PEM END private-key marker, or -1."""
    pos = search_from
    while True:
        end_start = text.find(_PEM_END_PREFIX, pos)
        if end_start == -1:
            return -1
        marker_end = _match_pem_marker_end(text, end_start, _PEM_END_PREFIX)
        if marker_end == -2:
            return -1
        if marker_end != -1:
            return marker_end
        pos = end_start + len(_PEM_END_PREFIX)


def _redact_pem_blocks(text: str, replacement: str) -> str:
    """Redact PEM private-key blocks in strictly linear O(N) time."""
    if _PEM_BEGIN_PREFIX not in text or _PEM_END_PREFIX not in text:
        return text

    parts: list[str] = []
    emit_pos = 0
    search_pos = 0

    while True:
        begin_start = text.find(_PEM_BEGIN_PREFIX, search_pos)
        if begin_start == -1:
            break
        begin_end = _match_pem_marker_end(text, begin_start, _PEM_BEGIN_PREFIX)
        if begin_end == -2:
            break
        if begin_end == -1:
            search_pos = begin_start + len(_PEM_BEGIN_PREFIX)
            continue

        end_marker_end = _find_next_pem_end_marker(text, begin_end)
        if end_marker_end == -1:
            # No valid closing marker exists anywhere later in the string.
            break

        parts.append(text[emit_pos:begin_start])
        parts.append(replacement)
        emit_pos = end_marker_end
        search_pos = end_marker_end

    if not parts:
        return text
    parts.append(text[emit_pos:])
    return "".join(parts)


def _find_quoted_end(text: str, start: int, quote: str) -> int:
    """Return index of the matching closing quote starting at ``start + 1``, or -1."""
    pos = start + 1
    length = len(text)
    while pos < length:
        ch = text[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == quote:
            return pos
        pos += 1
    return -1


def _redact_inline_headers(
    text: str,
    *,
    normalized_extra_keys: frozenset[str],
    replacement: str,
) -> str:
    """Redact inline ``key: value`` headers without hiding later keys on the line."""
    parts: list[str] = []
    emit_pos = 0
    search_pos = 0
    length = len(text)

    while search_pos < length:
        match = _HEADER_KEY_RE.search(text, search_pos)
        if match is None:
            break

        key = match.group("key")
        sep = match.group("sep")
        value_start = match.end()

        if not _is_sensitive_key_normalized(key, normalized_extra_keys):
            search_pos = value_start
            continue

        # Skip URL userinfo like ``https://api_key:[REDACTED]@host`` and
        # schemes like ``token://...``.
        if match.start() >= 3 and text[match.start() - 3 : match.start()] == "://":
            search_pos = value_start
            continue
        if sep == ":" and text.startswith("//", value_start):
            search_pos = value_start
            continue

        normalized_key = _normalize_key(key)
        if normalized_key in _WHOLE_LINE_HEADER_KEYS:
            cr_pos = text.find("\r", value_start)
            lf_pos = text.find("\n", value_start)
            if cr_pos == -1 and lf_pos == -1:
                line_end = length
            elif cr_pos == -1:
                line_end = lf_pos
            elif lf_pos == -1:
                line_end = cr_pos
            else:
                line_end = min(cr_pos, lf_pos)

            value = text[value_start:line_end]
            if not value.strip() or _is_already_redacted_header_value(value, replacement):
                search_pos = line_end
                continue

            parts.append(text[emit_pos:value_start])
            parts.append(replacement)
            emit_pos = line_end
            search_pos = line_end
            continue

        # Preserve surrounding quotes when the header value is quoted.
        if value_start < length and text[value_start] in {'"', "'"}:
            quote = text[value_start]
            quote_end = _find_quoted_end(text, value_start, quote)
            if quote_end != -1:
                inner = text[value_start + 1 : quote_end]
                if inner and inner != replacement:
                    parts.append(text[emit_pos : value_start + 1])
                    parts.append(replacement)
                    parts.append(quote)
                    emit_pos = quote_end + 1
                search_pos = quote_end + 1
                continue

        segment_match = _HEADER_SEGMENT_END_RE.match(text, value_start)
        if segment_match is None:
            search_pos = value_start
            continue

        segment = segment_match.group(0).rstrip(" \t")
        segment_end = value_start + len(segment)
        if (
            not segment
            or _is_already_redacted_header_value(segment, replacement)
            or _is_already_redacted_at(text, value_start, replacement)
        ):
            search_pos = segment_match.end()
            continue

        parts.append(text[emit_pos:value_start])
        parts.append(replacement)
        emit_pos = segment_end
        search_pos = segment_match.end()

    if not parts:
        return text
    parts.append(text[emit_pos:])
    return "".join(parts)


def _redact_string(
    text: str,
    *,
    normalized_extra_keys: frozenset[str],
    replacement: str,
) -> str:
    """Redact known inline credential patterns inside a string value."""
    if not text:
        return text

    redacted = _redact_pem_blocks(text, replacement)

    def _replace_userinfo(match: re.Match[str]) -> str:
        password = match.group("pass")
        if password == replacement:
            return match.group(0)
        return f"{match.group('scheme')}{match.group('user')}:{replacement}@"

    if "://" in redacted:
        redacted = _URL_USERINFO_RE.sub(_replace_userinfo, redacted)

    def _replace_json_kv(match: re.Match[str]) -> str:
        key = match.group("key")
        if not _is_sensitive_key_normalized(key, normalized_extra_keys):
            return match.group(0)
        dval = match.group("dval")
        if dval is not None:
            value = dval
            quote = '"'
        else:
            value = match.group("sval")
            quote = "'"
        if not value or value == replacement:
            return match.group(0)
        key_quote = match.group("key_quote")
        return f"{key_quote}{key}{key_quote}{match.group('sep')}{quote}{replacement}{quote}"

    if ":" in redacted and ('"' in redacted or "'" in redacted):
        redacted = _INLINE_JSON_KV_RE.sub(_replace_json_kv, redacted)
    if any(needle in redacted for needle in _SECRET_PREFIX_NEEDLES):
        redacted = _SECRET_PREFIX_RE.sub(lambda _match: replacement, redacted)

    def _replace_bearer(match: re.Match[str]) -> str:
        if _is_already_redacted_at(match.string, match.start(3), replacement):
            return match.group(0)
        return f"{match.group(1)}{match.group(2)}{replacement}"

    def _replace_basic(match: re.Match[str]) -> str:
        if _is_already_redacted_at(match.string, match.start(3), replacement):
            return match.group(0)
        credential = match.group(3)
        if _looks_like_basic_credential(credential):
            return f"{match.group(1)}{match.group(2)}{replacement}"
        return match.group(0)

    lowered = redacted.lower()
    if "bearer" in lowered:
        redacted = _BEARER_AUTH_RE.sub(_replace_bearer, redacted)
    if "basic" in lowered:
        redacted = _BASIC_AUTH_RE.sub(_replace_basic, redacted)

    def _replace_kv(match: re.Match[str]) -> str:
        key = match.group("key")
        if not _is_sensitive_key_normalized(key, normalized_extra_keys):
            return match.group(0)
        prefix = match.group("prefix")
        sep = match.group("sep")
        dval = match.group("dval")
        if dval is not None:
            if not dval or dval == replacement:
                return match.group(0)
            return f'{prefix}{key}{sep}"{replacement}"'
        sval = match.group("sval")
        if sval is not None:
            if not sval or sval == replacement:
                return match.group(0)
            return f"{prefix}{key}{sep}'{replacement}'"
        uval = match.group("uval")
        if _is_already_redacted_at(match.string, match.start("uval"), replacement):
            return match.group(0)
        if _is_scheme_followed_by_redaction(match.string, uval, match.end("uval"), replacement):
            return match.group(0)
        return f"{prefix}{key}{sep}{replacement}"

    if "=" in redacted:
        redacted = _INLINE_KV_RE.sub(_replace_kv, redacted)

    if ":" in redacted:
        return _redact_inline_headers(
            redacted,
            normalized_extra_keys=normalized_extra_keys,
            replacement=replacement,
        )
    return redacted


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
