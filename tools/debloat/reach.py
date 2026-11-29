"""Static reachability for the debloat passes: which tracked product files no entry reaches.

    python tools/debloat/reach.py usage.json > reach.json

Roots are the entry list (every `@ path` in features/*.md), the launchers and hooks, the
engine registry, and every file the 30-day usage evidence ran. Edges are Python imports and
UXP require()/import. A file no root reaches is a deletion candidate, not a verdict.
"""
import ast, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = re.compile(r"^(?!tests/|reference/|docs/archive/|tools/debloat/).+\.(py|js|cjs|mjs)$")


def tracked():
    return subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT,
                          encoding="utf-8").stdout.splitlines()


def lines(f):
    return sum(1 for _ in open(ROOT / f, encoding="utf-8", errors="ignore"))


def py_edges(f, mods):
    try:
        tree = ast.parse((ROOT / f).read_text(encoding="utf-8", errors="ignore"))
    except SyntaxError:
        return set()
    pkg = f[:-3].replace("/", ".").split(".")[:-1]
    out = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join(pkg[:len(pkg) - node.level + 1] + ([base] if base else []))
            names = [base] + [f"{base}.{a.name}" for a in node.names]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and \
                re.fullmatch(r"[a-z_]+(\.[a-z_0-9]+)+", node.value):
            names = [node.value]  # importlib targets such as the engine registry's loaders
        for n in names:
            parts = n.split(".")
            for i in range(len(parts), 0, -1):
                m = ".".join(parts[:i])
                if m in mods:
                    out.add(mods[m]);
                    # importing a.b.c runs a/__init__ and a/b/__init__
                    for j in range(1, i):
                        if ".".join(parts[:j]) in mods:
                            out.add(mods[".".join(parts[:j])])
                    break
    return out


def js_edges(f, files):
    text = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
    out = set()
    for spec in re.findall(r"""(?:require\(|from\s+|import\s*\(?)\s*["'](\.{1,2}/[^"']+)["']""", text):
        p = (Path(f).parent / spec).as_posix()
        p = str(Path(p)).replace("\\", "/")
        for cand in (p, p + ".js", p + ".cjs", p + ".mjs", p + "/index.js"):
            if cand in files:
                out.add(cand); break
    return out


def html_edges(f, files):
    text = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
    return {c for s in re.findall(r"""src=["']([^"']+)["']""", text)
            if (c := (Path(f).parent / s).as_posix()) in files}


def main():
    usage = json.load(open(sys.argv[1], encoding="utf-8")) if len(sys.argv) > 1 else {}
    files = set(tracked())
    mods = {}
    for f in files:
        if f.endswith(".py"):
            mods[f[:-3].replace("/", ".").removesuffix(".__init__")] = f
    roots = set()
    for md in ROOT.glob("features/*.md"):
        roots |= {p for p in re.findall(r"@ ([\w./-]+)", md.read_text(encoding="utf-8")) if p in files}
    roots |= {f for f in files if f.startswith((".claude/hooks/", ".claude/skills/")) and
              f.endswith((".py", ".js"))}
    roots |= {f for f in files if f.endswith((".html", "manifest.json")) and f.startswith("uxp/")}
    roots |= {f for f in usage.get("file_runs", {}) if f in files}
    for m in usage.get("python_modules", {}):
        if m in mods:
            roots.add(mods[m])
    for cmd in ("Start CutDeck.cmd", "Start SubtitleDesk.cmd", "transcribe.bat"):
        if cmd in files:
            for m in re.findall(r"-m\s+([\w.]+)", (ROOT / cmd).read_text(errors="ignore")):
                if m in mods:
                    roots.add(mods[m])
    seen, stack = set(), list(roots)
    while stack:
        f = stack.pop()
        if f in seen:
            continue
        seen.add(f)
        if f.endswith(".py"):
            stack += py_edges(f, mods)
        elif f.endswith((".js", ".cjs", ".mjs")):
            stack += js_edges(f, files)
        elif f.endswith(".html"):
            stack += html_edges(f, files)
    product = sorted(f for f in files if PRODUCT.match(f))
    dead = {f: lines(f) for f in product if f not in seen}
    live = sum(lines(f) for f in product if f in seen)
    json.dump({"product_lines_reached": live, "product_lines_unreached": sum(dead.values()),
               "unreached": dict(sorted(dead.items(), key=lambda kv: -kv[1]))},
              sys.stdout, indent=1)


if __name__ == "__main__":
    main()
