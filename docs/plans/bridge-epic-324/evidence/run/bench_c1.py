"""C1 client vs trunk client: per-call wall time against the synthetic harness and an instant fake."""
import importlib.util, json, os, statistics, subprocess, sys, tempfile, threading, time, ctypes
from ctypes import wintypes
MAIN = "E:/Me/5.Claude/Transcriber_v2"
SIDES = {"trunk": MAIN + "/.claude/worktrees/bridge-epic-324/cutdeck/native_bridge.py",
         "c1": MAIN + "/.claude/worktrees/c1-lost/cutdeck/native_bridge.py"}
def load(name, path):
    spec = importlib.util.spec_from_file_location("nb_" + name, path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
mods = {k: load(k, v) for k, v in SIDES.items()}
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateNamedPipeW.restype = wintypes.HANDLE
for f in ("ConnectNamedPipe","ReadFile","WriteFile","FlushFileBuffers","DisconnectNamedPipe","CloseHandle"):
    getattr(k32, f).argtypes = None
H = wintypes.HANDLE
def fake_server(name, stop):
    path = "\\.\pipe\\" + name
    while not stop.is_set():
        h = k32.CreateNamedPipeW(path, 3, 0, 1, 65536, 65536, 0, None)
        h = H(h); k32.ConnectNamedPipe(h, None)
        buf = ctypes.create_string_buffer(65536); n = wintypes.DWORD()
        k32.ReadFile(h, buf, 65536, ctypes.byref(n), None)
        req = json.loads(buf.raw[:n.value].split(b"\n")[0])
        out = (json.dumps({"id": req["id"], "ok": True, "result": {}}) + "\n").encode()
        k32.WriteFile(h, out, len(out), ctypes.byref(n), None); k32.FlushFileBuffers(h)
        k32.DisconnectNamedPipe(h); k32.CloseHandle(h)
def run(side, verb, n):
    m = mods[side]; ts = []; errs = 0
    for _ in range(n):
        t = time.perf_counter()
        try: m.call(verb)
        except Exception: errs += 1
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), sorted(ts)[int(0.95 * n) - 1], errs
def bench(label, verb):
    res = {s: [] for s in SIDES}
    for rep in range(5):
        for s in (["trunk", "c1"] if rep % 2 == 0 else ["c1", "trunk"]):
            res[s].append(run(s, verb, 100))
    for s, rs in res.items():
        p50s = [r[0] for r in rs]; p95s = [r[1] for r in rs]
        print(f"{label:8} {s:5} p50 median {statistics.median(p50s):.3f} ms range {min(p50s):.3f}-{max(p50s):.3f}; p95 median {statistics.median(p95s):.3f}; errors {sum(r[2] for r in rs)}/500")
stop = threading.Event()
os.environ["CUTDECK_NATIVE_PIPE"] = "C1BenchFake"
threading.Thread(target=fake_server, args=("C1BenchFake", stop), daemon=True).start(); time.sleep(0.2)
bench("instant", "host.info")
scratch = tempfile.mkdtemp()
pipe = "CutDeckBenchHarness"
env = dict(os.environ, CUTDECK_NATIVE_PIPE=pipe)
host = subprocess.Popen([MAIN + "/output/native-cutdeck/CutDeckBridgeHarness.exe", "serve", MAIN + "/output/native-cutdeck/CutDeckBridge.acsrf", scratch, "300"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
os.environ["CUTDECK_NATIVE_PIPE"] = pipe
time.sleep(2)
bench("harness", "host.info")
host.stdin.close(); host.wait(10)
