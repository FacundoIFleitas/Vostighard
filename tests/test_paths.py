from pathlib import Path

from core import paths


def test_linux_keeps_the_usual_folders(monkeypatch):
    monkeypatch.setattr(paths, "WINDOWS", False)
    assert paths.data_dir() == Path.home() / ".local" / "share" / "vostighard"
    assert paths.cache_dir() == Path.home() / ".cache" / "vostighard"


def test_windows_uses_local_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "WINDOWS", True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "Vostighard"
    assert paths.cache_dir() == tmp_path / "Vostighard" / "cache"
