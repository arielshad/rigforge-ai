"""The add-on's command splitting, including Windows paths (regression: CI on windows-latest)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender_addon"))
from rigforge_addon import split_command  # noqa: E402


@pytest.mark.parametrize("cmd,want", [
    (r"C:\hostedtoolcache\Python\3.13\x64\python.exe -m rigforge.cli",
     [r"C:\hostedtoolcache\Python\3.13\x64\python.exe", "-m", "rigforge.cli"]),
    (r'"C:\Program Files\RigForge\venv\Scripts\rigforge.exe"',
     [r"C:\Program Files\RigForge\venv\Scripts\rigforge.exe"]),
    (r'"C:\My Tools\python.exe" -m rigforge.cli', [r"C:\My Tools\python.exe", "-m", "rigforge.cli"]),
])
def test_windows_paths_keep_backslashes(cmd, want):
    assert split_command(cmd, windows=True) == want


def test_posix_quoting():
    assert split_command('"/opt/my tools/bin/python" -m rigforge.cli', windows=False) == [
        "/opt/my tools/bin/python", "-m", "rigforge.cli"]


def test_existing_file_with_spaces_is_one_argument(tmp_path):
    exe = tmp_path / "dir with space" / "rigforge"
    exe.parent.mkdir()
    exe.write_text("")
    assert split_command(str(exe)) == [str(exe)]
