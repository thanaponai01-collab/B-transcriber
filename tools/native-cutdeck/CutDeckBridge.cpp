// CutDeck Bridge: a Premiere Control Surface plugin that serves the host's command, mixer, Lumetri,
// transport and marker suites as JSON lines over a local named pipe. See README.md.
// SDK declarations come from Premiere Pro 27.0 C++ SDK/Examples/Headers; SDK files are not redistributed.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <Windows.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include <adobesdk/AdobesdkStringSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostCommandSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostLumetriSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostMarkerSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostMixerSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostTransportSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceCommandSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceLumetriSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceMarkerSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceMixerSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfacePluginSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceTransportSuite.h>
#include "Json.h"

namespace {
const char* const kPluginID = "CutDeck.Bridge";
const char* const kDisplayName = "CutDeck Bridge";
const char* const kVersion = "0.1.1";
constexpr int64_t kDefaultTimeoutMs = 2000;
constexpr auto kFence = std::chrono::milliseconds(1000);  // the longest stop() waits for ticks in flight
constexpr int64_t kMaxTimeoutMs = 30000;
constexpr size_t kMaxLine = 64 * 1024;
constexpr int64_t kDefaultPage = 200;
constexpr int64_t kMaxPage = 500;
constexpr uint32_t kMaxNameLength = 256;

SPBasicSuite* basic = nullptr;
SPSuitesSuite* suites = nullptr;
SPSuiteListRef suiteList = nullptr;
ADOBESDK_StringSuite1* strings = nullptr;
std::string pipePath;
// The most Update calls seen inside one bridge at once since the plugin loaded (host.info).
std::atomic<int> maxConcurrentTicks{0};
// Set when stop() gave up waiting for a tick: a verb may still be inside the host, so no host suite
// and no string suite is released again until the DLL unloads.
std::atomic<bool> fenceExpired{false};
// Set while a tick runs queued verbs, so at most one verb is inside the host at a time. Process-wide:
// a stopped bridge's verb may outlive its fence while the next bridge serves.
std::atomic<bool> verbInHost{false};

std::mutex traceMutex;
void trace(const char* stage, long error = 0) noexcept {
    try {
        wchar_t temp[MAX_PATH + 1]{};
        const DWORD length = GetTempPathW(MAX_PATH + 1, temp);
        if (!length || length > MAX_PATH) return;
        const auto directory = std::filesystem::path(temp) / L"CutDeckBridge";
        std::lock_guard<std::mutex> lock(traceMutex);
        std::filesystem::create_directories(directory);
        std::ofstream log(directory / (L"lifecycle-" + std::to_wstring(GetCurrentProcessId()) + L".jsonl"), std::ios::binary | std::ios::app);
        log << "{\"stage\":\"" << stage << "\",\"error\":" << error << "}\n";
    } catch (...) { }
}

template<class T> SPErr acquire(const char* name, int version, T** out) {
    const void* acquired = nullptr;
    const SPErr error = basic->AcquireSuite(name, version, &acquired);
    *out = error == kSPNoError ? const_cast<T*>(static_cast<const T*>(acquired)) : nullptr;
    return error;
}

SPErr makeString(const char* text, ADOBESDK_String* out) {
    return strings->AllocateFromUTF8(reinterpret_cast<const ADOBESDK_UTF8Char*>(text), out);
}

// Every refusal a verb can give. `sdk` carries the host's SPErr when the host refused.
struct Failure {
    std::string code, message;
    std::optional<SPErr> sdk;
};
[[noreturn]] void refuse(const char* code, std::string message) { throw Failure{code, std::move(message), std::nullopt}; }
void must(SPErr error, const char* function) {
    if (error != kSPNoError) throw Failure{"sdk_error", std::string(function) + " failed", error};
}

// A string the host never filled stays all zero. The live host has only been seen disposing filled ones.
void dispose(ADOBESDK_String& value) {
    if (value.opaque[0] || value.opaque[1]) strings->DisposeString(&value);
}

struct HostString {
    ADOBESDK_String value{};
    HostString() = default;
    HostString(const HostString&) = delete;
    HostString& operator=(const HostString&) = delete;
    ~HostString() { dispose(value); }
    std::string utf8() const {
        uint32_t size = 256;
        std::vector<ADOBESDK_UTF8Char> buffer(size);
        SPErr error = strings->CopyToUTF8String(&value, buffer.data(), &size);
        if (error == kADOBESDK_Error_StringBufferTooSmall) {
            buffer.resize(size);
            error = strings->CopyToUTF8String(&value, buffer.data(), &size);
        }
        must(error, "CopyToUTF8String");
        return reinterpret_cast<const char*>(buffer.data());
    }
};

struct SdkString {
    ADOBESDK_String value{};
    explicit SdkString(const std::string& text) { must(makeString(text.c_str(), &value), "AllocateFromUTF8"); }
    SdkString(const SdkString&) = delete;
    SdkString& operator=(const SdkString&) = delete;
    ~SdkString() { dispose(value); }
};

// The host suites and refs one connection holds. A family whose suite or ref failed stays null,
// and its verbs answer `unavailable`.
struct Host {
    ADOBESDK_ControlSurfaceHostRef ref = nullptr;
    ADOBESDK_ControlSurfaceHostSuite3* suite = nullptr;
    int version = 0;
    ADOBESDK_ControlSurfaceHostCommandSuite1* command = nullptr;
    ADOBESDK_ControlSurfaceHostCommandRef commandRef = nullptr;
    ADOBESDK_ControlSurfaceHostMixerSuite1* mixer = nullptr;
    ADOBESDK_ControlSurfaceHostMixerRef mixerRef = nullptr;
    ADOBESDK_ControlSurfaceHostLumetriSuite1* lumetri = nullptr;
    ADOBESDK_ControlSurfaceHostLumetriRef lumetriRef = nullptr;
    ADOBESDK_ControlSurfaceHostTransportSuite1* transport = nullptr;
    ADOBESDK_ControlSurfaceHostTransportRef transportRef = nullptr;
    ADOBESDK_ControlSurfaceHostMarkerSuite1* marker = nullptr;
    ADOBESDK_ControlSurfaceHostMarkerRef markerRef = nullptr;

    template<class Suite, class Ref>
    void family(const char* name, const char* stage, Suite*& out, Ref& outRef, SPErr (*getRef)(ADOBESDK_ControlSurfaceHostRef, Ref*)) {
        SPErr error = getRef ? ::acquire(name, 1, &out) : kSPUnimplementedError;
        if (error == kSPNoError) error = getRef(ref, &outRef);
        trace(stage, error);
        if (error == kSPNoError) return;
        if (out) basic->ReleaseSuite(name, 1);
        out = nullptr;
        outRef = nullptr;
    }

