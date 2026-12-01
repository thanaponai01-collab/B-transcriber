"""How many lookups an agent strings together before it calls a command (transcripts since --since)."""
import glob, json, os, re, statistics, sys
from collections import Counter
from datetime import datetime
sys.path.insert(0, os.path.dirname(__file__))
import reach_cost as rc

TABLE = re.compile(r"driver_commands.py|cutdeck.commands.[a-z]+.py|PREMIERE_CONTROL_MAP|PREMIERE_FACTS|pp.py help")
WRITE = re.compile(r"sed -i|write_text|git (add|commit)|cat >")
since = datetime.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else "2026-11-25").timestamp()
runs = []
for t in glob.glob(str(rc.PROJECTS / "*.jsonl")):
    if os.path.getmtime(t) < since:
        continue
    run = [0, 0, 0.0]
    for name, data, s, e, text, gap in rc.tool_calls(rc.Path(t)):
        blob = json.dumps(data, ensure_ascii=False)
        use = name == "Bash" and any(p.search(blob) for p in rc.IDIOMS.values()) and "pp.py help" not in blob
        look = name in ("Bash", "Read", "Grep") and TABLE.search(blob) and not WRITE.search(blob) and not use
        if look:
            run[0] += 1; run[1] += len(text); run[2] += min(gap or 0, 120) + (e - s)
        elif use and run[0]:
            runs.append(run); run = [0, 0, 0.0]
lengths = [r[0] for r in runs]
print(f"{len(runs)} lookup runs that end in a command call; lookups per run median {statistics.median(lengths)}, "
      f"mean {statistics.mean(lengths):.2f}; chars per run median {statistics.median(r[1] for r in runs)}; "
      f"seconds per run median {statistics.median(r[2] for r in runs):.1f}, total {sum(r[2] for r in runs):.0f}")
print(sorted(Counter(lengths).items()))

# Replay: would one `pp.py help <first search words>` have named the command the run ended in?
if "--replay" in sys.argv:
    import inspect
    sys.path.insert(0, str(rc.Path(__file__).resolve().parent.parent))
    import pp
    from cutdeck.driver_commands import COMMANDS
    kind = lambda t: t.__name__ if isinstance(t, type) else str(t)
    table = {n: {"params": [[p[0], kind(p[1]), *p[2:]] for p in c.params], "doc": inspect.cleandoc(c.doc),
                 "hint": c.hint} for n, c in COMMANDS.items()}
    STOP = {"grep", "head", "tail", "sed", "cat", "docs", "cutdeck", "driver", "commands", "premiere", "control",
            "map", "facts", "command", "the", "and", "def", "args", "get", "python", "true", "false", "none"}
    cases, hits = 0, 0
    for t in glob.glob(str(rc.PROJECTS / "*.jsonl")):
        if os.path.getmtime(t) < since:
            continue
        first = None
        for name, data, s, e, text, gap in rc.tool_calls(rc.Path(t)):
            blob = json.dumps(data, ensure_ascii=False)
            use = name == "Bash" and any(p.search(blob) for p in rc.IDIOMS.values())
            look = name in ("Bash", "Read", "Grep") and TABLE.search(blob) and not WRITE.search(blob) and not use
            if look and first is None:
                pattern = data.get("pattern") or " ".join(re.findall(r"grep[^|;&]*?['\"]([^'\"]+)['\"]", data.get("command", "")))
                words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z]{2,}", pattern.replace("_", " "))
                         if w.lower() not in STOP]
                first = words or []
            elif use and first is not None:
                called = re.findall(r"['\"]command['\"]\s*:\s*['\"](\w+)|premiere\(\s*['\"](\w+)|call (\w+)|premiere_cli (\w+)", blob)
                names = {x for m in called for x in m if x in table}
                if first and names:
                    cases += 1
                    out = pp.search(first[:4], table)
                    hit = any(n in out for n in names)
                    hits += hit
                    if "-v" in sys.argv:
                        print("HIT " if hit else "MISS", first[:4], sorted(names))
                first = None
    print(f"replay: one help call names the command in {hits} of {cases} real runs")
