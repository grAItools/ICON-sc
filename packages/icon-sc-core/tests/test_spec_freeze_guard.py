"""Work unit 0056: `tools/spec_freeze_guard.py` freezes by register status, not by id order.

The guard's frontier (`max` over unit-folder ids and `Next free number - 1`) overshoots
whenever a proposal is allocated ahead of the spec that graduates from it — the normal case
here, since 0057 is sequenced after 0056 and both proposal folders exist while 0056's spec is
authored. These tests pin the rule that replaced the bare id comparison: the REGISTRY row
decides wherever it exists, and the frontier only governs ids the register never mentions.

Each case builds a throwaway `development/` tree and drives the guard the way the hook does —
a PreToolUse payload on stdin, a deny JSON or silence on stdout.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
GUARD = REPO_ROOT / "tools" / "spec_freeze_guard.py"

#: A register whose §1 rows cover every status class the guard distinguishes, plus the
#: frontier inputs (the `0057-` folder is created by the fixture, not read from here).
_REGISTRY = """# REGISTRY — test double

**Next free number: 0058.**

| NNNN | slug | kinds | status |
|---|---|---|---|
| 0016 | never-allocated | — | gap |
| 0020 | gpu-validation | plan | pending |
| 0037 | p2-distributed | proposal | accepted-roadmap |
| 0053 | project-rename | spec + plan + report | executed |
| 0054 | work-unit-folders | spec + plan + report | this work unit |
| 0056 | pin-discipline-verification | proposal | proposed |
| 0057 | python-floor-3-12 | proposal | proposed (owner-directed; sequenced after 0056) |
"""


@pytest.fixture
def tree(tmp_path: pathlib.Path) -> pathlib.Path:
    """A minimal `development/` tree: the register above plus the two proposal folders.

    Returns:
        The project root containing `development/work/`.
    """
    work = tmp_path / "development" / "work"
    for unit in ("0056-pin-discipline-verification", "0057-python-floor-3-12"):
        (work / unit).mkdir(parents=True)
    (tmp_path / "development" / "REGISTRY.md").write_text(_REGISTRY, encoding="utf-8")
    return tmp_path


def _decide(payload: dict) -> str | None:
    """Run the guard on one PreToolUse payload.

    Args:
        payload: The hook payload (`tool_name` + `tool_input`).

    Returns:
        The deny reason, or None when the guard stays neutral.
    """
    result = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr  # the guard always exits 0 (fails open)
    if not result.stdout.strip():
        return None
    reason: str = json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    return reason


def _write_spec(tree: pathlib.Path, unit: str) -> dict:
    return {
        "tool_name": "Write",
        "tool_input": {"file_path": str(tree / "development" / "work" / unit / "spec.md")},
    }


@pytest.mark.parametrize(
    "unit",
    [
        "0056-pin-discipline-verification",  # the regression: below the 0057 frontier
        "0057-python-floor-3-12",
        "0020-gpu-validation",  # pending, far below the frontier
        "0037-p2-distributed",  # accepted-roadmap graduating to a spec
        "0058-brand-new",  # unallocated, at the frontier
    ],
)
def test_open_units_are_writable(tree: pathlib.Path, unit: str) -> None:
    """A unit the register leaves open stays writable regardless of the id frontier."""
    assert _decide(_write_spec(tree, unit)) is None


@pytest.mark.parametrize(
    "unit",
    [
        "0053-project-rename",  # executed
        "0054-work-unit-folders",  # unrecognised status — the allowlist freezes it
        "0016-never-allocated",  # gap id: no usable row, below the frontier
    ],
)
def test_consumed_units_are_frozen(tree: pathlib.Path, unit: str) -> None:
    """Executed, unrecognised-status, and never-allocated ids are all denied."""
    reason = _decide(_write_spec(tree, unit))
    assert reason is not None
    assert "is frozen" in reason
    assert "0058" in reason  # the deny message advises the next free number


def test_reading_a_frozen_spec_is_allowed(tree: pathlib.Path) -> None:
    """Reads were never the concern — only writes and mutating shell commands."""
    path = tree / "development" / "work" / "0053-project-rename" / "spec.md"
    assert _decide({"tool_name": "Bash", "tool_input": {"command": f"cat {path}"}}) is None


def test_redirect_onto_a_frozen_spec_is_denied(tree: pathlib.Path) -> None:
    """The Bash leg still catches a redirect onto a frozen spec."""
    path = tree / "development" / "work" / "0053-project-rename" / "spec.md"
    reason = _decide({"tool_name": "Bash", "tool_input": {"command": f"echo x > {path}"}})
    assert reason is not None and "is frozen" in reason


def test_the_live_register_leaves_0056_writable() -> None:
    """The rule holds against the real tree, not just the double (work unit 0056)."""
    live = REPO_ROOT / "development" / "work" / "0056-pin-discipline-verification" / "spec.md"
    assert _decide({"tool_name": "Write", "tool_input": {"file_path": str(live)}}) is None