    SPErr attach(ADOBESDK_ControlSurfaceHostRef hostRef) {
        ref = hostRef;
        SPErr error = kSPCantAcquirePluginError;
        // GetLumetriRef is new in HostSuite 2 and GetAppMode in 3; take the newest the host offers.
        for (version = kADOBESDK_ControlSurfaceHostSuite_Version3; version >= 1; --version)
            if ((error = ::acquire(kADOBESDK_ControlSurfaceHostSuite, version, &suite)) == kSPNoError) break;
        trace("acquire_host_suite", error == kSPNoError ? version : error);
        if (error != kSPNoError) { version = 0; return error; }
        family(kADOBESDK_ControlSurfaceHostCommandSuite, "command_ref", command, commandRef, suite->GetCommandRef);
        family(kADOBESDK_ControlSurfaceHostMixerSuite, "mixer_ref", mixer, mixerRef, suite->GetMixerRef);
        family(kADOBESDK_ControlSurfaceHostLumetriSuite, "lumetri_ref", lumetri, lumetriRef, version >= 2 ? suite->GetLumetriRef : nullptr);
        family(kADOBESDK_ControlSurfaceHostTransportSuite, "transport_ref", transport, transportRef, suite->GetTransportRef);
        family(kADOBESDK_ControlSurfaceHostMarkerSuite, "marker_ref", marker, markerRef, suite->GetMarkerRef);
        return kSPNoError;
    }

    void release() {
        if (command) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostCommandSuite, 1);
        if (mixer) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMixerSuite, 1);
        if (lumetri) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostLumetriSuite, 1);
        if (transport) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostTransportSuite, 1);
        if (marker) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMarkerSuite, 1);
        if (suite) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostSuite, version);
        *this = Host{};
    }
};

template<class Suite> Suite* need(Suite* suite, const char* family) {
    if (!suite) refuse("unavailable", std::string("the host ") + family + " suite was not acquired");
    return suite;
}

template<class T> std::optional<T> arg(const json::Args& args, const char* name) {
    const auto found = args.find(name);
    if (found == args.end()) return std::nullopt;
    if constexpr (std::is_same_v<T, double>)
        if (const auto* integer = std::get_if<int64_t>(&found->second)) return double(*integer);
    if (const auto* value = std::get_if<T>(&found->second)) return *value;
    refuse("bad_request", std::string("argument ") + name + " has the wrong type");
}
template<class T> T required(const json::Args& args, const char* name) {
    const auto value = arg<T>(args, name);
    if (!value) refuse("bad_request", std::string("argument ") + name + " is required");
    return *value;
}
uint32_t u32(int64_t value, const char* name) {
    if (value < 0 || value > int64_t(UINT32_MAX)) refuse("bad_request", std::string("argument ") + name + " is out of range");
    return uint32_t(value);
}
const char* only(const json::Args& args, std::initializer_list<const char*> names) {
    std::string list;
    const char* found = nullptr;
    int count = 0;
    for (const char* name : names) {
        list += (list.empty() ? "" : ", ") + std::string(name);
        if (args.count(name)) { found = name; ++count; }
    }
    if (count != 1) refuse("bad_request", "pass exactly one of " + list);
    return found;
}
void unused(const json::Args& args, std::initializer_list<const char*> names, const char* with) {
    for (const char* name : names)
        if (args.count(name)) refuse("bad_request", std::string("argument ") + name + " does not apply to " + with);
}

