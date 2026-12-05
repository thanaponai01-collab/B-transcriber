"""Optional native Rust acceleration (cutdeck_core) with CUTDECK_NO_RUST=1 fallback."""
from __future__ import annotations

import os


def get_core():
    """Return the cutdeck_core module when available and not disabled via CUTDECK_NO_RUST=1."""
    if os.environ.get("CUTDECK_NO_RUST") == "1":
        return None
    try:
        import cutdeck_core
    except ImportError:
        return None
    return cutdeck_core
