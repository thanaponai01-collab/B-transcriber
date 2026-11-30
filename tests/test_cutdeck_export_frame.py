"""Tests for export_frame argument validation, auto-pruning, and caller cleanup."""
from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image
import pytest

from cutdeck import driver_commands, premiere_ui


def test_export_frame_arguments_defaults_and_validation():
    prepare = driver_commands.COMMANDS["export_frame"].prepare

    assert prepare({}, None) == {"format": "jpg"}
    assert prepare({"sequence": "Main", "ticks": "254016000000"}, None) == {
        "sequence": "Main",
        "ticks": "254016000000",
        "format": "jpg",
    }
    assert prepare({"format": "png", "scale": 0.5}, None) == {
        "format": "png",
        "scale": 0.5,
    }
    assert prepare({"scale": 1}, None) == {"format": "jpg", "scale": 1.0}

    for bad in (
        {"format": "webp"},
        {"format": "jpeg"},
        {"format": 123},
        {"scale": 0.05},
        {"scale": 1.5},
        {"scale": True},
        {"scale": "0.5"},
    ):
        with pytest.raises(ValueError):
            prepare(bad, None)


def test_prune_frames_keeps_newest_and_preserves_other_files(tmp_path):
    # Create 40 mixed .png and .jpg check frames plus non-frame files and a subdir.
    for i in range(40):
        ext = "png" if i % 2 == 0 else "jpg"
        (tmp_path / f"cutdeck-frame-{1000 + i}.{ext}").write_bytes(b"x")
    hold = tmp_path / "CutDeck_Hold_1234.png"
    hold.write_bytes(b"hold")
    note = tmp_path / "notes.txt"
    note.write_text("keep", encoding="utf-8")
    sub = tmp_path / "subdir"
    sub.mkdir()

    current = tmp_path / "cutdeck-frame-1039.jpg"
    removed = driver_commands.prune_frames(current, keep=30)
    assert removed == 10

    remaining = sorted(p.name for p in tmp_path.iterdir())
    expected_frames = sorted(
        f"cutdeck-frame-{1000 + i}.{'png' if i % 2 == 0 else 'jpg'}" for i in range(10, 40)
    )
    assert remaining == sorted(expected_frames + ["CutDeck_Hold_1234.png", "notes.txt", "subdir"])


def test_prune_frames_never_deletes_current_even_if_older_timestamp(tmp_path):
    for i in range(35):
        (tmp_path / f"cutdeck-frame-{2000 + i}.jpg").write_bytes(b"x")
    oldest = tmp_path / "cutdeck-frame-2000.jpg"
    removed = driver_commands.prune_frames(oldest, keep=30)
    assert removed == 4  # 5 outside keep, minus `oldest` itself
    assert oldest.exists()


def test_prune_frames_handles_large_folder_quickly(tmp_path):
    for i in range(2000):
        (tmp_path / f"cutdeck-frame-{10000 + i}.jpg").write_bytes(b"")
    current = tmp_path / "cutdeck-frame-11999.jpg"
    removed = driver_commands.prune_frames(current, keep=30)
    assert removed == 1970
    assert len(list(tmp_path.iterdir())) == 30


def test_premiere_ui_frame_requests_png_and_unlinks(tmp_path):
    frame_path = tmp_path / "cutdeck-frame-12345.png"
    Image.new("RGBA", (16, 16), (10, 20, 30, 255)).save(frame_path)
    seen = []

    async def fake_premiere(command, args):
        seen.append((command, args))
        return {"path": str(frame_path)}

    img = asyncio.run(premiere_ui._frame(fake_premiere, "Seq", "0"))
    assert seen == [("export_frame", {"sequence": "Seq", "ticks": "0", "format": "png"})]
    assert img.mode == "RGB"
    assert img.size == (16, 16)
    assert not frame_path.exists()
