"""Smoke tests for the AgentBenchKit package scaffold."""

from __future__ import annotations

import pytest

import agentbenchkit
from agentbenchkit.cli import main


def test_package_exposes_version() -> None:
    assert isinstance(agentbenchkit.__version__, str)
    assert agentbenchkit.__version__


def test_cli_version_flag(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert agentbenchkit.__version__ in captured.out


def test_cli_no_args_exits_cleanly() -> None:
    assert main([]) == 0
