from pathlib import Path
from types import SimpleNamespace
import os

import pytest

from scholar import run


def test_cleanup_needs_mount_and_only_clears_session(tmp_path, monkeypatch):
    scratch = tmp_path/"scratch"
    session = scratch/"session"
    session.mkdir(parents=True)
    (session/"temporary").write_text("cache")
    (scratch/"outside").write_text("keep")
    assert not run.clear_training(scratch)
    assert (session/"temporary").exists()
    monkeypatch.setattr(Path, "is_mount", lambda path: path == scratch)
    assert run.clear_training(scratch)
    assert list(session.iterdir()) == []
    assert (scratch/"outside").read_text() == "keep"


@pytest.mark.skipif(os.name == "nt", reason="Linux service symlink protection")
def test_link_cannot_redirect_cleanup(tmp_path, monkeypatch):
    scratch = tmp_path/"scratch"
    scratch.mkdir()
    evidence = tmp_path/"evidence"
    evidence.mkdir()
    (evidence/"plan").touch()
    (scratch/"session").symlink_to(evidence)
    monkeypatch.setattr(Path, "is_mount", lambda path: path == scratch)
    assert not run.clear_training(scratch)
    assert (evidence/"plan").exists()


def test_pressure_and_forecast(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RECORDS", tmp_path)
    monkeypatch.setattr(run, "ROOT", tmp_path)
    free = {"/": 60, tmp_path: 9}
    monkeypatch.setattr(run.shutil, "disk_usage", lambda p: SimpleNamespace(free=free[p]*run.GIB))
    monkeypatch.setattr(run.os, "statvfs", lambda p: SimpleNamespace(f_files=100, f_favail=90),
                        raising=False)
    assert "WARNING" not in run.capacity(0)
    free["/"] = 45
    assert "days to reserve" not in run.capacity(86400)
    assert "WARNING host" in run.capacity(3*86400)
    free[tmp_path] = 2
    status = run.capacity(13*86400)
    assert "WARNING lab" in status and "days to reserve" not in status
