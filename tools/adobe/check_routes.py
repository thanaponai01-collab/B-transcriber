"""CLAUDE.md rule 2 for routes: every command in the table cutdeck/driver_commands.py (family code in
cutdeck/commands/) takes only routes proven live, and none that is off limits.

    python tools/adobe/check_routes.py [--json] [--commands MODULE] [--facts PATH]

Fails (exit 1) when a command has no LIVE row with a Premiere version in docs/PREMIERE_FACTS.md
"Route proof per command", when its row names other routes than the command declares, when it
declares an off-limits or unknown route, or when the code it reaches names Premiere's first-party
scripting (hSLScripting, the built-in MCP server). Run by tests/cutdeck_route_proof.test.cjs.
"""
from __future__ import annotations

import argparse
import ast
import importlib
import importlib.util
import inspect
import json
import re
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECTION = "## Route proof per command"
CONTROL_MAP = ROOT / "docs" / "PREMIERE_CONTROL_MAP.md"
CONTROL_MAP_BEGIN = "<!-- BEGIN GENERATED: COMMAND_TABLE -->"
CONTROL_MAP_END = "<!-- END GENERATED: COMMAND_TABLE -->"
# First-party only: PREMIERE_FACTS "UXP platform" rows on hSLScripting and the built-in MCP server.
OFF_LIMITS = {"first_party_mcp", "hsl_scripting"}
OFF_LIMITS_CODE = re.compile(r"hSLScripting|EnableMCPServer|(?:localhost|127\.0\.0\.1|::1)\W{1,4}3111\b")
ROW = re.compile(r"^\|\s*`([A-Za-z0-9_]+)`\s*\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|\s*$")


def proof_rows(facts: Path) -> tuple[dict[str, dict], list[str]]:
    text = facts.read_text(encoding="utf-8")
    start = text.find(SECTION)
    if start < 0:
        return {}, []
    body = text[start + len(SECTION):]
    end = body.find("\n## ")
    rows, repeated = {}, []
    for line in (body if end < 0 else body[:end]).splitlines():
        m = ROW.match(line)
        if m:
            name, routes, status, version, date, proof = (g.strip() for g in m.groups())
            if name in rows:
                repeated.append(name)
            rows[name] = {"routes": tuple(r.strip() for r in routes.split(",") if r.strip()),
                          "status": status, "version": version, "date": date, "proof": proof}
    return rows, repeated


def code_files() -> list[Path]:
    """Everything a command can reach: all helper code and all panel code."""
    return sorted(ROOT.glob("cutdeck/**/*.py")) + sorted(p for p in ROOT.glob("uxp/cutdeck/**/*.js") if "node_modules" not in p.parts)


def _parse_fn_ast(fn) -> ast.AST | None:
    try:
        src = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        return None
    try:
        return ast.parse(src)
    except SyntaxError:
        if "lambda" in src:
            snippet = src[src.index("lambda"):].rstrip(" ,\n\r)")
            try:
                return ast.parse(snippet)
            except SyntaxError:
                return None
        return None