std::string lower(std::string text) {
    std::transform(text.begin(), text.end(), text.begin(), [](char c) { return c >= 'A' && c <= 'Z' ? char(c - 'A' + 'a') : c; });
    return text;
}
bool hasWord(const std::string& text, const std::string& word) {
    const auto alnum = [](char c) { return (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'); };
    for (size_t at = text.find(word); at != std::string::npos; at = text.find(word, at + 1)) {
        const size_t end = at + word.size();
        if ((at == 0 || !alnum(text[at - 1])) && (end == text.size() || !alnum(text[end]))) return true;
    }
    return false;
}
// cutdeck/menu.py never runs dialog items or quit/close/open/new/import/export/save-as/revert/help
// items: a modal dialog opened on the host tick can hang Premiere. The command table has no menu
// path, so this matches whole words in both the command ID and its name, and errs wide.
bool neverRun(const std::string& commandID, const std::string& commandName) {
    static const char* const kWords[] = {"exit", "quit", "close", "open", "new", "import", "export",
        "save as", "saveas", "save a copy", "saveacopy", "revert", "help"};
    const std::string id = lower(commandID), name = lower(commandName);
    const auto endsWith = [&](const char* suffix) { const std::string s(suffix); return name.size() >= s.size() && name.compare(name.size() - s.size(), s.size(), s) == 0; };
    if (endsWith("...") || endsWith("\xE2\x80\xA6")) return true;
    for (const char* word : kWords) if (hasWord(id, word) || hasWord(name, word)) return true;
    return false;
}

struct CommandRow { std::string context, contextName, command, name; };
SPErr readCommand(const Host& host, uint32_t index, CommandRow& row) {
    HostString context, contextName, command, name;
    const SPErr error = host.command->GetCommand(host.commandRef, index, &context.value, &contextName.value, &command.value, &name.value);
    if (error == kSPNoError) row = {context.utf8(), contextName.utf8(), command.utf8(), name.utf8()};
    return error;
}

std::string hostInfo(Host& host, const json::Args&) {
    json::Object families;
    families.boolean("command", host.command != nullptr).boolean("mixer", host.mixer != nullptr)
        .boolean("lumetri", host.lumetri != nullptr).boolean("transport", host.transport != nullptr)
        .boolean("marker", host.marker != nullptr);
    json::Object out;
    out.str("plugin", kDisplayName).str("version", kVersion).str("pipe", pipePath).integer("hostSuiteVersion", host.version);
    if (host.version >= 3) {
        uint32_t mode = 0;
        must(host.suite->GetAppMode(host.ref, &mode), "GetAppMode");
        out.integer("appMode", mode);
    } else out.null("appMode");
    out.integer("maxConcurrentTicks", maxConcurrentTicks);
    return out.raw("suites", families.done()).done();
}

std::string commandList(Host& host, const json::Args& args) {
    const auto* suite = need(host.command, "command");
    const uint32_t offset = u32(arg<int64_t>(args, "offset").value_or(0), "offset");
    const int64_t limit = arg<int64_t>(args, "limit").value_or(kDefaultPage);
    if (limit < 1 || limit > kMaxPage) refuse("bad_request", "limit must be 1 to " + std::to_string(kMaxPage));
    uint32_t total = 0;
    must(suite->GetCommandCount(host.commandRef, &total), "GetCommandCount");
    std::vector<std::string> rows;
    for (uint64_t index = offset; index < total && index < uint64_t(offset) + uint64_t(limit); ++index) {
        CommandRow row;
        const SPErr error = readCommand(host, uint32_t(index), row);
        json::Object item;
        item.integer("index", int64_t(index));
        if (error != kSPNoError) item.integer("sdk", error);
        else item.str("contextID", row.context).str("contextName", row.contextName).str("commandID", row.command).str("commandName", row.name);
        rows.push_back(item.done());
    }
    return json::Object().integer("total", total).integer("offset", offset).raw("commands", json::array(rows)).done();
}

// ExecuteCommand follows panel focus and returns 0 even when nothing happened (PREMIERE_FACTS),
// so the reply says "dispatched", never "done".
std::string commandRun(Host& host, const json::Args& args) {
    const auto* suite = need(host.command, "command");
    const auto context = required<std::string>(args, "context"), command = required<std::string>(args, "command");
    uint32_t total = 0;
    must(suite->GetCommandCount(host.commandRef, &total), "GetCommandCount");
    std::optional<CommandRow> match;
    for (uint32_t index = 0; index < total && !match; ++index) {
        CommandRow row;
        if (readCommand(host, index, row) == kSPNoError && row.context == context && row.command == command) match = row;
    }
    if (!match) refuse("not_found", "no command " + command + " in context " + context);
    if (neverRun(match->command, match->name)) refuse("denied", match->name + " is never run: it may quit, close, open, import, export, save or show a dialog");
    SdkString contextString(context), commandString(command);
    must(suite->ExecuteCommand(host.commandRef, &contextString.value, &commandString.value), "ExecuteCommand");
    return json::Object().str("status", "dispatched").str("context", context).str("command", command).str("commandName", match->name).done();
}

struct ChannelState { const char* name; uint32_t index; uint32_t flag; };
const ChannelState kChannelStates[] = {
    {"mute", kADOBESDK_ControlSurfaceChannelStateIndex_Mute, kADOBESDK_ControlSurfaceChannelFlag_HasMute},
    {"solo", kADOBESDK_ControlSurfaceChannelStateIndex_Solo, kADOBESDK_ControlSurfaceChannelFlag_HasSolo},
    {"record", kADOBESDK_ControlSurfaceChannelStateIndex_Record, kADOBESDK_ControlSurfaceChannelFlag_HasRecord},
};

std::string channelName(const Host& host, ADOBESDK_ControlSurfaceChannelID id) {
    HostString name;
    must(host.mixer->GetChannelName(host.mixerRef, id, kMaxNameLength, &name.value), "GetChannelName");
    return name.utf8();
}

std::string mixerList(Host& host, const json::Args&) {
    const auto* suite = need(host.mixer, "mixer");
    ADOBESDK_Boolean clipMode = kAdobesdk_False;
    uint32_t count = 0;
    ADOBESDK_ControlSurfaceChannelID master = 0, selected = 0;
    must(suite->GetClipMixerMode(host.mixerRef, &clipMode), "GetClipMixerMode");
    must(suite->GetChannelCount(host.mixerRef, &count), "GetChannelCount");
    must(suite->GetMasterChannelID(host.mixerRef, &master), "GetMasterChannelID");
    must(suite->GetSelectedChannelID(host.mixerRef, &selected), "GetSelectedChannelID");
    std::vector<std::string> channels;
    for (uint32_t index = 0; index < count; ++index) {
        ADOBESDK_ControlSurfaceChannelID id = 0;
        uint32_t flags = 0;
        must(suite->GetChannelIDForIndex(host.mixerRef, index, &id), "GetChannelIDForIndex");
        must(suite->GetChannelFlags(host.mixerRef, id, &flags), "GetChannelFlags");
        channels.push_back(json::Object().integer("index", index).integer("id", id).str("name", channelName(host, id)).integer("flags", flags).done());
    }
    return json::Object().boolean("clipMixerMode", clipMode).integer("master", master).integer("selected", selected)
        .raw("channels", json::array(channels)).done();
}

std::string mixerGet(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    uint32_t flags = 0;
    float fader = 0;
    must(suite->GetChannelFlags(host.mixerRef, id, &flags), "GetChannelFlags");
    must(suite->GetChannelFaderValue(host.mixerRef, id, &fader), "GetChannelFaderValue");
    json::Object out;
    out.integer("id", id).str("name", channelName(host, id)).integer("flags", flags).real("fader", fader);
    // A state the channel's flags don't offer is reported as null instead of asking the host.
    for (const auto& state : kChannelStates) {
        if (!(flags & state.flag)) { out.null(state.name); continue; }
        ADOBESDK_Boolean value = kAdobesdk_False;
        must(suite->GetChannelState(host.mixerRef, id, state.index, &value), "GetChannelState");
        out.boolean(state.name, value);
    }
    return out.done();
}

// One setting per request. Premiere applies a mixer set on a later tick (live 2026-12-03: a getter
// in the same tick still returned the old mute and fader), so the reply echoes what was asked and
// says "dispatched"; read it back with mixer.get.
std::string mixerSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const std::string field = only(args, {"clip_mixer_mode", "offset", "select", "mute", "solo", "record", "fader"});
    if (field == "clip_mixer_mode") {
        unused(args, {"channel"}, "clip_mixer_mode");
        const ADOBESDK_Boolean mode = required<bool>(args, "clip_mixer_mode");
        must(suite->SetClipMixerMode(host.mixerRef, mode), "SetClipMixerMode");
        return json::Object().str("status", "dispatched").boolean("clipMixerMode", mode).done();
    }
    if (field == "offset") {
        unused(args, {"channel"}, "offset");
        const int64_t offset = required<int64_t>(args, "offset");
        if (offset < INT32_MIN || offset > INT32_MAX) refuse("bad_request", "argument offset is out of range");
        must(suite->AddChannelOffset(host.mixerRef, int32_t(offset)), "AddChannelOffset");
        return json::Object().str("status", "dispatched").integer("offsetAdded", offset).done();
    }
    if (field == "select") {
        unused(args, {"channel"}, "select");
        const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "select"), "select");
        must(suite->SetSelectedChannelID(host.mixerRef, id), "SetSelectedChannelID");
        return json::Object().str("status", "dispatched").integer("selected", id).done();
    }
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    if (field == "fader") {
        const float db = float(required<double>(args, "fader"));
        must(suite->SetChannelFaderValue(host.mixerRef, id, db), "SetChannelFaderValue");
        return json::Object().str("status", "dispatched").integer("id", id).real("fader", db).done();
    }
    const auto state = std::find_if(std::begin(kChannelStates), std::end(kChannelStates), [&](const ChannelState& s) { return field == s.name; });
    const ADOBESDK_Boolean value = required<bool>(args, state->name);
    must(suite->SetChannelState(host.mixerRef, id, state->index, value), "SetChannelState");
    return json::Object().str("status", "dispatched").integer("id", id).boolean(state->name, value).done();
}

