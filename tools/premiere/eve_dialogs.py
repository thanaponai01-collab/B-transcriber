"""Premiere's dialog templates (`Settings/EveScripts/*Dialog.adam.eve`) as data: one entry per dialog
with its window title and its controls in file order (type, identifier, label, group, default,
range, popup items). Read from the files on disk, nothing decompiled (FACTS: menus and dialogs are
plain .eve text).

    python tools/premiere/eve_dialogs.py   ->  docs/research/premiere-dialogs.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVE = Path("C:/Program Files/Adobe/Adobe Premiere Pro 2027/Settings/EveScripts")
OUT = REPO / "docs" / "research" / "premiere-dialogs.json"
CONTROLS = ("inline_edit_number", "edit_number", "edit_text", "checkbox", "popup", "radio_button", "slider")
CALL = re.compile(r"\b(view\s+dialog|group|" + "|".join(CONTROLS) + r"|popup_item)\s*\(")
TEXT = re.compile(r"""name\s*:\s*(['"])\$\$\$/[^=]*=(.*?)\1""")


def _args(src: str, start: int) -> tuple[str, int]:
    """The text inside the parentheses opening at `start`, and the index after them."""
    depth, i = 0, start
    while True:
        depth += {"(": 1, ")": -1}.get(src[i], 0)
        i += 1
        if depth == 0:
            return src[start + 1:i - 1], i


def _field(args: str, key: str):
    m = re.search(rf"\b{key}\s*:\s*(-?[\d.]+|true|false|'[^']*'|\"[^\"]*\")", args)
    if not m:
        return None
    v = m.group(1)
    return v.strip("'\"") if v[0] in "'\"" else (v == "true") if v in ("true", "false") else float(v)


def parse(src: str) -> dict:
    """One template's title and controls. Groups nest by braces; a control's group is the
    innermost named group around it."""
    dialog = {"title": None, "identifier": None, "controls": []}
    stack: list[tuple[int, str | None]] = []  # (brace depth when the group opened, its label)
    depth, pos = 0, 0
    for m in CALL.finditer(src):
        depth += src.count("{", pos, m.start()) - src.count("}", pos, m.start())
        while stack and depth <= stack[-1][0]:
            stack.pop()
        args, pos = _args(src, m.end() - 1)
        kind = m.group(1).split()[-1]
        label = (t.group(2) if (t := TEXT.search(args)) else None)
        if kind == "dialog":
            dialog.update(title=label, identifier=_field(args, "identifier"))
        elif kind == "group":
            stack.append((depth, label))
        elif kind == "popup_item":
            if dialog["controls"] and dialog["controls"][-1]["type"] == "popup":
                dialog["controls"][-1]["items"].append(label)
        else:
            group = next((g for _, g in reversed(stack) if g), None)
            control = {"type": kind, "identifier": _field(args, "identifier"), "label": label, "group": group}
            for key in ("value", "min_value", "max_value"):
                if (v := _field(args, key)) is not None:
                    control[key] = v
            if kind == "popup":
                control["items"] = []
            dialog["controls"].append(control)
    return dialog


def main() -> None:
    dialogs = {}
    for path in sorted(EVE.glob("*Dialog*.adam.eve")):
        d = parse(path.read_text(encoding="utf-8", errors="replace"))
        if d["title"]:
            dialogs[path.name] = d
    OUT.write_text(json.dumps({"source": str(EVE), "dialogs": dialogs}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(dialogs)} dialogs, {sum(len(d['controls']) for d in dialogs.values())} controls -> {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    sys.exit(main())
