"""Trunk baselines for the issue-324 guardrail gates. Run from the repo root:
python docs/plans/bridge-epic-324/evidence/guardrail_baselines.py
Gate 1: routed native ids without a per-id LIVE native proof (ledger `proof` plus a `native` route).
Gate 2: ids in MUST_DENY (a regex written for this plan) or matched by the ledger's own refusal rules that v0.1 neverRun lets through.
The gap probe of 2026-12-03 gave 60 of the 62 a SAME-AS-MENU verdict (no foreground check); that is
recorded in output/, which is gitignored, so it does not count as a proof here."""
import json, pathlib, re, sys
HERE = pathlib.Path(__file__).parent
sys.path.insert(0, ".")
from cutdeck import native_routes as nr
cmds = json.load(open("docs/research/premiere-coverage-ledger.json", encoding="utf-8"))["commands"]
ok = [i for i in nr.PROVEN if (cmds.get(i) or {}).get("proof") and "native" in (cmds.get(i) or {}).get("routes", {})]
print(f"gate 1: {len(nr.PROVEN)} routed ids, {len(ok)} with a proof record and a native route -> {len(nr.PROVEN) - len(ok)} fail")
table = json.load(open(HERE / "command-table-27.0.0.88.json", encoding="utf-8"))["commands"]
WORDS = ["exit", "quit", "close", "open", "new", "import", "export", "save as", "saveas", "save a copy", "saveacopy", "revert", "help"]
def has(t, w): return re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", t) is not None
def never_run(i, n):  # port of CutDeckBridge.cpp neverRun (v0.1)
    i, n = i.lower(), n.lower()
    return n.endswith("...") or n.endswith("\u2026") or any(has(i, w) or has(n, w) for w in WORDS)
MUST_DENY = re.compile(r"(^cmd\.file\.save|saveallprojects|wingtip\.saveproject|closeproject|^cmd\.history\.|^cmd\.edit\.(undo|redo)$|^cmd\.sequence\.preview|renderandreplace|^cmd\.track\.(bidirectional|forward|backward)|generatecaptions|transcribeasset|24genextend|25rangeselection|18smartselection|mask\.or\.selection|autotone|^cmd\.edit\.preferences\.|managepresets|settingsviewer|removeunused|consolidateduplicates|workspace\.delete|deletevideopreviews|deleteworkareavideopreviews|aeify)")
sys.path.insert(0, "tools/premiere")
import ledger  # the ledger's own refusal rules (AI/credit and user rules)
LEDGER_RULES = [getattr(ledger, n) for n in dir(ledger) if n.endswith("_RULE") or n.startswith("USER_RULE")]
LEDGER_RULES = [r for r in LEDGER_RULES if hasattr(r, "search")]
def must_deny(c):
    return MUST_DENY.search(c["id"]) or any(r.search(c["id"]) for r in LEDGER_RULES)
must = [c for c in table if must_deny(c)]
print(f"must-deny = plan regex ({sum(bool(MUST_DENY.search(c['id'])) for c in table)}) union ledger rules {[n for n in dir(ledger) if n.endswith('_RULE') or n.startswith('USER_RULE')]}")
leak = [c for c in must if not never_run(c["id"], c["name"])]
print(f"gate 2: {len(must)} must-deny ids in the {len(table)}-row 27.0 table, {len(leak)} pass v0.1 neverRun")
for c in leak: print("  leak:", c["context"], c["id"], "|", c["name"])
