"""Product functions that only tests name: delete them, then their tests are pass-2 orphans.

    python tools/debloat/deadfuncs.py > deadfuncs.json

A Python def or class, or a JS function, whose name appears in no tracked product file except
on its own definition line (strings, docs and configs count as a use: tables and `getattr`
reach code by name). Names shorter than 5 characters and dunders are skipped. A candidate, not
a verdict.
"""
import ast, collections, json, re, subprocess, sys
from pathlib import Path

ROOT = Path.cwd()
SKIP = re.compile(r"^(tests|reference|docs/archive|tools/debloat)/")


def tracked():
    return subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT,
                          encoding="utf-8").stdout.splitlines()


def defs(f, text):
    if f.endswith(".py"):
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return []
        return [(n.name, n.lineno, n.end_lineno) for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    out = []
    for m in re.finditer(r"^\s*(?:export\s+)?(?:async\s+)?function\s+(\w+)|^\s*(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?\(",
                         text, re.M):
        out.append((m[1] or m[2], text.count("\n", 0, m.start()) + 1, None))
    return out


def main():
    files = [f for f in tracked() if not SKIP.match(f)]
    texts = {f: (ROOT / f).read_text(encoding="utf-8", errors="ignore") for f in files
             if (ROOT / f).is_file() and f.endswith((".py", ".js", ".cjs", ".mjs", ".md", ".json",
                                                      ".yaml", ".html", ".cmd", ".ps1", ".txt"))}
    words = collections.Counter()
    for t in texts.values():
        words.update(re.findall(r"\w+", t))
    out = []
    for f, t in texts.items():
        if not f.endswith((".py", ".js", ".cjs", ".mjs")):
            continue
        for name, start, end in defs(f, t):
            if len(name) < 5 or name.startswith("__"):
                continue
            own = len(re.findall(rf"\b{re.escape(name)}\b", t.splitlines()[start - 1]))
            if words[name] - own == 0:
                out.append({"file": f, "name": name, "line": start,
                            "lines": (end - start + 1) if end else None})
    out.sort(key=lambda d: (d["file"], d["line"]))
    json.dump({"count": len(out), "lines": sum(d["lines"] or 0 for d in out), "dead": out},
              sys.stdout, indent=1)


if __name__ == "__main__":
    main()
