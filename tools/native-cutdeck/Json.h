// The bridge's wire format: one flat JSON request per line in, one JSON reply per line out.
// Numbers go through to_chars/from_chars because Premiere owns the process locale.
#pragma once
#include <charconv>
#include <cmath>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

namespace json {

using Arg = std::variant<std::string, int64_t, double, bool>;
using Args = std::map<std::string, Arg>;

struct Op {
    std::string verb;
    Args args;
};

struct Request {
    std::string id, verb;
    Args args;
    std::vector<Op> ops;
    std::optional<int64_t> timeoutMs;
};

inline std::string quote(std::string_view value) {
    static const char* hex = "0123456789abcdef";
    std::string out = "\"";
    for (unsigned char c : value) {
        if (c == '"' || c == '\\') { out += '\\'; out += char(c); }
        else if (c < 0x20) { out += "\\u00"; out += hex[c >> 4]; out += hex[c & 15]; }
        else out += char(c);
    }
    return out + '"';
}

inline std::string number(int64_t value) { return std::to_string(value); }

inline std::string number(double value) {
    if (!std::isfinite(value)) return "null";
    char buffer[32];
    auto end = std::to_chars(buffer, buffer + sizeof buffer, value).ptr;
    return std::string(buffer, end);
}

class Object {
    std::string text = "{";
    Object& key(const char* name) {
        if (text.size() > 1) text += ',';
        text += quote(name);
        text += ':';
        return *this;
    }
public:
    Object& str(const char* name, std::string_view value) { key(name).text += quote(value); return *this; }
    Object& integer(const char* name, int64_t value) { key(name).text += number(value); return *this; }
    Object& real(const char* name, double value) { key(name).text += number(value); return *this; }
    Object& boolean(const char* name, bool value) { key(name).text += value ? "true" : "false"; return *this; }
    Object& null(const char* name) { key(name).text += "null"; return *this; }
    Object& raw(const char* name, const std::string& json) { key(name).text += json; return *this; }
    std::string done() const { return text + '}'; }
};

inline std::string array(const std::vector<std::string>& items) {
    std::string out = "[";
    for (size_t i = 0; i < items.size(); ++i) { if (i) out += ','; out += items[i]; }
    return out + ']';
}

// Parses exactly {"id":str,"verb":str,"args":{name: scalar...},"timeout_ms":int}. Anything else is
// refused: nested values, null, unknown or repeated keys, trailing bytes.
class Parser {
    std::string_view s;
    size_t i = 0;
    std::string error;

