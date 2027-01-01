"""Configurable retry and exponential backoff policies for EvalRunner."""

from __future__ import annotations

import math
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, cast, get_args

from agentbenchkit.contracts import RunStatus

__all__ = [
    "RETRYABLE_DEFAULT_STATUSES",
    "RetryPolicy",
    "compute_backoff_delay",
    "should_retry_status",
]

RETRYABLE_DEFAULT_STATUSES: Final[frozenset[RunStatus]] = frozenset({"error", "timeout"})
_VALID_RUN_STATUSES: Final[frozenset[str]] = frozenset(get_args(RunStatus))


def _validate_positive_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 1:
        raise ValueError(f"{field_name} must be >= 1, got {value}")
    return value


def _validate_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an int, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return value


def _validate_finite_float(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"{field_name} must be a number, got {type(value).__name__}")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite, got {value!r}")
    return result + 0.0


def _validate_non_negative_float(value: object, field_name: str) -> float:
    result = _validate_finite_float(value, field_name)
    if result < 0.0:
        raise ValueError(f"{field_name} must be non-negative, got {value}")
    return result


def _validate_optional_non_negative_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    return _validate_non_negative_float(value, field_name)


def _validate_min_one_float(value: object, field_name: str) -> float:
    result = _validate_finite_float(value, field_name)
    if result < 1.0:
        raise ValueError(f"{field_name} must be >= 1.0, got {value}")
    return result


def _validate_run_status(value: object) -> RunStatus:
    if not isinstance(value, str) or value not in _VALID_RUN_STATUSES:
        allowed = ", ".join(sorted(_VALID_RUN_STATUSES))
        raise ValueError(f"status must be one of {{{allowed}}}, got {value!r}")
    return cast(RunStatus, value)


def _validate_retry_statuses(value: object) -> frozenset[RunStatus]:
    if isinstance(value, str | bytes | bytearray) or not isinstance(value, Iterable):
        raise TypeError(
            f"retry_on_statuses must be an iterable of RunStatus values, got {type(value).__name__}"
        )
    return frozenset(_validate_run_status(item) for item in value)


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Immutable configuration controlling task retries and exponential backoff."""

    max_attempts: int = 1
    retry_on_statuses: frozenset[RunStatus] = RETRYABLE_DEFAULT_STATUSES
    base_delay_seconds: float = 0.0
    backoff_multiplier: float = 2.0
    max_delay_seconds: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "max_attempts",
            _validate_positive_int(self.max_attempts, "max_attempts"),
        )
        object.__setattr__(
            self,
            "retry_on_statuses",
            _validate_retry_statuses(self.retry_on_statuses),
        )
        object.__setattr__(
            self,
            "base_delay_seconds",
            _validate_non_negative_float(self.base_delay_seconds, "base_delay_seconds"),
        )
        object.__setattr__(
            self,
            "backoff_multiplier",
            _validate_min_one_float(self.backoff_multiplier, "backoff_multiplier"),
        )
        object.__setattr__(
            self,
            "max_delay_seconds",
            _validate_optional_non_negative_float(self.max_delay_seconds, "max_delay_seconds"),
        )


def compute_backoff_delay(policy: RetryPolicy, attempt_index: int) -> float:
    """Return the backoff delay in seconds before retrying after failure ``attempt_index``.

    ``attempt_index`` is 0-based (``0`` after attempt 1 fails, ``1`` after
    attempt 2 fails, and so on). Overflow on large exponents is clamped to
    ``policy.max_delay_seconds`` when configured, or ``sys.float_info.max``.
    """
    if not isinstance(policy, RetryPolicy):
        raise TypeError(f"policy must be a RetryPolicy, got {type(policy).__name__}")
    index = _validate_non_negative_int(attempt_index, "attempt_index")

    if policy.base_delay_seconds == 0.0:
        return 0.0

    cap = sys.float_info.max if policy.max_delay_seconds is None else policy.max_delay_seconds
    try:
        delay = policy.base_delay_seconds * (policy.backoff_multiplier**index)
    except OverflowError:
        return cap
    if not math.isfinite(delay):
        return cap
    return min(delay, cap)


def should_retry_status(policy: RetryPolicy, status: RunStatus, attempt_number: int) -> bool:
    """Return ``True`` when ``status`` should be retried after 1-based ``attempt_number``."""
    if not isinstance(policy, RetryPolicy):
        raise TypeError(f"policy must be a RetryPolicy, got {type(policy).__name__}")
    validated_status = _validate_run_status(status)
    attempt = _validate_positive_int(attempt_number, "attempt_number")
    return attempt < policy.max_attempts and validated_status in policy.retry_on_statuses
