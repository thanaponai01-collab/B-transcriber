"""What no route runs for an agent: cutdeck/deny.json, one file for the Bridge, the menu and the keys
(issue 324 B2). The Bridge plugin will generate its own deny list from it (B5), so it holds plain
strings and no regex.

Each class is {name, reason, routes, ids, id_prefixes, id_contains, name_suffixes, menu_prefixes}.
`routes` names the routes it refuses on: native, menu or keys. Every match ignores case.
- ids, id_prefixes, id_contains: a Premiere command id (native and keys).
- name_suffixes: the command's name in the Bridge command table (native) or the end of a menu path
  (menu), e.g. "..." for an item that opens a dialog.
- menu_prefixes: the start of a menu path as premiere_list_menu prints it (menu).
The first class in file order that matches is the command's class. On the Bridge the deny list sets
only the minimum: an id must also be in cutdeck/native_registry.py (native_bridge.call).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

PATH = Path(__file__).with_name("deny.json")
ROUTES = ("native", "menu", "keys")
FIELDS = ("ids", "id_prefixes", "id_contains", "name_suffixes", "menu_prefixes")


@dataclass(frozen=True)
class DenyClass:
    name: str
    reason: str
    routes: tuple[str, ...]
    ids: frozenset[str]
    id_prefixes: tuple[str, ...]
    id_contains: tuple[str, ...]
    name_suffixes: tuple[str, ...]
    menu_prefixes: tuple[str, ...]

    def matches_id(self, id: str) -> bool:
        i = id.lower()
        return i in self.ids or i.startswith(self.id_prefixes) or any(s in i for s in self.id_contains)

    def matches_name(self, name: str) -> bool:
        return name.lower().endswith(self.name_suffixes)

    def matches_path(self, path: str) -> bool:
        p = path.lower()
        return p.startswith(self.menu_prefixes) or p.endswith(self.name_suffixes)


def load(path: Path = PATH) -> tuple[DenyClass, ...]:
    """The classes in file order, checked: every field present, a list of strings, no other key."""
    classes = []
    for row in json.loads(path.read_text(encoding="utf-8"))["classes"]:
        want = {"name", "reason", "routes", *FIELDS}
        if set(row) != want:
            raise ValueError(f"deny class {row.get('name')!r}: keys must be {', '.join(sorted(want))}")
        if not set(row["routes"]) <= set(ROUTES) or not row["routes"]:
            raise ValueError(f"deny class {row['name']}: routes must be some of {', '.join(ROUTES)}")
        for field in FIELDS:
            if not all(isinstance(v, str) and v for v in row[field]):
                raise ValueError(f"deny class {row['name']}: {field} must be a list of strings")
        low = {f: tuple(v.lower() for v in row[f]) for f in FIELDS}
        classes.append(DenyClass(row["name"], row["reason"], tuple(row["routes"]), frozenset(low["ids"]),
                                 low["id_prefixes"], low["id_contains"], low["name_suffixes"], low["menu_prefixes"]))
    if len({c.name for c in classes}) != len(classes):
        raise ValueError("two deny classes share a name")
    return tuple(classes)


CLASSES = load()


def native(id: str, name: str | None = None) -> DenyClass | None:
    """The class that refuses Bridge command `id` (its table name, when known, also counts)."""
    return next((c for c in CLASSES if "native" in c.routes
                 and (c.matches_id(id) or (name is not None and c.matches_name(name)))), None)


def keys(id: str) -> DenyClass | None:
    """The class that refuses pressing the shortcut of command `id`."""
    return next((c for c in CLASSES if "keys" in c.routes and c.matches_id(id)), None)


def menu(path: str) -> DenyClass | None:
    """The class that refuses posting menu item `path`."""
    return next((c for c in CLASSES if "menu" in c.routes and c.matches_path(path)), None)
