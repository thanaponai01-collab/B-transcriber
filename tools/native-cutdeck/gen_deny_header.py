"""Generate tools/native-cutdeck/DenyList.h from cutdeck/deny.json (B5)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DENY_JSON = ROOT / "cutdeck" / "deny.json"
OUT_HEADER = Path(__file__).with_name("DenyList.h")


def _c_str(s: str) -> str:
    out = ['"']
    for b in s.encode("utf-8"):
        if b == ord('"'):
            out.append('\\"')
        elif b == ord("\\"):
            out.append("\\\\")
        elif b < 0x20 or b >= 0x7F:
            out.append(f"\\x{b:02x}")
        else:
            out.append(chr(b))
    out.append('"')
    return "".join(out)


def generate() -> str:
    raw = DENY_JSON.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()[:16]
    data = json.loads(raw.decode("utf-8"))

    ids: list[str] = []
    prefixes: list[str] = []
    contains: list[str] = []
    suffixes: list[str] = []

    for row in data["classes"]:
        if "native" not in row["routes"]:
            continue
        # cmd.edit.undo is receipt-gated in Python native_bridge.undo(receipt); keep it runnable by the plugin.
        ids.extend(v.lower() for v in row["ids"] if v.lower() != "cmd.edit.undo")
        prefixes.extend(v.lower() for v in row["id_prefixes"])
        contains.extend(v.lower() for v in row["id_contains"])
        suffixes.extend(v.lower() for v in row["name_suffixes"])

    # Preserve deterministic sorted unique lists
    ids = sorted(set(ids))
    prefixes = sorted(set(prefixes))
    contains = sorted(set(contains))
    suffixes = sorted(set(suffixes))

    lines = [
        "// Auto-generated from cutdeck/deny.json by gen_deny_header.py. Do not edit by hand.",
        "#pragma once",
        "#include <algorithm>",
        "#include <string>",
        "#include <unordered_set>",
        "",
        "namespace cutdeck_deny {",
        f"inline constexpr const char* kDenyJsonHash = {_c_str(digest)};",
        "",
        "inline std::string lowerAscii(std::string s) {",
        "    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) {",
        "        return (c >= 'A' && c <= 'Z') ? char(c - 'A' + 'a') : char(c);",
        "    });",
        "    return s;",
        "}",
        "",
        "inline const std::unordered_set<std::string>& denyIds() {",
        "    static const std::unordered_set<std::string> kIds = {",
        *[f"        {_c_str(v)}," for v in ids],
        "    };",
        "    return kIds;",
        "}",
        "",
        "inline bool isDenied(const std::string& commandID, const std::string& commandName) {",
        "    const std::string id = lowerAscii(commandID);",
        "    if (denyIds().count(id)) return true;",
        "    static const char* const kPrefixes[] = {",
        *[f"        {_c_str(v)}," for v in prefixes],
        "    };",
        "    for (const char* p : kPrefixes) {",
        "        if (id.rfind(p, 0) == 0) return true;",
        "    }",
        "    static const char* const kContains[] = {",
        *[f"        {_c_str(v)}," for v in contains],
        "    };",
        "    for (const char* c : kContains) {",
        "        if (id.find(c) != std::string::npos) return true;",
        "    }",
        "    const std::string name = lowerAscii(commandName);",
        "    static const char* const kSuffixes[] = {",
        *[f"        {_c_str(v)}," for v in suffixes],
        "    };",
        "    for (const char* suf : kSuffixes) {",
        "        const std::string s(suf);",
        "        if (name.size() >= s.size() && name.compare(name.size() - s.size(), s.size(), s) == 0) return true;",
        "    }",
        "    return false;",
        "}",
        "}  // namespace cutdeck_deny",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    OUT_HEADER.write_text(generate(), encoding="utf-8")
    print(f"wrote {OUT_HEADER}")
