"""The line count every debloat PR reports: tracked code, minus the vendored Adobe reference.

    python tools/debloat/count.py
"""
import collections, subprocess
from pathlib import Path

ROOT = Path.cwd()  # the checkout being measured; run from its root
CODE = (".py", ".js", ".cjs", ".mjs", ".css", ".html")


def main():
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, cwd=ROOT,
                           encoding="utf-8").stdout.splitlines()
    by = collections.Counter()
    for f in files:
        if f.endswith(CODE) and not f.startswith("reference/"):
            with open(ROOT / f, encoding="utf-8", errors="ignore") as fh:
                by["tests" if f.startswith("tests/") else "product"] += sum(1 for _ in fh)
    print(f"product {by['product']}  tests {by['tests']}  total {sum(by.values())}")


if __name__ == "__main__":
    main()
