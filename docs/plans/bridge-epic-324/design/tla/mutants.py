# Writes mut/*.tla: each undoes one fix in the Fixed = TRUE design, to show its rule can fail.
import pathlib
here = pathlib.Path(__file__).parent
(here / "mut").mkdir(exist_ok=True)
ring = {
    "NoDropReport": ("DropOwed == IF Fixed /\ ring", "DropOwed == IF FALSE /\ ring"),
    "LockAcrossWrite": ("senderHolds' = ~Fixed ", "senderHolds' = TRUE "),
    "FreeWithRefs": ('shut = "returned" /\ (Fixed => refs = 0)', 'shut = "returned"'),
    "OtherThreadAccepts": ("    /\ Fixed => listening\n", ""),
}
job = {
    "NoDeadlineAgain": ("              IF Fixed\n", "              IF FALSE\n"),
    "FreeWithRefs": ('shut = "returned" /\ (Fixed => refs = 0)', 'shut = "returned"'),
    "NoCas": ('    /\ IF job = "Pending"\n         THEN /\ job\' = "Running"',
              '    /\ IF job \in {"Pending", "Expired"}\n         THEN /\ job\' = "Running"'),
}
for spec, cfg, prefix, muts in [("EventRing", "ring-fixed.cfg", "R", ring), ("CommandJob", "job-fixed-overlap.cfg", "J", job)]:
    src = (here / f"{spec}.tla").read_text(encoding="utf-8")
    for name, (a, b) in muts.items():
        assert src.count(a) == 1, name
        mod = f"{prefix}{name}"
        (here / "mut" / f"{mod}.tla").write_text(src.replace(a, b).replace(f"MODULE {spec} ", f"MODULE {mod} "), encoding="utf-8")
        (here / "mut" / f"{mod}.cfg").write_text((here / cfg).read_text(), encoding="utf-8")
