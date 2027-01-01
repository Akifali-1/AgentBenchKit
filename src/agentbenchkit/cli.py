"""Command-line interface entry point for AgentBenchKit."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from agentbenchkit import __version__


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level AgentBenchKit argument parser."""
    parser = argparse.ArgumentParser(
        prog="agentbenchkit",
        description=(
            "Deterministic evaluation and regression testing toolkit for AI agents, "
            "tool calls, and execution trajectories."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the AgentBenchKit CLI and return a process exit code."""
    parser = build_parser()
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