std::string lumetriList(Host& host, const json::Args&) {
    const auto* suite = need(host.lumetri, "lumetri");
    uint32_t count = 0;
    must(suite->GetParameterCount(host.lumetriRef, &count), "GetParameterCount");
    std::vector<std::string> parameters, menus;
    for (uint32_t index = 0; index < count; ++index) {
        HostString id, name;
        float minimum = 0, maximum = 0;
        must(suite->GetParameter(host.lumetriRef, index, &id.value, &name.value, &minimum, &maximum), "GetParameter");
        parameters.push_back(json::Object().str("id", id.utf8()).str("name", name.utf8()).real("min", minimum).real("max", maximum).done());
    }
    must(suite->GetMenuCount(host.lumetriRef, &count), "GetMenuCount");
    for (uint32_t index = 0; index < count; ++index) {
        HostString id, name;
        must(suite->GetMenu(host.lumetriRef, index, &id.value, &name.value), "GetMenu");
        menus.push_back(json::Object().str("id", id.utf8()).str("name", name.utf8()).done());
    }
    return json::Object().raw("parameters", json::array(parameters)).raw("menus", json::array(menus)).done();
}

std::string lumetriGet(Host& host, const json::Args& args) {
    const auto* suite = need(host.lumetri, "lumetri");
    const std::string field = only(args, {"parameter", "menu"});
    const auto id = required<std::string>(args, field.c_str());
    SdkString key(id);
    if (field == "parameter") {
        float value = 0;
        must(suite->GetParameterValue(host.lumetriRef, &key.value, &value), "GetParameterValue");
        return json::Object().str("parameter", id).real("value", value).done();
    }
    HostString value;
    must(suite->GetMenuValue(host.lumetriRef, &key.value, &value.value), "GetMenuValue");
    return json::Object().str("menu", id).str("value", value.utf8()).done();
}

// The header has no absolute setter: parameters and menus change by a delta.
std::string lumetriSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.lumetri, "lumetri");
    const std::string field = only(args, {"parameter", "menu", "mode"});
    if (field == "mode") {
        unused(args, {"delta"}, "mode");
        uint32_t mode = u32(required<int64_t>(args, "mode"), "mode");
        must(suite->SetMode(host.lumetriRef, mode, &mode), "SetMode");
        return json::Object().integer("mode", mode).done();
    }
    const auto id = required<std::string>(args, field.c_str());
    SdkString key(id);
    if (field == "parameter") {
        float value = 0;
        must(suite->ChangeParameterValue(host.lumetriRef, &key.value, float(required<double>(args, "delta")), &value), "ChangeParameterValue");
        return json::Object().str("parameter", id).real("value", value).done();
    }
    const int64_t delta = required<int64_t>(args, "delta");
    if (delta < INT32_MIN || delta > INT32_MAX) refuse("bad_request", "argument delta is out of range");
    HostString value;
    must(suite->ChangeMenuValue(host.lumetriRef, &key.value, int32_t(delta), &value.value), "ChangeMenuValue");
    return json::Object().str("menu", id).str("value", value.utf8()).done();
}

std::string lumetriReset(Host& host, const json::Args& args) {
    const auto* suite = need(host.lumetri, "lumetri");
    const std::string field = only(args, {"parameter", "menu"});
    const auto id = required<std::string>(args, field.c_str());
    SdkString key(id);
    if (field == "parameter") {
        float value = 0;
        must(suite->ResetParameter(host.lumetriRef, &key.value, &value), "ResetParameter");
        return json::Object().str("parameter", id).real("value", value).done();
    }
    HostString value;
    must(suite->ResetMenu(host.lumetriRef, &key.value, &value.value), "ResetMenu");
    return json::Object().str("menu", id).str("value", value.utf8()).done();
}

std::string transportGet(Host& host, const json::Args&) {
    const auto* suite = need(host.transport, "transport");
    using StateGetter = SPErr (*)(ADOBESDK_ControlSurfaceHostTransportRef, ADOBESDK_Boolean*);
    const std::pair<const char*, StateGetter> states[] = {
        {"play", suite->GetPlayState}, {"stop", suite->GetStopState}, {"record", suite->GetRecordState}, {"solo", suite->GetSoloState}};
    json::Object out;
    for (const auto& [name, get] : states) {
        ADOBESDK_Boolean value = kAdobesdk_False;
        must(get(host.transportRef, &value), name);
        out.boolean(name, value);
    }
    uint32_t mode = 0;
    HostString time;
    must(suite->GetTimeDisplayString(host.transportRef, &mode, 64, &time.value), "GetTimeDisplayString");
    return out.integer("timeDisplayMode", mode).str("time", time.utf8()).done();
}

using TransportAction = SPErr (*)(ADOBESDK_ControlSurfaceHostTransportRef);
struct Action { const char* name; TransportAction ADOBESDK_ControlSurfaceHostTransportSuite1::*function; };
const Action kActions[] = {
    {"play", &ADOBESDK_ControlSurfaceHostTransportSuite1::Play},
    {"stop", &ADOBESDK_ControlSurfaceHostTransportSuite1::Stop},
    {"pause", &ADOBESDK_ControlSurfaceHostTransportSuite1::Pause},
    {"record", &ADOBESDK_ControlSurfaceHostTransportSuite1::Record},
    {"toggle_cycle", &ADOBESDK_ControlSurfaceHostTransportSuite1::ToggleCycle},
    {"goto_start", &ADOBESDK_ControlSurfaceHostTransportSuite1::GotoStart},
    {"goto_previous", &ADOBESDK_ControlSurfaceHostTransportSuite1::GotoPrevious},
    {"goto_next", &ADOBESDK_ControlSurfaceHostTransportSuite1::GotoNext},
    {"shuttle_left", &ADOBESDK_ControlSurfaceHostTransportSuite1::ShuttleLeft},
    {"shuttle_stop", &ADOBESDK_ControlSurfaceHostTransportSuite1::ShuttleStop},
    {"shuttle_right", &ADOBESDK_ControlSurfaceHostTransportSuite1::ShuttleRight},
    {"rewind_begin", &ADOBESDK_ControlSurfaceHostTransportSuite1::BeginRewind},
    {"rewind_end", &ADOBESDK_ControlSurfaceHostTransportSuite1::EndRewind},
    {"forward_begin", &ADOBESDK_ControlSurfaceHostTransportSuite1::BeginForward},
    {"forward_end", &ADOBESDK_ControlSurfaceHostTransportSuite1::EndForward},
};

