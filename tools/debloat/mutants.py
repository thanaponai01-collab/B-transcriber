"""Pass 3 lever: which test kills which mutant, so a test goes only when others kill its mutants.

    python tools/debloat/mutants.py CONTEXTS.json SOURCE.py [SOURCE.py ...] > kills.json

CONTEXTS.json is py_contexts.json from who_tests_what.sh at this head. For each source file it
mutates every covered function (comparison flipped, and/or swapped, `not` dropped, int +1,
True/False swapped, return value dropped), runs every test that covered that function, and
records the failing tests as that mutant's killers. Run it in a scratch worktree: it rewrites
the source files while it runs and restores them after.

`cover` is a greedy set of tests that together kill every killed mutant. A test in
`not_in_cover` may go only if every source file it covers was mutated here (it also guards
what it covers outside this run), and the mutants it killed are rerun after the deletion.
`kill_nothing` tests stay: these operators miss what they check (strings, errors, order).
"""
import ast, copy, json, re, subprocess, sys
from collections import defaultdict
from pathlib import Path

FLIP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
        ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}


def sites(tree, funcs):
    """(node, function qualname) pairs inside covered functions that a mutation can change."""
    out = []

    def walk(node, qual):
        for child in ast.iter_child_nodes(node):
            q = qual
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                q = f"{qual}.{child.name}" if qual else child.name
            if q in funcs and (
                    (isinstance(child, ast.Compare) and type(child.ops[0]) in FLIP)
                    or isinstance(child, ast.BoolOp)
                    or (isinstance(child, ast.UnaryOp) and isinstance(child.op, ast.Not))
                    or (isinstance(child, ast.Constant) and type(child.value) in (int, bool))
                    or (isinstance(child, ast.Return) and child.value is not None)):
                out.append((child, q))
            walk(child, q)
    walk(tree, "")
    return out


def mutate(node):
    if isinstance(node, ast.Compare):
        node.ops[0] = FLIP[type(node.ops[0])]()
    elif isinstance(node, ast.BoolOp):
        node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
    elif isinstance(node, ast.UnaryOp):
        return node.operand
    elif isinstance(node, ast.Constant):
        node.value = (not node.value) if type(node.value) is bool else node.value + 1
    elif isinstance(node, ast.Return):
        node.value = None
    return node


class Replace(ast.NodeTransformer):
    def __init__(self, target):
        self.target = target

    def generic_visit(self, node):
        super().generic_visit(node)
        return mutate(node) if getattr(node, "_mutant", False) else node


def node_id(ctx):
    """tests.test_mod.Class.test_x -> tests/test_mod.py::Class::test_x"""
    _, mod, *rest = ctx.split(".")
    return f"tests/{mod}.py::" + "::".join(rest)


def run_tests(tests):
    ids = {node_id(t): t for t in tests}
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf",
                            "--no-header", *sorted(ids)], capture_output=True, text=True, timeout=300,
                           encoding="utf-8", errors="ignore")
    except subprocess.TimeoutExpired:
        return set(tests)  # a hang fails every test that ran it
    failed = {re.sub(r"\[.*$", "", f) for f in re.findall(r"^FAILED (\S+?(?:\[[^\]]*\])?)(?: - |$)", p.stdout, re.M)}  # ids may hold spaces
    if p.returncode not in (0, 1) and not failed:
        return None  # the mutant broke collection: it says nothing about any one test
    return {ids[f] for f in failed if f in ids}


def main():
    ctx = json.load(open(sys.argv[1], encoding="utf-8"))["files"]
    kills, mutants, all_tests, broke = defaultdict(set), [], set(), []
    for src in sys.argv[2:]:
        rec = ctx.get(src) or ctx.get(src.replace("/", "\\"))
        if not rec:
            continue
        covered = defaultdict(set)  # qualname -> tests
        for qual, fn in rec.get("functions", {}).items():
            for line in fn.get("executed_lines", []):
                covered[qual] |= {c for c in rec["contexts"].get(str(line), []) if c}
        path = Path(src)
        original = path.read_bytes().decode("utf-8")  # bytes: keep CRLF so offsets match V8
        every = set().union(*covered.values())
        if run_tests(every) != set():  # null control: unmutated code must fail nothing
            sys.exit(f"null control failed for {src}: tests fail on unmutated code")
        all_tests.update(every)
        tree = ast.parse(original)
        try:
            for i, (node, qual) in enumerate(sites(tree, {q for q, t in covered.items() if t})):
                mutant_tree = copy.deepcopy(tree)
                target = sites(mutant_tree, {qual})[[n for n, q in sites(tree, {qual})].index(node)][0]
                target._mutant = True
                path.write_bytes(ast.unparse(Replace(target).visit(mutant_tree)).encode("utf-8"))
                killers = run_tests(covered[qual])
                mid = f"{src}:{node.lineno}:{type(node).__name__}:{i}"
                if killers is None:
                    broke.append(mid)
                    continue
                mutants.append({"id": mid, "killed_by": sorted(killers)})
                for t in killers:
                    kills[t].add(mid)
                print(f"{mid} killed by {len(killers)}", file=sys.stderr)
        finally:
            path.write_bytes(original.encode("utf-8"))
    # Greedy cover: keep the test that kills the most still-unkilled mutants until all are killed.
    left, keep = {m["id"] for m in mutants if m["killed_by"]}, []
    while left:
        best = max(sorted(kills), key=lambda t: len(kills[t] & left))
        keep.append(best)
        left -= kills[best]
    json.dump({"mutants": mutants, "broke_collection": broke, "survived": [m["id"] for m in mutants if not m["killed_by"]],
               "cover": keep, "not_in_cover": sorted(set(kills) - set(keep)),
               "kill_nothing": sorted(all_tests - set(kills))}, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
