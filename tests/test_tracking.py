"""The code version every result records: rewriting a results file must not mark the code as changed."""

import subprocess

from hdl import config
from hdl.models import tracking


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_results_are_outputs_but_code_changes_count(tmp_path, monkeypatch):
    (tmp_path / "results").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / "results" / "scores.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "src" / "model.py").write_text("x = 1\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "start")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    clean = tracking.git_commit()
    assert len(clean) == 40 and not clean.endswith("+uncommitted")
    (tmp_path / "results" / "scores.json").write_text('{"cv": 1}\n', encoding="utf-8")
    assert tracking.git_commit() == clean  # a rewritten result is an output, not a code change
    (tmp_path / "src" / "model.py").write_text("x = 2\n", encoding="utf-8")
    assert tracking.git_commit() == clean + "+uncommitted"