std::string transportDo(Host& host, const json::Args& args) {
    const auto* suite = need(host.transport, "transport");
    const auto action = required<std::string>(args, "action");
    if (action == "jog") {
        const auto ticks = float(required<double>(args, "ticks"));
        const auto perRevolution = float(required<double>(args, "ticks_per_revolution"));
        const ADOBESDK_Boolean shuttle = arg<bool>(args, "shuttle").value_or(false);
        must(suite->JogDial(host.transportRef, ticks, perRevolution, shuttle), "JogDial");
        return json::Object().str("status", "dispatched").str("action", action).done();
    }
    unused(args, {"ticks", "ticks_per_revolution", "shuttle"}, action.c_str());
    const auto found = std::find_if(std::begin(kActions), std::end(kActions), [&](const Action& a) { return action == a.name; });
    if (found == std::end(kActions)) refuse("bad_request", "unknown transport action " + action);
    must((suite->*found->function)(host.transportRef), found->name);
    return json::Object().str("status", "dispatched").str("action", action).done();
}

std::string markerList(Host& host, const json::Args&) {
    const auto* suite = need(host.marker, "marker");
    uint32_t count = 0;
    must(suite->GetMarkerCount(host.markerRef, &count), "GetMarkerCount");
    std::vector<std::string> markers;
    for (uint32_t index = 0; index < count; ++index) {
        HostString name;
        must(suite->GetMarkerName(host.markerRef, index, kMaxNameLength, &name.value), "GetMarkerName");
        markers.push_back(json::Object().integer("index", index).str("name", name.utf8()).done());
    }
    return json::Object().raw("markers", json::array(markers)).done();
}

std::string markerGoto(Host& host, const json::Args& args) {
    const auto* suite = need(host.marker, "marker");
    const uint32_t index = u32(required<int64_t>(args, "index"), "index");
    must(suite->GotoMarker(host.markerRef, index), "GotoMarker");
    return json::Object().str("status", "dispatched").integer("index", index).done();
}

struct Verb {
    const char* name;
    std::string (*run)(Host&, const json::Args&);
    const char* args;  // space-separated argument names the verb accepts
};
const Verb kVerbs[] = {
    {"host.info", hostInfo, ""},
    {"cmd.list", commandList, "offset limit"},
    {"cmd.run", commandRun, "context command"},
    {"mixer.list", mixerList, ""},
    {"mixer.get", mixerGet, "channel"},
    {"mixer.set", mixerSet, "channel clip_mixer_mode offset select mute solo record fader"},
    {"lumetri.list", lumetriList, ""},
    {"lumetri.get", lumetriGet, "parameter menu"},
    {"lumetri.set", lumetriSet, "parameter menu delta mode"},
    {"lumetri.reset", lumetriReset, "parameter menu"},
    {"transport.get", transportGet, ""},
    {"transport.do", transportDo, "action ticks ticks_per_revolution shuttle"},
    {"marker.list", markerList, ""},
    {"marker.goto", markerGoto, "index"},
};

bool accepts(const Verb& verb, const std::string& name) {
    return !name.empty() && name.find(' ') == std::string::npos && (" " + std::string(verb.args) + " ").find(" " + name + " ") != std::string::npos;
}

std::string reply(const std::string& id, const std::string& result) {
    return json::Object().str("id", id).boolean("ok", true).raw("result", result).done();
}
std::string reply(const std::string& id, const Failure& failure) {
    json::Object error;
    error.str("code", failure.code);
    if (failure.sdk) error.integer("sdk", *failure.sdk); else error.null("sdk");
    error.str("message", failure.message);
    json::Object out;
    if (id.empty()) out.null("id"); else out.str("id", id);
    return out.boolean("ok", false).raw("error", error.done()).done();
}

// A request moves pending -> running -> done on the host tick, or pending -> expired on the pipe
// thread. Both claims are one compare-exchange, so an expired request can never run later.
enum class JobState { Pending, Running, Done, Expired };
struct Job {
    json::Request request;
    const Verb* verb = nullptr;
    std::atomic<JobState> state{JobState::Pending};
    std::string reply;
    bool claim(JobState from, JobState to) { return state.compare_exchange_strong(from, to); }
};

// A bridge that was ever in the `live` slot is never freed: an Update may have loaded it just before
// the slot was cleared and still be inside tick(). So no thread frees under a tick, the tick path
// never frees, and each Connect leaks one stopped bridge.
class Bridge {
public:
    Host host;

    SPErr start(ADOBESDK_ControlSurfaceHostRef ref) {
        SPErr error = host.attach(ref);
        if (error != kSPNoError) return error;
        pipe = CreateNamedPipeA(pipePath.c_str(), PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 64 * 1024, 64 * 1024, 0, nullptr);
        if (pipe == INVALID_HANDLE_VALUE) { trace("pipe_create_failed", long(GetLastError())); return kSPBadParameterError; }
        stopEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        ioEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        if (!stopEvent || !ioEvent) return kSPOutOfMemoryError;
        try {
            worker = std::thread([this] {
                try { serve(); } catch (...) { trace("pipe_thread_failed"); }
            });
        } catch (...) { return kSPOutOfMemoryError; }
        return kSPNoError;
    }