def _subcommand_calls(fn, visited: set[int] | None = None) -> set[str]:
    if fn is None:
        return set()
    if visited is None:
        visited = set()
    fn_id = id(fn)
    if fn_id in visited:
        return set()
    visited.add(fn_id)
    tree = _parse_fn_ast(fn)
    if tree is None:
        return set()

    imported_mods: dict[str, object] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                try:
                    mod = importlib.import_module(f"{node.module}.{alias.name}" if alias.name != "*" else node.module)
                except Exception:
                    try:
                        mod = getattr(importlib.import_module(node.module), alias.name, None)
                    except Exception:
                        mod = None
                if mod is not None:
                    imported_mods[alias.asname or alias.name] = mod

    found: set[str] = set()
    fn_globals = getattr(fn, "__globals__", {}) or {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (isinstance(func, ast.Name) and func.id in ("premiere", "premiere_")
                and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            found.add(node.args[0].value)
            continue
        passes_premiere = any(
            isinstance(a, ast.Name) and a.id in ("premiere", "premiere_") for a in node.args
        ) or any(
            isinstance(kw.value, ast.Name) and kw.value.id in ("premiere", "premiere_") for kw in node.keywords
        )
        if not passes_premiere:
            continue
        target = None
        if isinstance(func, ast.Name):
            target = fn_globals.get(func.id)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            obj = imported_mods.get(func.value.id) or fn_globals.get(func.value.id)
            if obj is not None:
                target = getattr(obj, func.attr, None)
        if callable(target):
            found.update(_subcommand_calls(target, visited))
    return found


def transitive_routes(commands: dict) -> dict[str, list[str]]:
    """Derive transitive union of routes for each command via AST inspection of `cmd.run`."""
    direct_calls = {
        name: _subcommand_calls(cmd.run) if cmd.run is not None else set()
        for name, cmd in commands.items()
    }
    result: dict[str, list[str]] = {}
    for name, cmd in commands.items():
        seen_cmds: set[str] = {name}
        queue = [c for c in direct_calls[name] if c in commands]
        ordered_routes: list[str] = list(cmd.routes)
        route_set = set(ordered_routes)
        while queue:
            sub = queue.pop(0)
            if sub in seen_cmds:
                continue
            seen_cmds.add(sub)
            for r in commands[sub].routes:
                if r not in route_set:
                    route_set.add(r)
                    ordered_routes.append(r)
            for nxt in direct_calls.get(sub, ()):
                if nxt in commands and nxt not in seen_cmds:
                    queue.append(nxt)
        result[name] = ordered_routes
    return result


def render_control_map_table(commands: dict, rows: dict[str, dict], transitive: dict[str, list[str]]) -> str:
    lines = [
        CONTROL_MAP_BEGIN,
        "| Command | Hint | Declared Routes | Transitive Routes | Proof |",
        "|---|---|---|---|---|",
    ]
    for name, cmd in commands.items():
        declared = ", ".join(cmd.routes) or "-"
        trans = ", ".join(transitive.get(name, cmd.routes)) or "-"
        row = rows.get(name)
        proof = f"{row['status']} {row['date']} ({row['version']})" if row else "UNPROVEN"
        lines.append(f"| `{name}` | {cmd.hint} | {declared} | {trans} | {proof} |")
    lines.append(CONTROL_MAP_END)
    return "\n".join(lines)


def write_control_map(commands: dict, rows: dict[str, dict], transitive: dict[str, list[str]],
                      path: Path = CONTROL_MAP) -> None:
    block = render_control_map_table(commands, rows, transitive)
    text = path.read_text(encoding="utf-8")
    if CONTROL_MAP_BEGIN in text and CONTROL_MAP_END in text:
        before = text[:text.index(CONTROL_MAP_BEGIN)]
        after = text[text.index(CONTROL_MAP_END) + len(CONTROL_MAP_END):]
        updated = before + block + after
    else:
        sep = "\n\n" if not text.endswith("\n\n") else ""
        updated = text.rstrip("\n") + sep + "## Generated command table\n\n" + block + "\n"
    path.write_text(updated, encoding="utf-8")


def check(commands_module: str, facts: Path) -> dict:
    sys.path.insert(0, str(ROOT))
    if commands_module.endswith(".py"):  # a test's stand-in table
        spec = importlib.util.spec_from_file_location("commands_under_test", commands_module)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    else:
        module = importlib.import_module(commands_module)
    commands, routes = module.COMMANDS, module.ROUTES
    rows, repeated = proof_rows(facts)
    problems = [f"{name}: more than one row" for name in repeated]
    for name, command in commands.items():
        declared = tuple(command.routes)
        for route in declared:
            if route in OFF_LIMITS:
                problems.append(f"{name}: route {route} is off limits")
            elif route not in routes:
                problems.append(f"{name}: route {route} is not one of ROUTES")
        if command.run is not None and OFF_LIMITS_CODE.search(inspect.getsource(command.run)):
            problems.append(f"{name}: its code reaches Premiere's first-party scripting")
        row = rows.get(name)
        if row is None:
            problems.append(f"{name}: no row in PREMIERE_FACTS \"Route proof per command\"")
            continue
        if row["status"] != "LIVE":
            problems.append(f"{name}: status {row['status']!r}, not LIVE")
        if not re.fullmatch(r"\d+\.\d+(\.\d+)*", row["version"]):
            problems.append(f"{name}: no Premiere version ({row['version']!r})")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row["date"]) or not row["proof"]:
            problems.append(f"{name}: needs a date and a proof")
        if set(row["routes"]) != set(declared):
            problems.append(f"{name}: row says routes {', '.join(row['routes'])}, command declares {', '.join(declared)}")
    for name in rows.keys() - commands.keys():
        problems.append(f"{name}: row for a command that does not exist")
    for f in [Path(module.__file__)] + code_files():
        rel = f.resolve().relative_to(ROOT).as_posix() if f.resolve().is_relative_to(ROOT) else str(f)
        if OFF_LIMITS_CODE.search(f.read_text(encoding="utf-8")):
            problems.append(f"{rel}: names Premiere's first-party scripting")
    transitive = transitive_routes(commands)
    return {"commands": len(commands), "rows": len(rows), "problems": problems, "transitive_routes": transitive}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--write-control-map", action="store_true")
    parser.add_argument("--commands", default="cutdeck.driver_commands")
    parser.add_argument("--facts", type=Path, default=ROOT / "docs/PREMIERE_FACTS.md")
    parser.add_argument("--control-map", type=Path, default=CONTROL_MAP)
    args = parser.parse_args()
    result = check(args.commands, args.facts)
    if args.write_control_map:
        module = importlib.import_module(args.commands)
        rows, _ = proof_rows(args.facts)
        write_control_map(module.COMMANDS, rows, result["transitive_routes"], args.control_map)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{result['commands']} commands, {result['rows']} proof rows")
        for problem in result["problems"]:
            print("  " + problem)
    return 1 if result["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
