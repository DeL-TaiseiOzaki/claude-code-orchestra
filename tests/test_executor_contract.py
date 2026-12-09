"""The executor's time limit is stated in the composed prompt.

The wrappers' timeout is a hard stop. A callee that is not told about it
cannot plan to finish inside it, so the contract header states it.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / ".claude" / "skills" / "_shared" / "executor_contract.py"
CONTRACT = "# Executor Contract\n\nDo the task.\n"


def load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("executor_contract", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_compose_prompt_states_the_timeout_before_the_delimiter() -> None:
    module = load_module()

    prompt = module.compose_prompt(CONTRACT, "Objective: x", timeout_sec=600)

    header, task = prompt.split("\n\n=== DELEGATED TASK ===\n\n")
    assert task == "Objective: x"
    assert header.startswith(CONTRACT.rstrip())
    assert "## Time Limit" in header
    assert "600 seconds (about 10 minutes)" in header


def test_short_timeout_is_stated_in_seconds_only() -> None:
    module = load_module()

    section = module.time_limit_section(45)

    assert "45 seconds of wall-clock time" in section
    assert "minutes" not in section


def test_compose_prompt_without_timeout_has_no_time_limit_section() -> None:
    module = load_module()

    prompt = module.compose_prompt(CONTRACT, "Objective: x")

    assert prompt == f"{CONTRACT.rstrip()}\n\n=== DELEGATED TASK ===\n\nObjective: x"


def test_composed_prompt_is_not_wrapped_again_with_another_timeout() -> None:
    module = load_module()
    first = module.compose_prompt(CONTRACT, "Objective: x", timeout_sec=900)

    again = module.compose_prompt(CONTRACT, first, timeout_sec=60)

    assert again == first
    assert again.count("=== DELEGATED TASK ===") == 1
