"""Unit tests for public package re-exports."""

from __future__ import annotations

from types import ModuleType

import agentbenchkit
from agentbenchkit import EvalRunner, Task, contracts, evaluators, reporting, runners
from agentbenchkit.evaluators import outputs, policies, tools
from agentbenchkit.reporting import compare, formatters, io, junit, metrics, redaction


def _collect_submodule_exports(submodules: tuple[ModuleType, ...]) -> dict[str, object]:
    exports: dict[str, object] = {}
    for submodule in submodules:
        for name in submodule.__all__:
            assert name not in exports, f"Duplicate export {name!r} across submodules"
            exports[name] = getattr(submodule, name)
    return exports


def test_top_level_public_api_matches_submodules() -> None:
    expected_sources: dict[str, object] = {
        "SCHEMA_VERSION": contracts.SCHEMA_VERSION,
        "AgentAdapter": runners.AgentAdapter,
        "AgentRun": contracts.AgentRun,
        "AssertionResult": contracts.AssertionResult,
        "CallableAgentAdapter": runners.CallableAgentAdapter,
        "EvalReport": contracts.EvalReport,
        "EvalResult": contracts.EvalResult,
        "EvalRunner": runners.EvalRunner,
        "RunStatus": contracts.RunStatus,
        "Task": contracts.Task,
        "ToolCall": contracts.ToolCall,
        "TrajectoryEvent": contracts.TrajectoryEvent,
        "__version__": agentbenchkit.__version__,
    }

    assert len(agentbenchkit.__all__) == len(set(agentbenchkit.__all__))
    assert set(agentbenchkit.__all__) == set(expected_sources)
    assert isinstance(agentbenchkit.__version__, str)
    assert agentbenchkit.__version__
    assert Task is contracts.Task
    assert EvalRunner is runners.EvalRunner

    for name in agentbenchkit.__all__:
        assert getattr(agentbenchkit, name) is expected_sources[name]


def test_evaluators_public_api_matches_submodules() -> None:
    expected = _collect_submodule_exports((outputs, tools, policies))

    assert len(evaluators.__all__) == len(set(evaluators.__all__))
    assert set(evaluators.__all__) == set(expected)

    for name in evaluators.__all__:
        assert getattr(evaluators, name) is expected[name]


def test_reporting_public_api_matches_submodules() -> None:
    expected = _collect_submodule_exports((redaction, formatters, io, compare, metrics, junit))

    assert len(reporting.__all__) == len(set(reporting.__all__))
    assert set(reporting.__all__) == set(expected)

    for name in reporting.__all__:
        assert getattr(reporting, name) is expected[name]
