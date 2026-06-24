"""Smoke-test the Harbor agent import path."""

from __future__ import annotations

from agent import AgentHarness


def main() -> None:
    print(f"{AgentHarness.__name__}:{AgentHarness.name()}")


if __name__ == "__main__":
    main()
