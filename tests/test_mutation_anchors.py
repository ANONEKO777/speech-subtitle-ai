"""`scripts/check_subtitle_io_mutations.py` runs the whole suite once per mutation, so it is seldom
run. These checks are cheap and run with the suite. The script leaves this file out of its runs."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from scripts import check_subtitle_io_mutations as script


@pytest.mark.parametrize("mutation", script.MUTATIONS, ids=lambda m: m.name)
def test_every_mutation_still_has_the_one_line_it_changes(mutation: script.Mutation) -> None:
    assert mutation.path.read_text(encoding="utf-8").count(mutation.old) == 1
    assert mutation.new != mutation.old


@pytest.mark.parametrize(
    ("code", "output", "said"),
    [
        (0, "3 passed\n", "SURVIVED"),
        (1, "FAILED tests/test_a.py::test_b - assert 0\n", "e.g. tests/test_a.py::test_b)"),
        (1, "ERROR tests/test_a.py::test_c - OSError\n", "e.g. tests/test_a.py::test_c)"),
        (2, "ERROR tests/test_a.py - SyntaxError\n", "NO RESULT"),
        (1, "", "NO RESULT"),
    ],
)
def test_a_run_is_a_kill_only_when_it_names_a_test(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    code: int,
    output: str,
    said: str,
) -> None:
    target = tmp_path / "module.py"
    target.write_bytes(b"a = 1\n")
    monkeypatch.setattr(script, "MUTATIONS", [script.Mutation("one", target, "1", "2")])

    def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert target.read_bytes() == b"a = 2\n"
        return subprocess.CompletedProcess(args, code, output, "")

    monkeypatch.setattr(subprocess, "run", run)

    status = script.main()

    assert said in capsys.readouterr().out
    assert status == (0 if "e.g." in said else 1)
    assert target.read_bytes() == b"a = 1\n"
