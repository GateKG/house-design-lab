"""The command line: every command is listed, parses its options and starts (no long runs)."""

import argparse
import subprocess
import sys

import pytest

from hdl import cli

COMMANDS = {
    "data",
    "train",
    "evaluate-us",
    "evaluate-us-ranking",
    "sim",
    "pack-runs",
    "tune-uae-model",
    "train-uae-model",
    "score-uae-model",
    "evaluate-unseen-shapes",
    "evaluate-uae",
    "evaluate-egypt",
    "findings",
    "web-fixtures",
    "serve",
}


def test_every_command_is_listed():
    parser = cli.build_parser()
    commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    assert set(commands.choices) == COMMANDS
    assert all(
        callable(cli.build_parser().parse_args([c] + (["--set", "test"] if c == "sim" else [])).func) for c in COMMANDS
    )


@pytest.mark.parametrize(
    ("args", "option", "value"),
    [
        (["tune-uae-model"], "trials", 40),
        (["tune-uae-model", "--trials", "3"], "trials", 3),
        (["train", "--from-saved"], "from_saved", True),
        (["pack-runs", "--set", "train"], "set", "train"),
        (["serve", "--port", "9000"], "port", 9000),
        (["sim", "--set", "test", "--max-villas", "5"], "max_villas", 5),
    ],
)
def test_options_parse(args, option, value):
    assert getattr(cli.build_parser().parse_args(args), option) == value


def test_an_unknown_command_is_refused():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["evaluate-uae-model"])


def test_the_command_starts_as_a_program():
    out = subprocess.run([sys.executable, "-m", "hdl.cli", "--help"], capture_output=True, text=True, check=True)
    assert "score-uae-model" in out.stdout and "train-uae-model" in out.stdout


def test_sim_ends_with_an_error_when_runs_failed(monkeypatch, tmp_path):
    from hdl.sim import testset

    monkeypatch.setattr(testset, "run_set", lambda *a, **k: {"n_runs_recorded": 3, "n_runs_ok": 2})
    with pytest.raises(SystemExit, match="1 runs failed"):
        cli.main(["sim", "--set", "test", "--out", str(tmp_path)])
