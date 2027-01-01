"""AgentBenchKit: deterministic evaluation and regression testing for AI agents."""

from __future__ import annotations

from agentbenchkit.contracts import (
    SCHEMA_VERSION,
    AgentRun,
    AssertionResult,
    EvalReport,
    EvalResult,
    RunStatus,
    Task,
    ToolCall,
    TrajectoryEvent,
)
from agentbenchkit.runners import (
    AgentAdapter,
    CallableAgentAdapter,
    EvalRunner,
)

__all__ = [
    "SCHEMA_VERSION",
    "AgentAdapter",
    "AgentRun",
    "AssertionResult",
    "CallableAgentAdapter",
    "EvalReport",
    "EvalResult",
    "EvalRunner",
    "RunStatus",
    "Task",
    "ToolCall",
    "TrajectoryEvent",
    "__version__",
]

__version__ = "0.0.1.dev0"
