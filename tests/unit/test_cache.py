"""Unit tests for the content-addressed offline evaluation cache."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentbenchkit.cache import CACHE_SCHEMA_VERSION, JsonEvalCache, build_cache_key
from agentbenchkit.cache.store import (
    CACHE_SCHEMA_VERSION as STORE_CACHE_SCHEMA_VERSION,
)
from agentbenchkit.cache.store import (
    JsonEvalCache as StoreJsonEvalCache,
)
from agentbenchkit.cache.store import (
    build_cache_key as store_build_cache_key,
)
from agentbenchkit.contracts import AssertionResult, EvalResult, Task


def _sample_task(
    *,
    task_id: str = "task-001",
    prompt: str = "Summarize the log output.",
    metadata: dict[str, Any] | None = None,
) -> Task:
    return Task(
        task_id=task_id,
        prompt=prompt,
        metadata={"b": 2, "a": 1} if metadata is None else metadata,
        tags=("smoke", "offline"),
        timeout_seconds=10.0,
    )


def _sample_result(
    *,
    task_id: str = "task-001",
    output: str = "ok",
    error: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> EvalResult:
    return EvalResult(
        task_id=task_id,
        status="completed",
        assertions=(
            AssertionResult(
                name="non_empty",
                passed=True,
                message="output present",
                score=1.0,
                evidence={"length": len(output)} if evidence is None else evidence,
            ),
        ),
        duration_ms=42.5,
        error=error,
        output=output,
        prompt_tokens=120,
        completion_tokens=30,
    )


def _synthetic_secret() -> str:
    return "-".join(["syn", "tok", "9f4c", "2a8b", "7e1d"])


def test_public_exports_match_store_module() -> None:
    assert CACHE_SCHEMA_VERSION == STORE_CACHE_SCHEMA_VERSION == "1.0"
    assert JsonEvalCache is StoreJsonEvalCache
    assert build_cache_key is store_build_cache_key


def test_build_cache_key_deterministic_and_invalidates_on_inputs() -> None:
    task_a = _sample_task(metadata={"z": 1, "a": {"second": 2, "first": 1}})
    task_b = _sample_task(metadata={"a": {"first": 1, "second": 2}, "z": 1})

    key_a = build_cache_key(
        task_a,
        adapter_version="v1.0.0",
        evaluator_config={"threshold": 0.9, "mode": "strict"},
    )
    key_b = build_cache_key(
        task_b,
        adapter_version="v1.0.0",
        evaluator_config={"mode": "strict", "threshold": 0.9},
    )
    assert key_a == key_b
    assert len(key_a) == 64

    key_task_changed = build_cache_key(
        _sample_task(prompt="Different prompt."),
        adapter_version="v1.0.0",
        evaluator_config={"mode": "strict", "threshold": 0.9},
    )
    key_adapter_changed = build_cache_key(
        task_a,
        adapter_version="v2.0.0",
        evaluator_config={"mode": "strict", "threshold": 0.9},
    )
    key_config_dict_changed = build_cache_key(
        task_a,
        adapter_version="v1.0.0",
        evaluator_config={"mode": "lenient", "threshold": 0.9},
    )
    key_config_str = build_cache_key(
        task_a,
        adapter_version="v1.0.0",
        evaluator_config="strict-v1",
    )
    key_config_default = build_cache_key(task_a, adapter_version="v1.0.0")

    assert (
        len(
            {
                key_a,
                key_task_changed,
                key_adapter_changed,
                key_config_dict_changed,
                key_config_str,
                key_config_default,
            }
        )
        == 6
    )


def test_build_cache_key_validation_and_non_serializable_rejection() -> None:
    task = _sample_task()

    with pytest.raises(ValueError, match="adapter_version"):
        build_cache_key(task, adapter_version="   ")

    with pytest.raises(TypeError, match="adapter_version"):
        build_cache_key(task, adapter_version=123)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="Task"):
        build_cache_key("not-a-task", adapter_version="v1")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="JSON serializable"):
        build_cache_key(task, adapter_version="v1", evaluator_config={"bad": object()})

    with pytest.raises(TypeError, match="mapping keys"):
        build_cache_key(task, adapter_version="v1", evaluator_config={1: "a"})  # type: ignore[dict-item]

    with pytest.raises(ValueError, match="Out of range float values"):
        build_cache_key(task, adapter_version="v1", evaluator_config={"x": float("nan")})

    cyclic: dict[str, Any] = {}
    cyclic["self"] = cyclic
    with pytest.raises(ValueError, match="cyclic"):
        build_cache_key(task, adapter_version="v1", evaluator_config=cyclic)

    with pytest.raises(TypeError, match="evaluator_config"):
        build_cache_key(task, adapter_version="v1", evaluator_config=b"bytes")


def test_cache_hit_miss_delete_clear_and_unrelated_files(tmp_path: Path) -> None:
    cache = JsonEvalCache(tmp_path / "cache")
    key_1 = build_cache_key(_sample_task(task_id="t1"), adapter_version="v1")
    key_2 = build_cache_key(_sample_task(task_id="t2"), adapter_version="v1")

    assert cache.get(key_1) is None
    assert cache.delete(key_1) is False
    assert cache.clear() == 0

    result_1 = _sample_result(task_id="t1", output="first")
    result_2 = _sample_result(task_id="t2", output="second")
    path_1 = cache.set(key_1, result_1)
    cache.set(key_2, result_2)

    assert path_1.parent == cache.cache_dir
    assert path_1.name == f"{key_1}.json"
    assert cache.get(key_1) == result_1
    assert cache.get(key_2) == result_2

    unrelated_txt = cache.cache_dir / "notes.txt"
    unrelated_json = cache.cache_dir / "not-a-digest.json"
    nested_dir = cache.cache_dir / "keep-dir"
    unrelated_txt.write_text("keep", encoding="utf-8")
    unrelated_json.write_text("{}", encoding="utf-8")
    nested_dir.mkdir()

    assert cache.delete(key_1) is True
    assert cache.delete(key_1) is False
    assert cache.get(key_1) is None
    assert cache.get(key_2) == result_2

    assert cache.clear() == 1
    assert cache.get(key_2) is None
    assert unrelated_txt.exists()
    assert unrelated_json.exists()
    assert nested_dir.is_dir()


def test_cache_ttl_expiration_with_fake_clock(tmp_path: Path) -> None:
    now = [1000.0]
    cache = JsonEvalCache(tmp_path, ttl_seconds=30.0, clock=lambda: now[0])
    key = build_cache_key(_sample_task(), adapter_version="v1")
    result = _sample_result()

    cache.set(key, result)
    assert cache.get(key) == result

    now[0] = 1030.0
    assert cache.get(key) == result

    now[0] = 1030.001
    assert cache.get(key) is None


def test_cache_constructor_validation(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cache_dir"):
        JsonEvalCache("   ")

    with pytest.raises(ValueError, match="ttl_seconds"):
        JsonEvalCache(tmp_path, ttl_seconds=0.0)

    with pytest.raises(ValueError, match="ttl_seconds"):
        JsonEvalCache(tmp_path, ttl_seconds=-5.0)

    with pytest.raises(ValueError, match="ttl_seconds"):
        JsonEvalCache(tmp_path, ttl_seconds=float("inf"))

    with pytest.raises(TypeError, match="ttl_seconds"):
        JsonEvalCache(tmp_path, ttl_seconds=True)

    with pytest.raises(TypeError, match="clock"):
        JsonEvalCache(tmp_path, clock="nope")  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="extra_redact_keys"):
        JsonEvalCache(tmp_path, extra_redact_keys="custom_key")


def test_cache_redacts_secrets_by_default_and_allows_opt_out(tmp_path: Path) -> None:
    secret_value = _synthetic_secret()
    custom_value = "-".join(["cust", "val", "11aa", "22bb"])
    result = _sample_result(
        output=f"Authorization: Bearer {secret_value}",
        error=f"header failed with my_custom_field={custom_value}",
        evidence={"api_key": secret_value, "my_custom_field": custom_value},
    )
    key = build_cache_key(_sample_task(), adapter_version="v1")

    redacted_cache = JsonEvalCache(
        tmp_path / "redacted",
        extra_redact_keys=("my_custom_field",),
    )
    redacted_path = redacted_cache.set(key, result)
    raw_redacted = redacted_path.read_text(encoding="utf-8")

    assert secret_value not in raw_redacted
    assert custom_value not in raw_redacted
    assert "[REDACTED]" in raw_redacted

    loaded = redacted_cache.get(key)
    assert loaded is not None
    assert loaded.prompt_tokens == 120
    assert loaded.completion_tokens == 30
    assert loaded.assertions[0].evidence["api_key"] == "[REDACTED]"
    assert loaded.assertions[0].evidence["my_custom_field"] == "[REDACTED]"

    raw_cache = JsonEvalCache(tmp_path / "raw", redact=False)
    raw_path = raw_cache.set(key, result)
    raw_text = raw_path.read_text(encoding="utf-8")
    assert secret_value in raw_text
    assert custom_value in raw_text
    assert raw_cache.get(key) == result


@pytest.mark.parametrize(
    "payload",
    [
        "{not valid json",
        json.dumps(["a", "list", "not", "dict"]),
        json.dumps({"schema_version": "0.9", "stored_at": 1.0, "result": {}}),
        json.dumps(
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "stored_at": "not-a-number",
                "result": {"task_id": "t1", "status": "completed"},
            }
        ),
        json.dumps(
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "stored_at": 1.0,
                "result": {"task_id": "t1", "status": "bogus"},
            }
        ),
        json.dumps(
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "stored_at": 1.0,
                "result": {
                    "task_id": "t1",
                    "status": "completed",
                    "assertions": [{"name": "a", "passed": "yes"}],
                },
            }
        ),
        json.dumps(
            {
                "schema_version": CACHE_SCHEMA_VERSION,
                "stored_at": 1.0,
                "result": "not-a-dict",
            }
        ),
    ],
)
def test_corrupt_or_incompatible_entries_return_none(tmp_path: Path, payload: str) -> None:
    cache = JsonEvalCache(tmp_path)
    key = build_cache_key(_sample_task(), adapter_version="v1")
    entry = tmp_path / f"{key}.json"
    entry.write_text(payload, encoding="utf-8")

    assert cache.get(key) is None


@pytest.mark.parametrize(
    "bad_key",
    [
        "../evil",
        "abc",
        "A" * 64,
        "a" * 63,
        "a" * 65,
        f"{'a' * 64}\n",
        f"{'a' * 63}\x00",
        "a/b" + "c" * 61,
        "a\\b" + "c" * 61,
    ],
)
def test_path_traversal_and_invalid_keys_rejected(tmp_path: Path, bad_key: str) -> None:
    cache = JsonEvalCache(tmp_path)
    result = _sample_result()

    with pytest.raises(ValueError, match="SHA-256"):
        cache.get(bad_key)
    with pytest.raises(ValueError, match="SHA-256"):
        cache.set(bad_key, result)
    with pytest.raises(ValueError, match="SHA-256"):
        cache.delete(bad_key)


def test_entry_stored_as_valid_utf8_json_not_pickle(tmp_path: Path) -> None:
    cache = JsonEvalCache(tmp_path)
    key = build_cache_key(_sample_task(), adapter_version="v1")
    path = cache.set(key, _sample_result(output="café ✓"))

    raw_bytes = path.read_bytes()
    assert not raw_bytes.startswith(b"\x80")
    parsed = json.loads(raw_bytes.decode("utf-8"))
    assert parsed["schema_version"] == CACHE_SCHEMA_VERSION
    assert parsed["result"]["output"] == "café ✓"
    assert isinstance(parsed["stored_at"], float)
    assert not list(tmp_path.glob("*.tmp"))


def test_build_cache_key_normalizes_negative_zero_and_preserves_scalar_types() -> None:
    task = _sample_task()

    key_pos_zero = build_cache_key(
        task,
        adapter_version="v1",
        evaluator_config={"threshold": 0.0, "nested": [0.0]},
    )
    key_neg_zero = build_cache_key(
        task,
        adapter_version="v1",
        evaluator_config={"threshold": -0.0, "nested": [-0.0]},
    )
    assert key_pos_zero == key_neg_zero

    key_int_zero = build_cache_key(
        task,
        adapter_version="v1",
        evaluator_config={"threshold": 0, "nested": [0]},
    )
    key_bool_false = build_cache_key(
        task,
        adapter_version="v1",
        evaluator_config={"threshold": False, "nested": [False]},
    )
    assert len({key_pos_zero, key_int_zero, key_bool_false}) == 3

    key_int_one = build_cache_key(task, adapter_version="v1", evaluator_config={"v": 1})
    key_float_one = build_cache_key(task, adapter_version="v1", evaluator_config={"v": 1.0})
    key_bool_true = build_cache_key(task, adapter_version="v1", evaluator_config={"v": True})
    assert len({key_int_one, key_float_one, key_bool_true}) == 3


def test_cache_ttl_fails_closed_for_future_stored_at(tmp_path: Path) -> None:
    now = [1000.0]
    cache = JsonEvalCache(tmp_path, ttl_seconds=30.0, clock=lambda: now[0])
    key = build_cache_key(_sample_task(), adapter_version="v1")
    result = _sample_result()

    cache.set(key, result)
    assert cache.get(key) == result

    now[0] = 999.999
    assert cache.get(key) is None

    now[0] = 1000.0
    assert cache.get(key) == result

    entry = tmp_path / f"{key}.json"
    payload = json.loads(entry.read_text(encoding="utf-8"))
    payload["stored_at"] = 1005.0
    entry.write_text(json.dumps(payload), encoding="utf-8")
    assert cache.get(key) is None

    no_ttl_cache = JsonEvalCache(tmp_path, ttl_seconds=None, clock=lambda: 1000.0)
    assert no_ttl_cache.get(key) == result


def test_deeply_nested_corrupt_json_returns_none(tmp_path: Path) -> None:
    cache = JsonEvalCache(tmp_path)
    key = build_cache_key(_sample_task(), adapter_version="v1")
    entry = tmp_path / f"{key}.json"
    entry.write_text("[" * 5000 + "]" * 5000, encoding="utf-8")

    assert cache.get(key) is None


def test_cache_get_rejects_non_regular_directory_entry(tmp_path: Path) -> None:
    cache = JsonEvalCache(tmp_path)
    key = build_cache_key(_sample_task(), adapter_version="v1")
    (tmp_path / f"{key}.json").mkdir()

    assert cache.get(key) is None


def test_cache_get_rejects_symlink_entry(tmp_path: Path) -> None:
    cache = JsonEvalCache(tmp_path / "cache")
    key = build_cache_key(_sample_task(), adapter_version="v1")
    result = _sample_result()

    real_cache = JsonEvalCache(tmp_path / "other")
    target = real_cache.set(key, result)

    cache.cache_dir.mkdir(parents=True, exist_ok=True)
    link_path = cache.cache_dir / f"{key}.json"
    try:
        link_path.symlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlink creation unavailable: {exc}")

    assert cache.get(key) is None


def test_build_cache_key_normalizes_negative_zero_in_task_metadata() -> None:
    task_pos = _sample_task(metadata={"x": 0.0, "nested": [0.0]})
    task_neg = _sample_task(metadata={"x": -0.0, "nested": [-0.0]})
    assert build_cache_key(task_pos, adapter_version="v1") == build_cache_key(
        task_neg, adapter_version="v1"
    )


@pytest.mark.parametrize("raw_stored_at", ["1" + "0" * 400, "-1" + "0" * 400])
def test_overflow_stored_at_integer_returns_none(tmp_path: Path, raw_stored_at: str) -> None:
    cache = JsonEvalCache(tmp_path)
    key = build_cache_key(_sample_task(), adapter_version="v1")
    entry = tmp_path / f"{key}.json"
    entry.write_text(
        f'{{"schema_version":"{CACHE_SCHEMA_VERSION}","stored_at":{raw_stored_at},'
        f'"result":{{"task_id":"t1","status":"completed"}}}}',
        encoding="utf-8",
    )

    assert cache.get(key) is None