    // Runs once per bridge, after the slot is cleared. It wakes a waiting request and joins the pipe
    // thread, which never waits without a deadline. Then the host fence: a tick that enters now makes
    // no host call, and stop() waits at most kFence for the ticks already inside. If one is left, a
    // verb may still be in the host, so no host suite is released and Shutdown keeps the string suite.
    void stop() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            stopping = true;
        }
        wake.notify_all();
        if (stopEvent) SetEvent(stopEvent);
        if (worker.joinable()) worker.join();
        if (pipe != INVALID_HANDLE_VALUE) CloseHandle(pipe);
        if (ioEvent) CloseHandle(ioEvent);
        if (stopEvent) CloseHandle(stopEvent);
        pipe = INVALID_HANDLE_VALUE;
        ioEvent = stopEvent = nullptr;
        {
            std::lock_guard<std::mutex> lock(mutex);
            queue.clear();
            queued = false;
        }
        const auto deadline = std::chrono::steady_clock::now() + kFence;
        bool fenced = ticksIn == 0;
        while (!fenced && std::chrono::steady_clock::now() < deadline) {
            Sleep(1);
            fenced = ticksIn == 0;
        }
        if (fenced) host.release();
        else { fenceExpired = true; trace("fence_expired", ticksIn); }
    }

    // Runs on the host's Update callback: the only place an SDK call is made. Calls may overlap, and
    // one at a time runs verbs.
    // With an empty queue it touches only atomics: no lock, no allocation, no wait, no throw.
    void tick() {
        // Counted before `stopping` is read, both sequentially consistent, so stop() sees every tick
        // that read `stopping` as false.
        const int inFlight = ++ticksIn;
        const Leave leave{ticksIn};
        for (int most = maxConcurrentTicks; inFlight > most && !maxConcurrentTicks.compare_exchange_weak(most, inFlight);) {}
        if (stopping || !queued) return;
        // A verb is inside the host: leave the queue for a later tick.
        if (verbInHost.exchange(true)) return;
        const Lower lower{verbInHost};
        std::deque<std::shared_ptr<Job>> jobs;
        {
            std::lock_guard<std::mutex> lock(mutex);
            jobs.swap(queue);
            queued = false;
        }
        for (const auto& job : jobs) {
            if (!job->claim(JobState::Pending, JobState::Running)) continue;
            std::string text = run(*job);
            {
                std::lock_guard<std::mutex> lock(mutex);
                job->reply = std::move(text);
                job->state = JobState::Done;
            }
            wake.notify_all();
        }
    }

private:
    enum class Io { Done, Stopped, Failed };
    struct Leave {
        std::atomic<int>& count;
        ~Leave() { --count; }
    };
    struct Lower {
        std::atomic<bool>& flag;
        ~Lower() { flag = false; }
    };

    HANDLE pipe = INVALID_HANDLE_VALUE, stopEvent = nullptr, ioEvent = nullptr;
    std::thread worker;
    std::mutex mutex;
    std::condition_variable wake;
    std::atomic<bool> stopping{false};
    std::atomic<int> ticksIn{0};  // tick() calls inside this bridge
    std::deque<std::shared_ptr<Job>> queue;
    std::atomic<bool> queued{false};  // set with `queue` under `mutex`; tick() reads it before locking

    std::string run(const Job& job) noexcept {
        const auto& id = job.request.id;
        try {
            try { return reply(id, job.verb->run(host, job.request.args)); }
            catch (const Failure& failure) { return reply(id, failure); }
            catch (const std::exception& error) { return reply(id, Failure{"internal", error.what(), std::nullopt}); }
            catch (...) { return reply(id, Failure{"internal", "unknown exception", std::nullopt}); }
        } catch (...) { return "{\"id\":null,\"ok\":false,\"error\":{\"code\":\"internal\",\"sdk\":null,\"message\":\"reply failed\"}}"; }
    }

    Io finish(OVERLAPPED& io, BOOL started, DWORD* bytes) {
        if (!started && GetLastError() != ERROR_IO_PENDING) return Io::Failed;
        const HANDLE events[] = {io.hEvent, stopEvent};
        if (WaitForMultipleObjects(2, events, FALSE, INFINITE) == WAIT_OBJECT_0)
            return GetOverlappedResult(pipe, &io, bytes, FALSE) ? Io::Done : Io::Failed;
        CancelIoEx(pipe, &io);
        GetOverlappedResult(pipe, &io, bytes, TRUE);
        return Io::Stopped;
    }

    OVERLAPPED overlapped() {
        ResetEvent(ioEvent);
        OVERLAPPED io{};
        io.hEvent = ioEvent;
        return io;
    }

    bool write(const std::string& line) {
        const std::string data = line + '\n';
        OVERLAPPED io = overlapped();
        DWORD written = 0;
        const BOOL started = WriteFile(pipe, data.data(), DWORD(data.size()), nullptr, &io);
        return finish(io, started, &written) == Io::Done && written == data.size();
    }

    void serve() {
        for (;;) {
            OVERLAPPED io = overlapped();
            DWORD ignored = 0;
            const BOOL started = ConnectNamedPipe(pipe, &io);
            const Io result = !started && GetLastError() == ERROR_PIPE_CONNECTED ? Io::Done : finish(io, started, &ignored);
            if (result == Io::Stopped) return;
            if (result == Io::Done && !serveClient()) return;
            // Not DisconnectNamedPipe on stop: it would discard the shutting_down reply.
            DisconnectNamedPipe(pipe);
            if (result == Io::Failed && WaitForSingleObject(stopEvent, 50) == WAIT_OBJECT_0) return;
        }
    }

    // Returns false when the bridge is stopping, true when this client is finished.
    bool serveClient() {
        std::string buffer;
        bool skipping = false;  // after an oversized line, drop bytes up to its newline
        char chunk[4096];
        for (;;) {
            for (size_t end; (end = buffer.find('\n')) != std::string::npos;) {
                std::string line = buffer.substr(0, end);
                buffer.erase(0, end + 1);
                if (skipping) { skipping = false; continue; }
                if (!line.empty() && line.back() == '\r') line.pop_back();
                if (line.empty()) continue;
                const bool sent = write(answer(line));
                if (stopping) return false;
                if (!sent) return true;
            }
            if (buffer.size() > kMaxLine) {
                buffer.clear();
                if (!skipping && !write(reply("", Failure{"bad_request", "a request line is longer than " + std::to_string(kMaxLine) + " bytes", std::nullopt})))
                    return !stopping;
                skipping = true;
            }
            // A read that finds bytes waiting completes at once and never sees stopEvent, so a
            // client that keeps writing would hold Disconnect here without this check.
            if (stopping) return false;
            OVERLAPPED io = overlapped();
            DWORD read = 0;
            const BOOL started = ReadFile(pipe, chunk, sizeof chunk, nullptr, &io);
            const Io result = finish(io, started, &read);
            if (result == Io::Stopped) return false;
            if (result == Io::Failed || read == 0) return true;
            buffer.append(chunk, read);
        }
    }

    // Parses and checks on the pipe thread, then hands the request to the tick and waits.
    std::string answer(const std::string& line) {
        auto job = std::make_shared<Job>();
        json::Parser parser(line);
        const auto& id = job->request.id;
        if (!parser.request(job->request)) return reply(id, Failure{"bad_request", parser.message(), std::nullopt});
        const auto verb = std::find_if(std::begin(kVerbs), std::end(kVerbs), [&](const Verb& v) { return job->request.verb == v.name; });
        if (verb == std::end(kVerbs)) return reply(id, Failure{"unknown_verb", "no verb " + job->request.verb, std::nullopt});
        for (const auto& entry : job->request.args)
            if (!accepts(*verb, entry.first))
                return reply(id, Failure{"bad_request", verb->name + std::string(" takes no argument ") + entry.first, std::nullopt});
        const int64_t timeout = std::min(job->request.timeoutMs.value_or(kDefaultTimeoutMs), kMaxTimeoutMs);
        if (timeout < 1) return reply(id, Failure{"bad_request", "timeout_ms must be at least 1", std::nullopt});
        job->verb = verb;
        std::unique_lock<std::mutex> lock(mutex);
        if (stopping) return reply(id, Failure{"shutting_down", "the bridge is disconnecting", std::nullopt});
        queue.push_back(job);
        queued = true;
        wake.wait_for(lock, std::chrono::milliseconds(timeout), [&] { return job->state == JobState::Done || stopping; });
        if (job->state == JobState::Done) return job->reply;
        if (job->claim(JobState::Pending, JobState::Expired)) {
            if (stopping) return reply(id, Failure{"shutting_down", "the bridge disconnected before the request ran", std::nullopt});
            if (verbInHost) return reply(id, Failure{"busy", "another verb was still inside the host after " + std::to_string(timeout) + " ms; this request did not run", std::nullopt});
            return reply(id, Failure{"timeout", "no host tick ran the request within " + std::to_string(timeout) + " ms", std::nullopt});
        }
        // A tick took the job and its verb is still inside the host. Waiting for it with no deadline
        // would hang Disconnect behind a verb that never returns, so answer now: the caller reads back.
        return reply(id, Failure{"still_running", (stopping ? std::string("the bridge is disconnecting")
            : "the request passed its " + std::to_string(timeout) + " ms timeout") + " while running in the host; it may still finish", std::nullopt});
    }
};

