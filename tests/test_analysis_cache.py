"""analysis_cache.trim drops whole least-recently-used groups until the caches fit, never recent ones."""
import os
import time

from cutdeck import analysis_cache


def _file(path, size, age_days):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    t = time.time() - age_days * 86400
    os.utime(path, (t, t))
    return path


def test_trim_keeps_groups_used_in_the_last_day_even_over_the_limit(tmp_path, monkeypatch):
    old = _file(tmp_path / "hks_breaks" / "a.mel32v1.npz", 100, 2)
    fresh = _file(tmp_path / "hks_breaks" / "b.mel32v1.npz", 100, 0.1)
    analysis_cache.trim(tmp_path, limit=0)
    assert not old.exists() and fresh.exists()


def test_trim_leaves_caches_outside_its_root_alone(tmp_path):
    other = _file(tmp_path / "default" / "hks_layout" / "a.layout.npy", 100, 9)
    analysis_cache.trim(tmp_path / "custom", limit=0)
    assert other.exists()
