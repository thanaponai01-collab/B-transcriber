"""Pass 2 lever: tests whose covered product code is gone at this head.

    python tools/debloat/orphans.py BASELINE_DIR > orphans.json

BASELINE_DIR is what who_tests_what.sh captured before pass 1. A unit is one function (by
qualified name) in one product file; a test covered the units whose lines it ran. A test is an
orphan when every unit it covered is gone here: its file deleted, or no function of that
qualified name left in it. Lines that only ran on import never count. Python tests are matched
per test function, node tests per test file. A candidate, not a verdict: read each before
deleting it.
"""
import ast, collections, json, re, subprocess, sys
from pathlib import Path

ROOT = Path.cwd()


def py_qualnames(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, SyntaxError):
        return set()
    names = set()

    def walk(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(prefix + child.name)
                walk(child, prefix + child.name + ".")
    walk(tree, "")
    return names


def renames(baseline):
    """Files git sees as moved since the baseline head: old path -> new path."""
    head = (baseline / "HEAD").read_text().strip()
    out = subprocess.run(["git", "diff", "--name-status", "-M", head, "HEAD"], capture_output=True,
                         text=True, cwd=ROOT).stdout
    return {old: new for kind, old, new in (l.split("\t") for l in out.splitlines()
                                            if l.startswith("R"))}


RENAMED = {}


def alive_py(file, qual, cache={}):
    file = RENAMED.get(file, file)
    if file not in cache:
        cache[file] = py_qualnames(ROOT / file) if (ROOT / file).exists() else None
    names = cache[file]
    return names is not None and qual in names


def python(baseline):
    data = json.load(open(baseline / "py_contexts.json", encoding="utf-8"))
    units = collections.defaultdict(set)  # test -> {(file, qual)}
    for file, rec in data["files"].items():
        file = file.replace("\\", "/")
        if file.startswith("tests/"):
            continue
        for qual, fn in rec.get("functions", {}).items():
            if not qual:
                continue
            for line in fn.get("executed_lines", []):
                for ctx in rec["contexts"].get(str(line), []):
                    if ctx:
                        units[ctx].add((file, qual))
    out = {}
    for test, us in units.items():
        if us and not any(alive_py(f, q) for f, q in us):
            out[test] = sorted(f"{f}::{q}" for f, q in us)
    return out


def js_alive(file, name):
    p = ROOT / file
    if not p.exists():
        return False
    return not name or re.search(rf"\b{re.escape(name)}\b", p.read_text(encoding="utf-8", errors="ignore")) is not None


def node(baseline):
    out = {}
    for test_dir in sorted((baseline / "v8").iterdir()):
        units = set()
        for cov in test_dir.glob("*.json"):
            for script in json.load(open(cov, encoding="utf-8")).get("result", []):
                url = script.get("url", "")
                if not url.startswith("file:"):
                    continue
                m = re.search(r"/(uxp/cutdeck/.+|cutdeck/.+|subtitle_desk/.+|tools/.+)$",
                              url.replace("%20", " "))
                if not m:
                    continue
                for fn in script.get("functions", []):
                    if fn.get("functionName") and fn["ranges"][0]["count"] > 0:
                        units.add((m.group(1), fn["functionName"]))
        if units and not any(js_alive(f, n) for f, n in units):
            out[test_dir.name.removesuffix(".test") + ".test.cjs"] = sorted(f"{f}::{n}" for f, n in units)
    return out


def main():
    baseline = Path(sys.argv[1])
    RENAMED.update(renames(baseline))
    json.dump({"python_tests": python(baseline), "node_test_files": node(baseline)}, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
