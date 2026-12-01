"""A composite command's child calls must pass the helper's key check (tools/child_keys.py)."""
import subprocess
import sys
from pathlib import Path


def test_every_literal_child_call_sends_only_the_childs_params():
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run([sys.executable, str(root / "tools" / "child_keys.py")], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
