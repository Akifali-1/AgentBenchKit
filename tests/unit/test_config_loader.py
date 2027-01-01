"""Unit tests for the evaluation suite JSON config loader and validator."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentbenchkit.config import (
    SUPPORTED_ASSERTION_TYPES,
    AssertionSpec,
    SuiteConfig,
    SuiteConfigError,
    load_suite_json,
    parse_suite_mapping,
)
from agentbenchkit.config import loader as loader_module
from agentbenchkit.contracts.models import SCHEMA_VERSION, Task


def _valid_suite_dict(**overrides: Any) -> dict[str, Any]:
    suite: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "suite_name": "travel-booking-smoke",
        "tasks": [
            {
                "task_id": "t-1",
                "prompt": "Book a flight from NYC to LAX.",
                "tags": ["travel", "smoke"],
                "timeout_seconds": 30.0,
                "metadata": {"priority": "high"},
            },
            {
                "task_id": "t-2",
                "prompt": "Cancel reservation R123.",
            },
        ],
        "assertions": [
            {
                "type": "tool_called",
                "name": "must_search_flights",
                "params": {"tool_name": "search_flights"},
            },
            {
                "type": "max_tool_calls",
                "params": {"limit": 5},
            },
        ],
        "metadata": {"owner": "eval-team", "nested": {"tier": 1}},
    }
    suite.update(overrides)
    return suite


def test_public_exports_match_loader_module() -> None:
    expected = {
        "SUPPORTED_ASSERTION_TYPES",
        "AssertionSpec",
        "SuiteConfig",
        "SuiteConfigError",
        "load_suite_json",
        "parse_suite_mapping",
    }
    assert set(loader_module.__all__) == expected
    assert "exact_match" in SUPPORTED_ASSERTION_TYPES
    assert "max_total_tokens" in SUPPORTED_ASSERTION_TYPES


def test_parse_valid_suite_mapping_is_immutable() -> None:
    raw = _valid_suite_dict()
    config = parse_suite_mapping(raw)

    assert isinstance(config, SuiteConfig)
    assert config.schema_version == SCHEMA_VERSION
    assert config.suite_name == "travel-booking-smoke"
    assert len(config.tasks) == 2
    assert isinstance(config.tasks[0], Task)
    assert config.tasks[0].task_id == "t-1"
    assert config.tasks[0].tags == ("travel", "smoke")
    assert config.tasks[0].timeout_seconds == 30.0
    assert config.tasks[1].timeout_seconds is None

    assert len(config.assertions) == 2
    assert isinstance(config.assertions[0], AssertionSpec)
    assert config.assertions[0].type == "tool_called"
    assert config.assertions[0].name == "must_search_flights"
    assert config.assertions[1].name is None

    # Mutating caller input does not affect the parsed config.
    raw["metadata"]["owner"] = "mutated"
    raw["metadata"]["nested"]["tier"] = 99
    raw["assertions"][0]["params"]["tool_name"] = "other"
    assert config.metadata["owner"] == "eval-team"
    assert config.metadata["nested"]["tier"] == 1
    assert config.assertions[0].params["tool_name"] == "search_flights"


def test_empty_tasks_list_is_allowed() -> None:
    config = parse_suite_mapping(
        {
            "schema_version": SCHEMA_VERSION,
            "suite_name": "empty-suite",
            "tasks": [],
        }
    )
    assert config.tasks == ()
    assert config.assertions == ()
    assert dict(config.metadata) == {}


def test_all_supported_assertion_types_accepted() -> None:
    assertions = [{"type": name, "params": {}} for name in sorted(SUPPORTED_ASSERTION_TYPES)]
    config = parse_suite_mapping(_valid_suite_dict(assertions=assertions))
    assert {spec.type for spec in config.assertions} == SUPPORTED_ASSERTION_TYPES


def test_duplicate_task_id_rejected_with_index() -> None:
    raw = _valid_suite_dict(
        tasks=[
            {"task_id": "dup-1", "prompt": "First"},
            {"task_id": "unique", "prompt": "Second"},
            {"task_id": "dup-1", "prompt": "Third"},
        ]
    )
    with pytest.raises(SuiteConfigError) as exc_info:
        parse_suite_mapping(raw)

    assert exc_info.value.field_path == "tasks[2].task_id"
    assert "dup-1" in str(exc_info.value)
    assert "tasks[0]" in str(exc_info.value)


def test_unknown_assertion_type_rejected() -> None:
    raw = _valid_suite_dict(
        assertions=[{"type": "llm_judge", "params": {"rubric": "be nice"}}],
    )
    with pytest.raises(SuiteConfigError) as exc_info:
        parse_suite_mapping(raw)

    assert exc_info.value.field_path == "assertions[0].type"
    assert "llm_judge" in str(exc_info.value)


def test_unknown_top_level_typo_key_rejected() -> None:
    raw = _valid_suite_dict(suit_name="typo")
    with pytest.raises(SuiteConfigError) as exc_info:
        parse_suite_mapping(raw)

    assert exc_info.value.field_path == "suit_name"
    assert "suit_name" in str(exc_info.value)


def test_unknown_task_and_assertion_keys_rejected() -> None:
    with pytest.raises(SuiteConfigError) as task_exc:
        parse_suite_mapping(_valid_suite_dict(tasks=[{"task_id": "t-1", "prompt": "hi", "x": 1}]))
    assert task_exc.value.field_path == "tasks[0].x"

    with pytest.raises(SuiteConfigError) as assert_exc:
        parse_suite_mapping(
            _valid_suite_dict(assertions=[{"type": "exact_match", "params": {}, "extra": True}])
        )
    assert assert_exc.value.field_path == "assertions[0].extra"


@pytest.mark.parametrize("bad_version", ["2.0", "0.9", "", 1.0, None])
def test_bad_schema_version_rejected(bad_version: object) -> None:
    with pytest.raises(SuiteConfigError) as exc_info:
        parse_suite_mapping(_valid_suite_dict(schema_version=bad_version))

    assert exc_info.value.field_path == "schema_version"


@pytest.mark.parametrize("bad_timeout", [True, False, 0, -5, float("inf"), float("nan"), "10"])
def test_invalid_timeout_seconds_rejected(bad_timeout: object) -> None:
    raw = _valid_suite_dict(
        tasks=[{"task_id": "t-1", "prompt": "Run", "timeout_seconds": bad_timeout}]
    )
    with pytest.raises(SuiteConfigError) as exc_info:
        parse_suite_mapping(raw)

    assert exc_info.value.field_path == "tasks[0].timeout_seconds"


@pytest.mark.parametrize("bad_name", ["", "   ", 123])
def test_invalid_suite_name_and_assertion_name_rejected(bad_name: object) -> None:
    with pytest.raises(SuiteConfigError) as suite_exc:
        parse_suite_mapping(_valid_suite_dict(suite_name=bad_name))
    assert suite_exc.value.field_path == "suite_name"

    with pytest.raises(SuiteConfigError) as assert_exc:
        parse_suite_mapping(
            _valid_suite_dict(assertions=[{"type": "exact_match", "params": {}, "name": bad_name}])
        )
    assert assert_exc.value.field_path == "assertions[0].name"


def test_non_string_keys_rejected() -> None:
    with pytest.raises(SuiteConfigError) as root_exc:
        parse_suite_mapping({1: "bad"})
    assert root_exc.value.field_path is None

    with pytest.raises(SuiteConfigError) as params_exc:
        parse_suite_mapping(
            _valid_suite_dict(assertions=[{"type": "exact_match", "params": {1: "bad"}}])
        )
    assert params_exc.value.field_path == "assertions[0].params"

    with pytest.raises(SuiteConfigError) as meta_exc:
        parse_suite_mapping(_valid_suite_dict(metadata={"nested": {2: "bad"}}))
    assert meta_exc.value.field_path == "metadata.nested"


def test_load_suite_json_round_trip(tmp_path: Path) -> None:
    suite_file = tmp_path / "suite.json"
    suite_file.write_text(json.dumps(_valid_suite_dict()), encoding="utf-8")

    loaded = load_suite_json(suite_file)
    assert loaded.suite_name == "travel-booking-smoke"
    assert [task.task_id for task in loaded.tasks] == ["t-1", "t-2"]
    assert load_suite_json(str(suite_file)) == loaded


def test_load_suite_json_invalid_json_raises_suite_config_error(tmp_path: Path) -> None:
    suite_file = tmp_path / "broken.json"
    suite_file.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(SuiteConfigError) as exc_info:
        load_suite_json(suite_file)

    assert "invalid JSON" in str(exc_info.value)


@pytest.mark.parametrize("payload", ["[]", '"hello"', "42", "null", "true"])
def test_load_suite_json_non_object_root_rejected(tmp_path: Path, payload: str) -> None:
    suite_file = tmp_path / "list_root.json"
    suite_file.write_text(payload, encoding="utf-8")

    with pytest.raises(SuiteConfigError) as exc_info:
        load_suite_json(suite_file)

    assert "JSON object" in str(exc_info.value)


def test_load_suite_json_invalid_utf8_raises_suite_config_error(tmp_path: Path) -> None:
    suite_file = tmp_path / "bad_utf8.json"
    suite_file.write_bytes(b"\xff\xfe{}")

    with pytest.raises(SuiteConfigError) as exc_info:
        load_suite_json(suite_file)

    assert "UTF-8" in str(exc_info.value)
