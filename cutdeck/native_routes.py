"""Compatibility facade over `cutdeck.actions` for `menu_command` and `key_command`."""
from __future__ import annotations

from cutdeck.actions import FALLBACK, run_bridge_or as run_or, run_key, run_menu

__all__ = ["FALLBACK", "run_or", "run_key", "run_menu"]