// An instance points at its connected bridge. Update reaches the bridge only through `live`, with
// one lock-free atomic pointer load, and never reads the Instance, which Premiere may delete under
// it. The pipe name allows one bridge per process, so one slot serves every instance.
struct Instance { Bridge* bridge = nullptr; };
std::vector<Instance*> instances;
std::atomic<Bridge*> live{nullptr};

// Disconnect, DeletePluginInstance and Shutdown end a connection here: clear the slot, then stop()
// once. An Update that comes after the slot is cleared returns on the null check and never touches
// the bridge's tick count, so overlapping ticks cannot hold up the fence. The bridge is not freed.
void end(Instance& instance) {
    Bridge* const bridge = instance.bridge;
    if (!bridge) return;
    instance.bridge = nullptr;
    live.store(nullptr);
    bridge->stop();
}

SPErr connect(ADOBESDK_ControlSurfacePluginRef ref, ADOBESDK_ControlSurfaceHostRef host, ADOBESDK_ControlSurfaceRef* out) {
    if (!ref || !host || !out) return kSPBadParameterError;
    *out = nullptr;
    trace("connect");
    try {
        auto* instance = reinterpret_cast<Instance*>(ref);
        if (instance->bridge) return kSPBadParameterError;
        auto bridge = std::make_unique<Bridge>();
        const SPErr error = bridge->start(host);
        trace("connect_result", error);
        if (error != kSPNoError) { bridge->stop(); return error; }  // never published, so it is freed
        instance->bridge = bridge.get();
        live.store(bridge.release());
        *out = reinterpret_cast<ADOBESDK_ControlSurfaceRef>(instance);
        return kSPNoError;
    } catch (...) { return kSPBadParameterError; }
}
SPErr disconnect(ADOBESDK_ControlSurfacePluginRef ref) {
    if (!ref) return kSPBadParameterError;
    trace("disconnect");
    try { end(*reinterpret_cast<Instance*>(ref)); } catch (...) { return kSPBadParameterError; }
    return kSPNoError;
}
SPErr update(ADOBESDK_ControlSurfaceRef ref) {
    if (!ref) return kSPBadParameterError;
    Bridge* const bridge = live.load();
    if (!bridge) return kSPBadParameterError;
    try { bridge->tick(); } catch (...) { return kSPBadParameterError; }
    return kSPNoError;
}

SPErr pluginID(ADOBESDK_ControlSurfacePluginRef, ADOBESDK_String* out) { return makeString(kPluginID, out); }
SPErr displayName(ADOBESDK_ControlSurfacePluginRef, ADOBESDK_String* out) { return makeString(kDisplayName, out); }
SPErr getSettings(ADOBESDK_ControlSurfacePluginRef, ADOBESDK_String* out) { return makeString("", out); }
SPErr setSettings(ADOBESDK_ControlSurfacePluginRef, const ADOBESDK_String*) { return kSPNoError; }
SPErr hasDialog(ADOBESDK_ControlSurfacePluginRef, ADOBESDK_Boolean* out) { *out = kAdobesdk_False; return kSPNoError; }
SPErr dialog(ADOBESDK_ControlSurfacePluginRef, void*, ADOBESDK_Boolean* changed) { *changed = kAdobesdk_False; return kSPUnimplementedError; }
SPErr focus(ADOBESDK_ControlSurfacePluginRef) { return kSPNoError; }
SPErr configID(ADOBESDK_ControlSurfaceRef, ADOBESDK_String* out) { return makeString(kPluginID, out); }
SPErr flags(ADOBESDK_ControlSurfaceRef, uint32_t* out) { *out = kADOBESDK_ControlSurfaceFlag_CanDisplayUnicode; return kSPNoError; }

// GetCommandRef failed live until the plugin registered its own command suite, and the transport
// ref needed the plugin's transport suite (PREMIERE_FACTS). So every family gets a plugin-side
// suite that ignores the host's notifications, and the surface hands out a real ref for each.
template<class Ref> SPErr surfaceRef(ADOBESDK_ControlSurfaceRef ref, Ref* out) {
    if (!ref || !out) return kSPBadParameterError;
    *out = reinterpret_cast<Ref>(ref);
    return kSPNoError;
}
template<class Ref> SPErr noInterface(ADOBESDK_ControlSurfaceRef, Ref* out) { *out = nullptr; return kSPNoError; }
template<class... Ignored> SPErr ignore(Ignored...) { return kSPNoError; }