    bool fail(std::string message) { if (error.empty()) error = std::move(message); return false; }
    void space() { while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n')) ++i; }
    bool eat(char c) { space(); if (i < s.size() && s[i] == c) { ++i; return true; } return false; }
    bool expect(char c) { return eat(c) || fail(std::string("expected '") + c + "'"); }

    static void utf8(uint32_t cp, std::string& out) {
        if (cp < 0x80) out += char(cp);
        else if (cp < 0x800) { out += char(0xC0 | cp >> 6); out += char(0x80 | (cp & 0x3F)); }
        else if (cp < 0x10000) { out += char(0xE0 | cp >> 12); out += char(0x80 | (cp >> 6 & 0x3F)); out += char(0x80 | (cp & 0x3F)); }
        else { out += char(0xF0 | cp >> 18); out += char(0x80 | (cp >> 12 & 0x3F)); out += char(0x80 | (cp >> 6 & 0x3F)); out += char(0x80 | (cp & 0x3F)); }
    }
    bool hex4(uint32_t& out) {
        if (i + 4 > s.size()) return fail("short \\u escape");
        auto r = std::from_chars(s.data() + i, s.data() + i + 4, out, 16);
        if (r.ptr != s.data() + i + 4) return fail("bad \\u escape");
        i += 4;
        return true;
    }
    bool string(std::string& out) {
        if (!expect('"')) return false;
        while (i < s.size()) {
            unsigned char c = static_cast<unsigned char>(s[i++]);
            if (c == '"') return true;
            if (c < 0x20) return fail("control character in string");
            if (c != '\\') { out += char(c); continue; }
            if (i >= s.size()) break;
            switch (s[i++]) {
                case '"': out += '"'; break;
                case '\\': out += '\\'; break;
                case '/': out += '/'; break;
                case 'b': out += '\b'; break;
                case 'f': out += '\f'; break;
                case 'n': out += '\n'; break;
                case 'r': out += '\r'; break;
                case 't': out += '\t'; break;
                case 'u': {
                    uint32_t cp = 0;
                    if (!hex4(cp)) return false;
                    if (cp >= 0xD800 && cp < 0xDC00) {
                        uint32_t low = 0;
                        if (s.substr(i, 2) != "\\u") return fail("lone surrogate");
                        i += 2;
                        if (!hex4(low) || low < 0xDC00 || low > 0xDFFF) return fail("lone surrogate");
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (low - 0xDC00);
                    } else if (cp >= 0xDC00 && cp < 0xE000) return fail("lone surrogate");
                    utf8(cp, out);
                    break;
                }
                default: return fail("bad escape");
            }
        }
        return fail("unterminated string");
    }
    bool scalar(Arg& out) {
        space();
        if (i >= s.size()) return fail("missing value");
        const char c = s[i];
        if (c == '"') { std::string text; if (!string(text)) return false; out = std::move(text); return true; }
        if (s.substr(i, 4) == "true") { i += 4; out = true; return true; }
        if (s.substr(i, 5) == "false") { i += 5; out = false; return true; }
        if (c == '-' || (c >= '0' && c <= '9')) return numberValue(out);
        return fail("values must be strings, numbers or booleans");
    }
    bool numberValue(Arg& out) {
        const size_t start = i;
        if (s[i] == '-') ++i;
        if (i >= s.size() || s[i] < '0' || s[i] > '9') return fail("bad number");
        if (s[i] == '0') ++i; else while (i < s.size() && s[i] >= '0' && s[i] <= '9') ++i;
        bool integral = true;
        if (i < s.size() && s[i] == '.') {
            integral = false; ++i;
            if (i >= s.size() || s[i] < '0' || s[i] > '9') return fail("bad number");
            while (i < s.size() && s[i] >= '0' && s[i] <= '9') ++i;
        }
        if (i < s.size() && (s[i] == 'e' || s[i] == 'E')) {
            integral = false; ++i;
            if (i < s.size() && (s[i] == '+' || s[i] == '-')) ++i;
            if (i >= s.size() || s[i] < '0' || s[i] > '9') return fail("bad number");
            while (i < s.size() && s[i] >= '0' && s[i] <= '9') ++i;
        }
        const char* first = s.data() + start;
        const char* last = s.data() + i;
        if (integral) {
            int64_t value = 0;
            auto r = std::from_chars(first, last, value);
            if (r.ec != std::errc() || r.ptr != last) return fail("integer out of range");
            out = value;
        } else {
            double value = 0;
            auto r = std::from_chars(first, last, value);
            if (r.ec != std::errc() || r.ptr != last || !std::isfinite(value)) return fail("number out of range");
            out = value;
        }
        return true;
    }
    bool args(Args& out) {
        if (!expect('{')) return false;
        if (eat('}')) return true;
        do {
            std::string name;
            Arg value;
            if (!string(name) || !expect(':') || !scalar(value)) return false;
            if (!out.emplace(std::move(name), std::move(value)).second) return fail("repeated argument");
        } while (eat(','));
        return expect('}');
    }

    bool opList(std::vector<Op>& out) {
        if (!expect('[')) return false;
        if (eat(']')) return true;
        do {
            if (out.size() >= 64) return fail("batch accepts at most 64 ops");
            Op op;
            bool seenVerb = false, seenArgs = false;
            if (!expect('{')) return false;
            if (!eat('}')) {
                do {
                    std::string name;
                    if (!string(name) || !expect(':')) return false;
                    bool* seen = name == "verb" ? &seenVerb : name == "args" ? &seenArgs : nullptr;
                    if (!seen) return fail("unknown op key " + name);
                    if (*seen) return fail("repeated op key " + name);
                    *seen = true;
                    if (name == "args") { if (!args(op.args)) return false; continue; }
                    if (!string(op.verb)) return false;
                } while (eat(','));
                if (!expect('}')) return false;
            }
            if (!seenVerb) return fail("each batch op requires verb");
            out.push_back(std::move(op));
        } while (eat(','));
        return expect(']');
    }

public:
    explicit Parser(std::string_view text) : s(text) {}
    const std::string& message() const { return error; }

    bool request(Request& out) {
        bool seenId = false, seenVerb = false, seenArgs = false, seenOps = false, seenTimeout = false;
        if (!expect('{')) return false;
        if (!eat('}')) {
            do {
                std::string name;
                if (!string(name) || !expect(':')) return false;
                bool* seen = name == "id" ? &seenId : name == "verb" ? &seenVerb : name == "args" ? &seenArgs
                    : name == "ops" ? &seenOps : name == "timeout_ms" ? &seenTimeout : nullptr;
                if (!seen) return fail("unknown key " + name);
                if (*seen) return fail("repeated key " + name);
                *seen = true;
                if (name == "args") { if (!args(out.args)) return false; continue; }
                if (name == "ops") { if (!opList(out.ops)) return false; continue; }
                Arg value;
                if (!scalar(value)) return false;
                if (name == "timeout_ms") {
                    if (!std::holds_alternative<int64_t>(value)) return fail("timeout_ms must be an integer");
                    out.timeoutMs = std::get<int64_t>(value);
                } else {
                    if (!std::holds_alternative<std::string>(value)) return fail(name + " must be a string");
                    (name == "id" ? out.id : out.verb) = std::get<std::string>(value);
                }
            } while (eat(','));
            if (!expect('}')) return false;
        }
        space();
        if (i != s.size()) return fail("trailing bytes after the request");
        if (!seenId || !seenVerb) return fail("id and verb are required");
        return true;
    }
};

}  // namespace json
