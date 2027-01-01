"""Content-addressed offline evaluation cache for AgentBenchKit."""

from __future__ import annotations

from agentbenchkit.cache.store import (
    CACHE_SCHEMA_VERSION,
    JsonEvalCache,
    build_cache_key,
)

__all__ = [
    "CACHE_SCHEMA_VERSION",
    "JsonEvalCache",
    "build_cache_key",
]