SPErr buttonCount(ADOBESDK_ControlSurfaceCommandRef, uint32_t* out) {
    if (!out) return kSPBadParameterError;
    *out = 0;
    return kSPNoError;
}
SPErr buttonID(ADOBESDK_ControlSurfaceCommandRef, uint32_t, ADOBESDK_String*) { return kSPBadParameterError; }
SPErr buttonName(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, ADOBESDK_String*) { return kSPBadParameterError; }
SPErr setButton(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, const ADOBESDK_String*, const ADOBESDK_String*) { return kSPBadParameterError; }
SPErr getButton(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, ADOBESDK_String*, ADOBESDK_String*) { return kSPBadParameterError; }
// Indeterminate: the header's value for "channel strips are not exposed by this plug-in".
SPErr maxChannelStrips(ADOBESDK_ControlSurfaceMixerRef, uint32_t* out) { *out = kADOBESDK_ControlSurfaceChannelChannelCount_Indeterminate; return kSPNoError; }
SPErr masterAsRegular(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_Boolean* out) { *out = kAdobesdk_False; return kSPNoError; }

ADOBESDK_ControlSurfaceCommandSuite1 commandSuite = {buttonCount, buttonID, buttonName, setButton, getButton};
ADOBESDK_ControlSurfaceTransportSuite1 transportSuite = {ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore};
ADOBESDK_ControlSurfaceMixerSuite2 mixerSuite = {
    maxChannelStrips, ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore, masterAsRegular};
ADOBESDK_ControlSurfaceMarkerSuite1 markerSuite = {ignore, ignore};
ADOBESDK_ControlSurfaceLumetriSuite1 lumetriSuite = {ignore, ignore, ignore, ignore};
ADOBESDK_ControlSurfaceSuite2 surfaceSuite = {
    configID, flags, surfaceRef<ADOBESDK_ControlSurfaceTransportRef>, surfaceRef<ADOBESDK_ControlSurfaceMixerRef>,
    surfaceRef<ADOBESDK_ControlSurfaceMarkerRef>, surfaceRef<ADOBESDK_ControlSurfaceCommandRef>, update,
    surfaceRef<ADOBESDK_ControlSurfaceLumetriRef>, noInterface<ADOBESDK_ControlSurfaceColorGradeRef>};
ADOBESDK_ControlSurfacePluginSuite1 pluginSuite = {
    connect, disconnect, pluginID, displayName, getSettings, setSettings, hasDialog, dialog, focus, focus};

SPErr shutdown() {
    trace("shutdown");
    for (auto* instance : instances) end(*instance);
    if (suiteList) { suites->FreeSuiteList(suiteList); suiteList = nullptr; }
    if (suites) { basic->ReleaseSuite(kSPSuitesSuite, kSPSuitesSuiteVersion); suites = nullptr; }
    if (strings && !fenceExpired) { basic->ReleaseSuite(kADOBESDK_StringSuite, 1); strings = nullptr; }
    return kSPNoError;
}
SPErr startup() {
    trace("startup");
    char name[256]{};
    const DWORD length = GetEnvironmentVariableA("CUTDECK_NATIVE_PIPE", name, sizeof name);
    pipePath = std::string("\\\\.\\pipe\\") + (length && length < sizeof name ? name : "CutDeckNative");
    SPErr error = acquire(kADOBESDK_StringSuite, 1, &strings);
    if (error == kSPNoError) error = acquire(kSPSuitesSuite, kSPSuitesSuiteVersion, &suites);
    if (error == kSPNoError) error = suites->AllocateSuiteList(kSPRuntimeStringPool, kSPRuntimePluginList, &suiteList);
    const struct { const char* name; int version; const void* methods; } registrations[] = {
        {kADOBESDK_ControlSurfacePluginSuite, 1, &pluginSuite},
        {kADOBESDK_ControlSurfaceCommandSuite, 1, &commandSuite},
        {kADOBESDK_ControlSurfaceTransportSuite, 1, &transportSuite},
        {kADOBESDK_ControlSurfaceMixerSuite, 2, &mixerSuite},
        {kADOBESDK_ControlSurfaceMixerSuite, 1, &mixerSuite},
        {kADOBESDK_ControlSurfaceMarkerSuite, 1, &markerSuite},
        {kADOBESDK_ControlSurfaceLumetriSuite, 1, &lumetriSuite},
        {kADOBESDK_ControlSurfaceSuite, 2, &surfaceSuite},
        {kADOBESDK_ControlSurfaceSuite, 1, &surfaceSuite},
    };
    for (const auto& r : registrations) {
        if (error != kSPNoError) break;
        SPSuiteRef added = nullptr;
        error = suites->AddSuite(suiteList, nullptr, r.name, r.version, r.version, r.methods, &added);
    }
    trace("startup_result", error);
    if (error != kSPNoError) shutdown();
    return error;
}
SPErr createInstance(ADOBESDK_ControlSurfacePluginRef* out) {
    if (!out) return kSPBadParameterError;
    try {
        auto instance = std::make_unique<Instance>();
        instances.push_back(instance.get());
        *out = reinterpret_cast<ADOBESDK_ControlSurfacePluginRef>(instance.release());
        return kSPNoError;
    } catch (...) { *out = nullptr; return kSPOutOfMemoryError; }
}
SPErr deleteInstance(ADOBESDK_ControlSurfacePluginRef ref) {
    auto* instance = reinterpret_cast<Instance*>(ref);
    if (instance) end(*instance);
    instances.erase(std::remove(instances.begin(), instances.end(), instance), instances.end());
    delete instance;
    return kSPNoError;
}
SPErr getSuiteList(SPSuiteListRef* out) { *out = suiteList; return kSPNoError; }
ADOBESDK_ControlSurfacePluginFuncs functions = {startup, shutdown, createInstance, deleteInstance, getSuiteList};
}

extern "C" ADOBE_CONTROLSURFACE_API SPErr EntryPoint(SPBasicSuite* inBasic, uint32_t, uint32_t,
    ADOBESDK_ControlSurfaceHostID host, ADOBESDK_ControlSurfacePluginFuncs* out) {
    if (!inBasic || !out || host != kADOBESDK_ControlSurfaceHost_PremierePro) return kSPBadParameterError;
    trace("entrypoint");
    basic = inBasic;
    *out = functions;
    return kSPNoError;
}
