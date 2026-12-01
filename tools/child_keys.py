"""Every `premiere("<child>", {...})` a composite command makes: are its literal keys the child's params?

    python tools/child_keys.py      # prints each call site; exit 1 if a key is not a param

Dict arguments built elsewhere (`premiere("x", args)`) are listed as DYNAMIC for a reader to check.
"""
import ast
import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cutdeck  # noqa: E402
from cutdeck.driver_commands import COMMANDS  # noqa: E402

PARAMS = {n: {p[0] for p in c.params} for n, c in COMMANDS.items()}
bad = ok = 0
for path in sorted(Path(cutdeck.__file__).parent.rglob("*.py")):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and len(node.args) >= 1 and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str) and node.args[0].value in COMMANDS):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name not in ("premiere", "_premiere", "call"):
            continue
        child, where = node.args[0].value, f"{path.relative_to(Path(cutdeck.__file__).parent.parent)}:{node.lineno}"
        arg = node.args[1] if len(node.args) > 1 else None
        if arg is None:
            continue
        if isinstance(arg, ast.Dict) and all(isinstance(k, ast.Constant) for k in arg.keys):
            ok += 1
            # a child with an `options` param takes its option keys on top (the helper's rule)
            extra = [] if "options" in PARAMS[child] else sorted({k.value for k in arg.keys} - PARAMS[child])
            if extra:
                bad += 1
                print(f"BAD      {where} {child} {extra}")
        else:
            print(f"DYNAMIC  {where} {child} {ast.unparse(arg)[:90]}")
print(f"{ok} literal call sites checked; {bad} send a key the child does not take")
sys.exit(1 if bad else 0)
