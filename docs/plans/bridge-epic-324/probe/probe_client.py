"""Throwaway client for the issue-324 probe plugin. Usage: python probe_client.py <verb> [json-args] [timeout_ms]."""
import ctypes, json, os, sys, time, uuid

PIPE = "\\\\.\\pipe\\" +os.environ.get("CUTDECK_PROBE_PIPE", "CutDeckNativeProbe")


def call(verb, args=None, timeout_ms=5000):
    k = ctypes.windll.kernel32
    k.WaitNamedPipeW(PIPE, timeout_ms)
    with open(PIPE, "r+b", buffering=0) as f:
        req = {"id": uuid.uuid4().hex[:8], "verb": verb, "timeout_ms": timeout_ms}
        if args:
            req["args"] = args
        t0 = time.perf_counter()
        f.write((json.dumps(req) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            buf += f.read(1)
        return json.loads(buf), (time.perf_counter() - t0) * 1000


def batch(lines, stop_on_error=False, timeout_ms=10000):
    ops = "\n".join(json.dumps({"id": str(i), "verb": v, **({"args": a} if a else {})}) for i, (v, a) in enumerate(lines))
    return call("batch", {"ops": ops, "stop_on_error": stop_on_error}, timeout_ms)


if __name__ == "__main__":
    verb = sys.argv[1]
    args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else None
    reply, ms = call(verb, args, int(sys.argv[3]) if len(sys.argv) > 3 else 5000)
    print(json.dumps({"round_trip_ms": round(ms, 2), **reply}, ensure_ascii=False))
