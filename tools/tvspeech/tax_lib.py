"""Character-level error taxonomy: gold reference vs hypothesis (run A dump), both through pythainlp.util.normalize."""
import json, sys, re, collections
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
from pythainlp.util import normalize

TONE = set("\u0e48\u0e49\u0e4a\u0e4b\u0e47\u0e4c\u0e4d\u0e4e")      # tone marks + maitaikhu/thanthakhat/nikhahit...
VOW = set("\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e40\u0e41\u0e42\u0e43\u0e44\u0e24\u0e26\u0e45")
def cls(ch):
    if ch is None: return None
    if ch.isdigit(): return "numeral"
    if re.match(r"[A-Za-z]", ch): return "latin"
    if ch.isspace(): return "space"
    if ch in TONE: return "tone"
    if ch in VOW: return "vowel"
    if "\u0e01" <= ch <= "\u0e2e": return "consonant"
    return "other"
def script(ch):
    return "latin" if re.match(r"[A-Za-z]", ch) else "digit" if ch.isdigit() else "space" if ch.isspace() else "thai" if "฀" <= ch <= "๿" else "other"
def sc(a, b):
    return 0 if a == b else (1 if script(a) == script(b) else 2)
def align(r, h):
    n, m = len(r), len(h)
    D = [[0]*(m+1) for _ in range(n+1)]
    for i in range(n+1): D[i][0] = i
    for j in range(m+1): D[0][j] = j
    for i in range(1, n+1):
        ri = r[i-1]; Di = D[i]; Dp = D[i-1]
        for j in range(1, m+1):
            Di[j] = min(Dp[j-1] + sc(ri, h[j-1]), Dp[j] + 1, Di[j-1] + 1)
    ops = []; i, j = n, m
    while i or j:
        if i and j and D[i][j] == D[i-1][j-1] + sc(r[i-1], h[j-1]):
            ops.append(("eq" if r[i-1] == h[j-1] else "sub", r[i-1], h[j-1])); i -= 1; j -= 1
        elif i and D[i][j] == D[i-1][j] + 1:
            ops.append(("del", r[i-1], None)); i -= 1
        else:
            ops.append(("ins", None, h[j-1])); j -= 1
    return ops[::-1]
def bucket_ops(ops):
    out = []; k = 0
    while k < len(ops):
        t = ops[k][0]
        if t in ("del", "ins"):
            e = k
            while e < len(ops) and ops[e][0] == t: e += 1
            if e - k >= 3:
                if t == "ins" and any((o[2] or "").isdigit() for o in ops[k:e]) or any((o[1] or "").isdigit() for o in ops[k:e] if t == "del"):
                    out.append(("numeral", ops[k:e])); k = e; continue
                chars = [(o[1] or o[2]) for o in ops[k:e]]
                nonsp = [c for c in chars if not c.isspace()]
                if nonsp and sum(script(c) == "latin" for c in nonsp) * 2 >= len(nonsp):
                    out.append(("latin_term_" + ("dropped" if t == "del" else "inserted"), ops[k:e])); k = e; continue
                out.append(("deletion_run>=3" if t == "del" else "hallucination_run>=3", ops[k:e])); k = e; continue
        if t != "eq":
            _, a, b = ops[k]
            c = cls(a) if cls(a) not in (None,) else cls(b)
            if t == "sub":
                ca, cb = cls(a), cls(b)
                for pri in ("numeral", "latin", "space"):
                    if pri in (ca, cb): c = pri; break
                else:
                    c = ca
            out.append((c, [ops[k]]))
        k += 1
    return out
ORDER = ["consonant", "vowel", "tone", "numeral", "latin", "latin_term_dropped", "latin_term_inserted", "space", "other", "deletion_run>=3", "hallucination_run>=3"]
def text(tokens): return re.sub(r"\s+", " ", " ".join(t["text"] for t in tokens)).strip()   # cues joined by ONE space, whitespace collapsed
