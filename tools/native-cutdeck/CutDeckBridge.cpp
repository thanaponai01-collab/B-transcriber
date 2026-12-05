// CutDeck Bridge v0.2: a Premiere Control Surface plugin that serves command, mixer, Lumetri,
// ColorGrade (Suite3), transport, marker, batch execution and async event streaming over local named pipes.
// SDK declarations come from Premiere Pro 27.0 C++ SDK/Examples/Headers; SDK files are not redistributed.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define PSAPI_VERSION 2
#include <Windows.h>
#include <Psapi.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <filesystem>
#include <fstream>
#include <initializer_list>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
#include <PrSDKMemoryManagerSuite.h>
#include <adobesdk/AdobesdkStringSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostColorGradeSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostCommandSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostLumetriSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostMarkerSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostMixerSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostSuite.h>
#include <adobesdk/controlsurface/host/ControlSurfaceHostTransportSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceColorGradeSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceCommandSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceLumetriSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceMarkerSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceMixerSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfacePluginSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceSuite.h>
#include <adobesdk/controlsurface/plugin/ControlSurfaceTransportSuite.h>
#include "DenyList.h"
#include "Json.h"

namespace {
const char* const kPluginID = "CutDeck.Bridge";
const char* const kDisplayName = "CutDeck Bridge";
const char* const kVersion = "0.2.0";
constexpr int64_t kDefaultTimeoutMs = 2000;
constexpr auto kFence = std::chrono::milliseconds(1000);
constexpr int64_t kMaxTimeoutMs = 30000;
constexpr size_t kMaxLine = 64 * 1024;
constexpr int64_t kDefaultPage = 200;
constexpr int64_t kMaxPage = 500;
constexpr uint32_t kMaxNameLength = 256;
constexpr size_t kMaxEventQueue = 256;
constexpr size_t kMaxBatchOps = 64;

SPBasicSuite* basic = nullptr;
SPSuitesSuite* suites = nullptr;
SPSuiteListRef suiteList = nullptr;
ADOBESDK_StringSuite1* strings = nullptr;
std::string pipePath;
std::string eventPipePath;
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

struct Failure {
    std::string code, message;
    std::optional<SPErr> sdk;
};
[[noreturn]] void refuse(const char* code, std::string message) { throw Failure{code, std::move(message), std::nullopt}; }
void must(SPErr error, const char* function) {
    if (error != kSPNoError) throw Failure{"sdk_error", std::string(function) + " failed", error};
}

void dispose(ADOBESDK_String& value) {
    if (value.opaque[0] || value.opaque[1]) strings->DisposeString(&value);
}

std::string readHostString(const ADOBESDK_String* value) noexcept {
    if (!strings || !value || (!value->opaque[0] && !value->opaque[1])) return {};
    try {
        uint32_t size = 256;
        std::vector<ADOBESDK_UTF8Char> buffer(size);
        SPErr error = strings->CopyToUTF8String(value, buffer.data(), &size);
        if (error == kADOBESDK_Error_StringBufferTooSmall) {
            buffer.resize(size);
            error = strings->CopyToUTF8String(value, buffer.data(), &size);
        }
        if (error != kSPNoError) return {};
        return reinterpret_cast<const char*>(buffer.data());
    } catch (...) {
        return {};
    }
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

struct CommandRow { std::string context, contextName, command, name; };

struct CommandCache {
    uint32_t count = 0;
    bool loaded = false;
    std::unordered_map<std::string, CommandRow> byKey;
    std::string tableHash;
};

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
    ADOBESDK_ControlSurfaceHostColorGradeSuite1* colorgrade = nullptr;
    ADOBESDK_ControlSurfaceHostColorGradeRef colorgradeRef = nullptr;
    PrSDKMemoryManagerSuite* memory = nullptr;
    int memoryVersion = 0;
    int64_t reservedBytes = 0;
    std::vector<csSDK_uint32> phantomBlocks;
    int64_t phantomBytes = 0;
    CommandCache commandCache;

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
        for (version = kADOBESDK_ControlSurfaceHostSuite_Version3; version >= 1; --version)
            if ((error = ::acquire(kADOBESDK_ControlSurfaceHostSuite, version, &suite)) == kSPNoError) break;
        trace("acquire_host_suite", error == kSPNoError ? version : error);
        if (error != kSPNoError) { version = 0; return error; }
        family(kADOBESDK_ControlSurfaceHostCommandSuite, "command_ref", command, commandRef, suite->GetCommandRef);
        family(kADOBESDK_ControlSurfaceHostMixerSuite, "mixer_ref", mixer, mixerRef, suite->GetMixerRef);
        family(kADOBESDK_ControlSurfaceHostLumetriSuite, "lumetri_ref", lumetri, lumetriRef, version >= 2 ? suite->GetLumetriRef : nullptr);
        family(kADOBESDK_ControlSurfaceHostTransportSuite, "transport_ref", transport, transportRef, suite->GetTransportRef);
        family(kADOBESDK_ControlSurfaceHostMarkerSuite, "marker_ref", marker, markerRef, suite->GetMarkerRef);
        family(kADOBESDK_ControlSurfaceHostColorGradeSuite, "colorgrade_ref", colorgrade, colorgradeRef, version >= 3 ? suite->GetColorGradeRef : nullptr);
        SPErr memErr = ::acquire(kPrSDKMemoryManagerSuite, kPrSDKMemoryManagerSuiteVersion4, &memory);
        if (memErr == kSPNoError) {
            memoryVersion = kPrSDKMemoryManagerSuiteVersion4;
        } else {
            memErr = ::acquire(kPrSDKMemoryManagerSuite, kPrSDKMemoryManagerSuiteVersion3, &memory);
            memoryVersion = memErr == kSPNoError ? kPrSDKMemoryManagerSuiteVersion3 : 0;
        }
        trace("memory_suite", memErr == kSPNoError ? memoryVersion : memErr);
        return kSPNoError;
    }

    void release() {
        if (memory) {
            if (reservedBytes != 0) {
                if (memoryVersion >= kPrSDKMemoryManagerSuiteVersion4 && memory->AdjustReservedMemorySize)
                    memory->AdjustReservedMemorySize(0x4344424Du, -reservedBytes);
                else if (memory->ReserveMemory)
                    memory->ReserveMemory(0x4344424Du, 0);
            }
            if (memory->RemoveBlock) {
                for (csSDK_uint32 id : phantomBlocks) memory->RemoveBlock(id);
            }
            basic->ReleaseSuite(kPrSDKMemoryManagerSuite, memoryVersion);
        }
        if (command) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostCommandSuite, 1);
        if (mixer) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMixerSuite, 1);
        if (lumetri) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostLumetriSuite, 1);
        if (transport) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostTransportSuite, 1);
        if (marker) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMarkerSuite, 1);
        if (colorgrade) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostColorGradeSuite, 1);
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

SPErr readCommand(const Host& host, uint32_t index, CommandRow& row) {
    HostString context, contextName, command, name;
    const SPErr error = host.command->GetCommand(host.commandRef, index, &context.value, &contextName.value, &command.value, &name.value);
    if (error == kSPNoError) row = {context.utf8(), contextName.utf8(), command.utf8(), name.utf8()};
    return error;
}

void fnvFeed(uint64_t& h, std::string_view s) {
    for (unsigned char c : s) {
        h ^= uint64_t(c);
        h *= 1099511628211ULL;
    }
    h ^= 0xFFULL;
    h *= 1099511628211ULL;
}

std::string hex64(uint64_t h) {
    static const char* kHex = "0123456789abcdef";
    std::string out(16, '0');
    for (int i = 15; i >= 0; --i) {
        out[i] = kHex[h & 0xF];
        h >>= 4;
    }
    return out;
}

void ensureCommandCache(Host& host, bool force = false) {
    const auto* suite = need(host.command, "command");
    uint32_t total = 0;
    must(suite->GetCommandCount(host.commandRef, &total), "GetCommandCount");
    if (!force && host.commandCache.loaded && host.commandCache.count == total) return;

    std::unordered_map<std::string, CommandRow> map;
    map.reserve(total);
    uint64_t h = 14695981039346656037ULL;
    for (uint32_t index = 0; index < total; ++index) {
        CommandRow row;
        if (readCommand(host, index, row) == kSPNoError) {
            fnvFeed(h, row.context);
            fnvFeed(h, row.command);
            fnvFeed(h, row.name);
            map.emplace(row.context + '\0' + row.command, std::move(row));
        }
    }
    host.commandCache.byKey = std::move(map);
    host.commandCache.count = total;
    host.commandCache.tableHash = hex64(h);
    host.commandCache.loaded = true;
}

std::string hostInfo(Host& host, const json::Args&) {
    json::Object families;
    families.boolean("command", host.command != nullptr).boolean("mixer", host.mixer != nullptr)
        .boolean("lumetri", host.lumetri != nullptr).boolean("transport", host.transport != nullptr)
        .boolean("marker", host.marker != nullptr).boolean("colorgrade", host.colorgrade != nullptr);
    json::Object out;
    out.str("plugin", kDisplayName).str("version", kVersion).str("pipe", pipePath)
        .str("eventPipe", eventPipePath).str("denyHash", cutdeck_deny::kDenyJsonHash)
        .integer("hostSuiteVersion", host.version);
    if (host.version >= 3) {
        uint32_t mode = 0;
        must(host.suite->GetAppMode(host.ref, &mode), "GetAppMode");
        out.integer("appMode", mode);
    } else out.null("appMode");
    if (host.command != nullptr) {
        try {
            ensureCommandCache(host);
            out.str("tableHash", host.commandCache.tableHash);
        } catch (const Failure&) {
            out.null("tableHash");
        }
    } else out.null("tableHash");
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
    const bool wasLoaded = host.commandCache.loaded;
    ensureCommandCache(host);
    const std::string key = context + '\0' + command;
    auto it = host.commandCache.byKey.find(key);
    if (it == host.commandCache.byKey.end() && wasLoaded) {
        ensureCommandCache(host, true);
        it = host.commandCache.byKey.find(key);
    }
    if (it == host.commandCache.byKey.end()) refuse("not_found", "no command " + command + " in context " + context);
    const CommandRow& match = it->second;
    if (cutdeck_deny::isDenied(match.command, match.name))
        refuse("denied", match.name + " is never run: denied by CutDeck DenyList");
    SdkString contextString(context), commandString(command);
    must(suite->ExecuteCommand(host.commandRef, &contextString.value, &commandString.value), "ExecuteCommand");
    return json::Object().str("status", "dispatched").str("context", context).str("command", command).str("commandName", match.name).done();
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
    for (const auto& state : kChannelStates) {
        if (!(flags & state.flag)) { out.null(state.name); continue; }
        ADOBESDK_Boolean value = kAdobesdk_False;
        must(suite->GetChannelState(host.mixerRef, id, state.index, &value), "GetChannelState");
        out.boolean(state.name, value);
    }
    return out.done();
}

std::string mixerSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const std::string field = only(args, {
        "clip_mixer_mode", "offset", "select", "select_next", "select_prev",
        "track_controls_mode", "mute", "solo", "record", "fader", "to", "delta"
    });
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
    if (field == "select_next" || field == "select_prev") {
        unused(args, {"channel"}, field.c_str());
        if (!required<bool>(args, field.c_str())) refuse("bad_request", field + " must be true");
        if (field == "select_next") must(suite->SelectNextChannel(host.mixerRef), "SelectNextChannel");
        else must(suite->SelectPreviousChannel(host.mixerRef), "SelectPreviousChannel");
        return json::Object().str("status", "dispatched").str("action", field).done();
    }
    if (field == "track_controls_mode") {
        unused(args, {"channel"}, "track_controls_mode");
        const uint32_t mode = u32(required<int64_t>(args, "track_controls_mode"), "track_controls_mode");
        must(suite->SetTrackControlsMode(host.mixerRef, mode), "SetTrackControlsMode");
        return json::Object().str("status", "dispatched").integer("trackControlsMode", mode).done();
    }
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    if (field == "fader" || field == "to") {
        const float db = float(required<double>(args, field.c_str()));
        must(suite->SetChannelFaderValue(host.mixerRef, id, db), "SetChannelFaderValue");
        return json::Object().str("status", "dispatched").integer("id", id).real("fader", db).done();
    }
    if (field == "delta") {
        const float delta = float(required<double>(args, "delta"));
        float cur = 0;
        must(suite->GetChannelFaderValue(host.mixerRef, id, &cur), "GetChannelFaderValue");
        const float next = cur + delta;
        must(suite->SetChannelFaderValue(host.mixerRef, id, next), "SetChannelFaderValue");
        return json::Object().str("status", "dispatched").integer("id", id).real("fader", next).done();
    }
    const auto state = std::find_if(std::begin(kChannelStates), std::end(kChannelStates), [&](const ChannelState& s) { return field == s.name; });
    const ADOBESDK_Boolean value = required<bool>(args, state->name);
    must(suite->SetChannelState(host.mixerRef, id, state->index, value), "SetChannelState");
    return json::Object().str("status", "dispatched").integer("id", id).boolean(state->name, value).done();
}

std::string mixerMeters(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    uint32_t n = 0;
    must(suite->GetChannelNumAudioChannels(host.mixerRef, id, &n), "GetChannelNumAudioChannels");
    if (n > 64) refuse("sdk_error", "GetChannelNumAudioChannels returned >64");
    std::vector<std::string> levels;
    if (n > 0) {
        std::vector<float> buf(n, 0.f);
        must(suite->GetChannelMeterValues(host.mixerRef, id, n, buf.data()), "GetChannelMeterValues");
        levels.reserve(n);
        for (float v : buf) levels.push_back(json::number(v));
    }
    return json::Object().integer("id", id).integer("channels", n).raw("levels", json::array(levels)).done();
}

std::string mixerComponents(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    const uint32_t start = u32(arg<int64_t>(args, "start").value_or(kADOBESDK_ControlSurfaceComponentIndex_InsertFirst), "start");
    const int64_t count = arg<int64_t>(args, "count").value_or(16);
    if (count < 1 || count > 32) refuse("bad_request", "count must be 1 to 32");
    std::vector<std::string> comps;
    for (int64_t i = 0; i < count; ++i) {
        const uint32_t slot = start + uint32_t(i);
        ADOBESDK_Boolean has = kAdobesdk_False;
        if (suite->HasComponent(host.mixerRef, id, slot, &has) != kSPNoError || !has) continue;
        HostString name;
        must(suite->GetComponentName(host.mixerRef, id, slot, kMaxNameLength, &name.value), "GetComponentName");
        ADOBESDK_Boolean bypass = kAdobesdk_False;
        must(suite->GetComponentBypass(host.mixerRef, id, slot, &bypass), "GetComponentBypass");
        uint32_t paramCount = 0;
        must(suite->GetComponentParameterCount(host.mixerRef, id, slot, &paramCount), "GetComponentParameterCount");
        comps.push_back(json::Object().integer("index", slot).str("name", name.utf8())
            .boolean("bypass", bypass).integer("paramCount", paramCount).done());
    }
    return json::Object().integer("id", id).raw("components", json::array(comps)).done();
}

std::string mixerComponentGet(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    const uint32_t comp = u32(required<int64_t>(args, "component"), "component");
    const uint32_t param = u32(required<int64_t>(args, "param"), "param");
    HostString name, display;
    float value = 0.f;
    must(suite->GetComponentParameterName(host.mixerRef, id, comp, param, kMaxNameLength, &name.value), "GetComponentParameterName");
    must(suite->GetComponentParameterDisplay(host.mixerRef, id, comp, param, kMaxNameLength, &display.value), "GetComponentParameterDisplay");
    must(suite->GetComponentParameterValue(host.mixerRef, id, comp, param, &value), "GetComponentParameterValue");
    return json::Object().integer("id", id).integer("component", comp).integer("param", param)
        .str("name", name.utf8()).str("display", display.utf8()).real("value", value).done();
}

std::string mixerComponentSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    const uint32_t comp = u32(required<int64_t>(args, "component"), "component");
    const std::string field = only(args, {"bypass", "value", "spin"});
    if (field == "bypass") {
        unused(args, {"param"}, "bypass");
        const ADOBESDK_Boolean bypass = required<bool>(args, "bypass");
        must(suite->SetComponentBypass(host.mixerRef, id, comp, bypass), "SetComponentBypass");
        return json::Object().str("status", "dispatched").integer("id", id).integer("component", comp).boolean("bypass", bypass).done();
    }
    const uint32_t param = u32(required<int64_t>(args, "param"), "param");
    if (field == "value") {
        const float val = float(required<double>(args, "value"));
        must(suite->SetComponentParameterValue(host.mixerRef, id, comp, param, val), "SetComponentParameterValue");
        return json::Object().str("status", "dispatched").integer("id", id).integer("component", comp).integer("param", param).real("value", val).done();
    }
    const float amount = float(required<double>(args, "spin"));
    must(suite->SpinComponentParameterValue(host.mixerRef, id, comp, param, amount), "SpinComponentParameterValue");
    return json::Object().str("status", "dispatched").integer("id", id).integer("component", comp).integer("param", param).real("spin", amount).done();
}

std::string mixerAutomation(Host& host, const json::Args& args) {
    const auto* suite = need(host.mixer, "mixer");
    const ADOBESDK_ControlSurfaceChannelID id = u32(required<int64_t>(args, "channel"), "channel");
    if (auto mode = arg<int64_t>(args, "mode")) {
        const uint32_t m = u32(*mode, "mode");
        must(suite->SetAutomationMode(host.mixerRef, id, m), "SetAutomationMode");
        return json::Object().str("status", "dispatched").integer("id", id).integer("mode", m).done();
    }
    ADOBESDK_ControlSurfaceAutomationMode mode = 0;
    must(suite->GetAutomationMode(host.mixerRef, id, &mode), "GetAutomationMode");
    return json::Object().integer("id", id).integer("mode", mode).done();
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

std::string lumetriSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.lumetri, "lumetri");
    const std::string field = only(args, {"parameter", "menu", "mode"});
    if (field == "mode") {
        unused(args, {"delta", "to"}, "mode");
        uint32_t mode = u32(required<int64_t>(args, "mode"), "mode");
        must(suite->SetMode(host.lumetriRef, mode, &mode), "SetMode");
        return json::Object().integer("mode", mode).done();
    }
    const auto id = required<std::string>(args, field.c_str());
    SdkString key(id);
    if (field == "parameter") {
        const std::string how = only(args, {"delta", "to"});
        float delta = 0;
        if (how == "to") {
            float cur = 0;
            must(suite->GetParameterValue(host.lumetriRef, &key.value, &cur), "GetParameterValue");
            delta = float(required<double>(args, "to")) - cur;
        } else {
            delta = float(required<double>(args, "delta"));
        }
        float value = 0;
        must(suite->ChangeParameterValue(host.lumetriRef, &key.value, delta, &value), "ChangeParameterValue");
        return json::Object().str("parameter", id).real("value", value).done();
    }
    unused(args, {"to"}, "menu");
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

std::string colorgradeInfo(Host& host, const json::Args&) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    uint32_t op = 0;
    must(suite->GetActiveOperationType(host.colorgradeRef, &op), "GetActiveOperationType");
    json::Object out;
    out.integer("operation", op);
    uint32_t lumZone = 0;
    if (suite->GetActiveZone(host.colorgradeRef, kADOBESDK_ControlSurfaceColorGradeZoneType_Luminance, &lumZone) == kSPNoError)
        out.integer("luminanceZone", lumZone);
    else out.null("luminanceZone");
    uint32_t hueZone = 0;
    if (suite->GetActiveZone(host.colorgradeRef, kADOBESDK_ControlSurfaceColorGradeZoneType_Hue, &hueZone) == kSPNoError)
        out.integer("hueZone", hueZone);
    else out.null("hueZone");
    return out.done();
}

std::string colorgradeList(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    const uint32_t op = u32(arg<int64_t>(args, "operation").value_or(kADOBESDK_ControlSurfaceColorGradeOperation_Adjust), "operation");
    const uint32_t mod = u32(arg<int64_t>(args, "module").value_or(0), "module");
    uint32_t count = 0;
    must(suite->GetFloatParameterCount(host.colorgradeRef, op, mod, &count), "GetFloatParameterCount");
    std::vector<std::string> params;
    for (uint32_t i = 0; i < count; ++i) {
        HostString id, name, shortName;
        float def = 0, mn = 0, mx = 0, step = 0;
        uint32_t zoneAvail = 0, dispType = 0;
        must(suite->GetFloatParameter(host.colorgradeRef, op, mod, i, &id.value, &name.value, &shortName.value,
            &def, &mn, &mx, &zoneAvail, &step, &dispType), "GetFloatParameter");
        params.push_back(json::Object().str("id", id.utf8()).str("name", name.utf8()).str("shortName", shortName.utf8())
            .real("default", def).real("min", mn).real("max", mx).integer("zoneAvailability", zoneAvail)
            .real("stepSize", step).integer("displayType", dispType).done());
    }
    return json::Object().integer("operation", op).integer("module", mod).raw("parameters", json::array(params)).done();
}

std::string colorgradeGet(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    const auto id = required<std::string>(args, "parameter");
    const uint32_t zone = u32(arg<int64_t>(args, "zone").value_or(kADOBESDK_ControlSurfaceColorGradeZone_None), "zone");
    SdkString key(id);
    float value = 0;
    ADOBESDK_Boolean bypass = kAdobesdk_False;
    must(suite->GetFloatParameterValue(host.colorgradeRef, &key.value, zone, &value), "GetFloatParameterValue");
    must(suite->GetParameterBypass(host.colorgradeRef, &key.value, zone, &bypass), "GetParameterBypass");
    return json::Object().str("parameter", id).integer("zone", zone).real("value", value).boolean("bypass", bypass).done();
}

std::string colorgradeSet(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    const auto id = required<std::string>(args, "parameter");
    const uint32_t zone = u32(arg<int64_t>(args, "zone").value_or(kADOBESDK_ControlSurfaceColorGradeZone_None), "zone");
    const std::string how = only(args, {"delta", "to", "toggle_bypass"});
    SdkString key(id);
    if (how == "toggle_bypass") {
        if (!required<bool>(args, "toggle_bypass")) refuse("bad_request", "toggle_bypass must be true");
        ADOBESDK_Boolean bypass = kAdobesdk_False;
        must(suite->ToggleParameterBypass(host.colorgradeRef, &key.value, zone, &bypass), "ToggleParameterBypass");
        return json::Object().str("parameter", id).integer("zone", zone).boolean("bypass", bypass).done();
    }
    float delta = 0;
    if (how == "to") {
        float cur = 0;
        must(suite->GetFloatParameterValue(host.colorgradeRef, &key.value, zone, &cur), "GetFloatParameterValue");
        delta = float(required<double>(args, "to")) - cur;
    } else {
        delta = float(required<double>(args, "delta"));
    }
    float newVal = 0;
    must(suite->ChangeFloatParameterValue(host.colorgradeRef, &key.value, zone, delta, &newVal), "ChangeFloatParameterValue");
    return json::Object().str("parameter", id).integer("zone", zone).real("value", newVal).done();
}

std::string colorgradeReset(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    const auto id = required<std::string>(args, "parameter");
    const uint32_t zone = u32(arg<int64_t>(args, "zone").value_or(kADOBESDK_ControlSurfaceColorGradeZone_None), "zone");
    SdkString key(id);
    float newVal = 0;
    must(suite->ResetFloatParameter(host.colorgradeRef, &key.value, zone, &newVal), "ResetFloatParameter");
    return json::Object().str("parameter", id).integer("zone", zone).real("value", newVal).done();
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

constexpr csSDK_uint32 kMemoryPluginID = 0x4344424Du; // 'CDBM'
void noopPurgeCallback(void*, csSDK_uint32) {}

struct OsMem {
    double privateMB = 0.0;
    double workingSetMB = 0.0;
    double peakWorkingSetMB = 0.0;
};

OsMem readOsMemory() {
    PROCESS_MEMORY_COUNTERS_EX pmc{};
    pmc.cb = sizeof(pmc);
    OsMem out;
    if (GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&pmc), sizeof(pmc))) {
        constexpr double kMB = 1024.0 * 1024.0;
        out.privateMB = double(pmc.PrivateUsage) / kMB;
        out.workingSetMB = double(pmc.WorkingSetSize) / kMB;
        out.peakWorkingSetMB = double(pmc.PeakWorkingSetSize) / kMB;
    }
    return out;
}

std::string formatMemoryStats(const Host& host) {
    const OsMem os = readOsMemory();
    constexpr double kMB = 1024.0 * 1024.0;
    json::Object out;
    out.real("privateMB", os.privateMB)
        .real("workingSetMB", os.workingSetMB)
        .real("peakWorkingSetMB", os.peakWorkingSetMB)
        .boolean("memorySuiteAcquired", host.memory != nullptr)
        .integer("memorySuiteVersion", host.memoryVersion)
        .real("reservedMB", double(host.reservedBytes) / kMB)
        .integer("phantomBlocks", int64_t(host.phantomBlocks.size()))
        .real("phantomMB", double(host.phantomBytes) / kMB);
    if (host.memory && host.memory->GetMemoryManagerSize) {
        csSDK_uint64 mmSize = 0;
        const prSuiteError err = host.memory->GetMemoryManagerSize(&mmSize);
        if (err == suiteError_NoError) {
            out.integer("memoryManagerBytes", int64_t(mmSize))
                .real("memoryManagerMB", double(mmSize) / kMB);
        } else {
            out.null("memoryManagerBytes").integer("memoryManagerError", int64_t(err));
        }
    } else {
        out.null("memoryManagerBytes");
    }
    return out.done();
}

std::string memoryStats(Host& host, const json::Args&) {
    return formatMemoryStats(host);
}

std::string memoryReserve(Host& host, const json::Args& args) {
    if (!host.memory) refuse("unavailable", "Premiere Memory Manager Suite was not acquired");
    const int64_t mb = required<int64_t>(args, "mb");
    if (mb < 0 || mb > 65536) refuse("bad_request", "mb must be 0 to 65536");
    const std::string before = formatMemoryStats(host);
    const int64_t targetBytes = mb * 1024LL * 1024LL;
    const int64_t delta = targetBytes - host.reservedBytes;
    prSuiteError err = suiteError_NoError;
    const char* method = "none";
    if (host.memoryVersion >= kPrSDKMemoryManagerSuiteVersion4 && host.memory->AdjustReservedMemorySize) {
        method = "AdjustReservedMemorySize";
        err = host.memory->AdjustReservedMemorySize(kMemoryPluginID, delta);
    } else if (host.memory->ReserveMemory) {
        method = "ReserveMemory";
        const csSDK_uint32 clamped = targetBytes > int64_t(UINT32_MAX) ? UINT32_MAX : csSDK_uint32(targetBytes);
        err = host.memory->ReserveMemory(kMemoryPluginID, clamped);
    } else {
        refuse("unavailable", "MemoryManagerSuite has no reserve function");
    }
    if (err != suiteError_NoError)
        throw Failure{"sdk_error", std::string(method) + " failed", SPErr(err)};
    host.reservedBytes = targetBytes;
    return json::Object()
        .str("method", method)
        .integer("deltaBytes", delta)
        .raw("before", before)
        .raw("after", formatMemoryStats(host))
        .done();
}

std::string memoryBalloon(Host& host, const json::Args& args) {
    if (!host.memory) refuse("unavailable", "Premiere Memory Manager Suite was not acquired");
    if (!host.memory->AddBlock || !host.memory->RemoveBlock)
        refuse("unavailable", "MemoryManagerSuite lacks AddBlock/RemoveBlock");
    const int64_t mb = required<int64_t>(args, "mb");
    if (mb < 0 || mb > 65536) refuse("bad_request", "mb must be 0 to 65536");
    const int64_t chunkMB = arg<int64_t>(args, "chunk_mb").value_or(256);
    if (chunkMB < 1 || chunkMB > 4096) refuse("bad_request", "chunk_mb must be 1 to 4096");
    const std::string before = formatMemoryStats(host);
    for (csSDK_uint32 id : host.phantomBlocks) host.memory->RemoveBlock(id);
    host.phantomBlocks.clear();
    host.phantomBytes = 0;
    int64_t remaining = mb;
    while (remaining > 0) {
        const int64_t thisMB = std::min(remaining, chunkMB);
        const csSDK_size_t bytes = csSDK_size_t(thisMB) * 1024ULL * 1024ULL;
        csSDK_uint32 id = 0;
        const prSuiteError err = host.memory->AddBlock(bytes, noopPurgeCallback, nullptr, &id);
        if (err != suiteError_NoError)
            throw Failure{"sdk_error", "AddBlock failed", SPErr(err)};
        if (host.memory->TouchBlock) host.memory->TouchBlock(id);
        host.phantomBlocks.push_back(id);
        host.phantomBytes += int64_t(bytes);
        remaining -= thisMB;
    }
    return json::Object()
        .raw("before", before)
        .raw("after", formatMemoryStats(host))
        .done();
}

std::string memoryTrim(Host& host, const json::Args&) {
    const std::string before = formatMemoryStats(host);
    const BOOL ok = EmptyWorkingSet(GetCurrentProcess());
    return json::Object()
        .boolean("emptyWorkingSetOk", ok != FALSE)
        .raw("before", before)
        .raw("after", formatMemoryStats(host))
        .done();
}

struct Verb {
    const char* name;
    std::string (*run)(Host&, const json::Args&);
    const char* args;
};
const Verb kVerbs[] = {
    {"host.info", hostInfo, ""},
    {"cmd.list", commandList, "offset limit"},
    {"cmd.run", commandRun, "context command"},
    {"mixer.list", mixerList, ""},
    {"mixer.get", mixerGet, "channel"},
    {"mixer.set", mixerSet, "channel clip_mixer_mode offset select select_next select_prev track_controls_mode mute solo record fader to delta"},
    {"mixer.meters", mixerMeters, "channel"},
    {"mixer.components", mixerComponents, "channel start count"},
    {"mixer.component_get", mixerComponentGet, "channel component param"},
    {"mixer.component_set", mixerComponentSet, "channel component bypass param value spin"},
    {"mixer.automation", mixerAutomation, "channel mode"},
    {"lumetri.list", lumetriList, ""},
    {"lumetri.get", lumetriGet, "parameter menu"},
    {"lumetri.set", lumetriSet, "parameter menu delta to mode"},
    {"lumetri.reset", lumetriReset, "parameter menu"},
    {"colorgrade.info", colorgradeInfo, ""},
    {"colorgrade.list", colorgradeList, "operation module"},
    {"colorgrade.get", colorgradeGet, "parameter zone"},
    {"colorgrade.set", colorgradeSet, "parameter zone delta to toggle_bypass"},
    {"colorgrade.reset", colorgradeReset, "parameter zone"},
    {"transport.get", transportGet, ""},
    {"transport.do", transportDo, "action ticks ticks_per_revolution shuttle"},
    {"marker.list", markerList, ""},
    {"marker.goto", markerGoto, "index"},
    {"memory.stats", memoryStats, ""},
    {"memory.reserve", memoryReserve, "mb"},
    {"memory.balloon", memoryBalloon, "mb chunk_mb"},
    {"memory.trim", memoryTrim, ""},
    {"batch", nullptr, ""},
};

const Verb* findVerb(const std::string& name) {
    const auto it = std::find_if(std::begin(kVerbs), std::end(kVerbs), [&](const Verb& v) { return name == v.name; });
    return it == std::end(kVerbs) ? nullptr : it;
}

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

enum class JobState { Pending, Running, Done, Expired };
struct Job {
    json::Request request;
    const Verb* verb = nullptr;
    std::vector<const Verb*> opVerbs;
    std::atomic<JobState> state{JobState::Pending};
    std::string reply;
    bool claim(JobState from, JobState to) { return state.compare_exchange_strong(from, to); }
};

class Bridge {
public:
    Host host;

    SPErr start(ADOBESDK_ControlSurfaceHostRef ref) {
        SPErr error = host.attach(ref);
        if (error != kSPNoError) return error;
        pipe = CreateNamedPipeA(pipePath.c_str(), PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 64 * 1024, 64 * 1024, 0, nullptr);
        if (pipe == INVALID_HANDLE_VALUE) { trace("pipe_create_failed", long(GetLastError())); return kSPBadParameterError; }
        eventPipe = CreateNamedPipeA(eventPipePath.c_str(), PIPE_ACCESS_OUTBOUND | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS, 1, 64 * 1024, 0, 0, nullptr);
        if (eventPipe == INVALID_HANDLE_VALUE) {
            trace("event_pipe_create_failed", long(GetLastError()));
            CloseHandle(pipe); pipe = INVALID_HANDLE_VALUE;
            return kSPBadParameterError;
        }
        stopEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        ioEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        eventIoEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        if (!stopEvent || !ioEvent || !eventIoEvent) return kSPOutOfMemoryError;
        try {
            worker = std::thread([this] {
                try { serve(); } catch (...) { trace("pipe_thread_failed"); }
            });
            eventWorker = std::thread([this] {
                try { serveEvents(); } catch (...) { trace("event_thread_failed"); }
            });
        } catch (...) { return kSPOutOfMemoryError; }
        return kSPNoError;
    }

    void stop() {
        {
            std::lock_guard<std::mutex> lock(mutex);
            stopping = true;
        }
        {
            std::lock_guard<std::mutex> elock(eventMutex);
        }
        wake.notify_all();
        eventWake.notify_all();
        if (stopEvent) SetEvent(stopEvent);
        if (worker.joinable()) worker.join();
        if (eventWorker.joinable()) eventWorker.join();
        if (pipe != INVALID_HANDLE_VALUE) CloseHandle(pipe);
        if (eventPipe != INVALID_HANDLE_VALUE) CloseHandle(eventPipe);
        if (ioEvent) CloseHandle(ioEvent);
        if (eventIoEvent) CloseHandle(eventIoEvent);
        if (stopEvent) CloseHandle(stopEvent);
        pipe = eventPipe = INVALID_HANDLE_VALUE;
        ioEvent = eventIoEvent = stopEvent = nullptr;
        {
            std::lock_guard<std::mutex> lock(mutex);
            queue.clear();
            queued = false;
        }
        {
            std::lock_guard<std::mutex> lock(eventMutex);
            eventQueue.clear();
        }
        const auto deadline = std::chrono::steady_clock::now() + kFence;
        bool fenced = ticksIn == 0;
        while (!fenced && std::chrono::steady_clock::now() < deadline) {
            Sleep(1);
            fenced = ticksIn == 0;
        }
        if (!fenced) { fenceExpired = true; trace("fence_expired", ticksIn); }
        else if (!fenceExpired) host.release();
    }

    void tick() {
        const int inFlight = ++ticksIn;
        const Leave leave{ticksIn};
        for (int most = maxConcurrentTicks; inFlight > most && !maxConcurrentTicks.compare_exchange_weak(most, inFlight);) {}
        if (stopping || !queued) return;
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

    void pushEvent(std::string jsonLine, bool isTime = false, const std::string& timeKey = {}) noexcept {
        try {
            if (stopping) return;
            std::lock_guard<std::mutex> lock(eventMutex);
            if (isTime) {
                if (timeKey == lastTimeKey) return;
                lastTimeKey = timeKey;
            }
            if (eventQueue.size() >= kMaxEventQueue) eventQueue.pop_front();
            eventQueue.push_back(std::move(jsonLine));
            eventWake.notify_one();
        } catch (...) { }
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

    HANDLE pipe = INVALID_HANDLE_VALUE, eventPipe = INVALID_HANDLE_VALUE;
    HANDLE stopEvent = nullptr, ioEvent = nullptr, eventIoEvent = nullptr;
    std::thread worker, eventWorker;
    std::mutex mutex;
    std::condition_variable wake;
    std::mutex eventMutex;
    std::condition_variable eventWake;
    std::deque<std::string> eventQueue;
    std::string lastTimeKey;
    std::atomic<bool> stopping{false};
    std::atomic<int> ticksIn{0};
    std::deque<std::shared_ptr<Job>> queue;
    std::atomic<bool> queued{false};

    std::string runBatch(const Job& job) {
        const size_t total = job.request.ops.size();
        std::vector<std::string> results;
        results.reserve(total);
        for (size_t idx = 0; idx < total; ++idx) {
            try {
                results.push_back(job.opVerbs[idx]->run(host, job.request.ops[idx].args));
            } catch (const Failure& f) {
                json::Object err;
                err.integer("index", int64_t(idx)).str("code", f.code);
                if (f.sdk) err.integer("sdk", *f.sdk); else err.null("sdk");
                err.str("message", f.message);
                return json::Object().integer("completed", int64_t(idx)).integer("total", int64_t(total))
                    .raw("results", json::array(results)).raw("error", err.done()).done();
            }
        }
        return json::Object().integer("completed", int64_t(total)).integer("total", int64_t(total))
            .raw("results", json::array(results)).null("error").done();
    }

    std::string run(const Job& job) noexcept {
        const auto& id = job.request.id;
        try {
            try {
                if (job.verb->run == nullptr) return reply(id, runBatch(job));
                return reply(id, job.verb->run(host, job.request.args));
            }
            catch (const Failure& failure) { return reply(id, failure); }
            catch (const std::exception& error) { return reply(id, Failure{"internal", error.what(), std::nullopt}); }
            catch (...) { return reply(id, Failure{"internal", "unknown exception", std::nullopt}); }
        } catch (...) { return "{\"id\":null,\"ok\":false,\"error\":{\"code\":\"internal\",\"sdk\":null,\"message\":\"reply failed\"}}"; }
    }

    Io finishOn(HANDLE h, OVERLAPPED& io, BOOL started, DWORD* bytes) {
        if (!started && GetLastError() != ERROR_IO_PENDING) return Io::Failed;
        const HANDLE events[] = {io.hEvent, stopEvent};
        if (WaitForMultipleObjects(2, events, FALSE, INFINITE) == WAIT_OBJECT_0)
            return GetOverlappedResult(h, &io, bytes, FALSE) ? Io::Done : Io::Failed;
        CancelIoEx(h, &io);
        GetOverlappedResult(h, &io, bytes, TRUE);
        return Io::Stopped;
    }

    OVERLAPPED overlapped(HANDLE ev) {
        ResetEvent(ev);
        OVERLAPPED io{};
        io.hEvent = ev;
        return io;
    }

    bool writeLine(HANDLE h, HANDLE ev, const std::string& line) {
        const std::string data = line + '\n';
        OVERLAPPED io = overlapped(ev);
        DWORD written = 0;
        const BOOL started = WriteFile(h, data.data(), DWORD(data.size()), nullptr, &io);
        return finishOn(h, io, started, &written) == Io::Done && written == data.size();
    }

    void serveEvents() {
        for (;;) {
            OVERLAPPED io = overlapped(eventIoEvent);
            DWORD ignored = 0;
            const BOOL started = ConnectNamedPipe(eventPipe, &io);
            const Io result = !started && GetLastError() == ERROR_PIPE_CONNECTED ? Io::Done : finishOn(eventPipe, io, started, &ignored);
            if (result == Io::Stopped) return;
            if (result == Io::Done) {
                for (;;) {
                    std::string line;
                    {
                        std::unique_lock<std::mutex> lock(eventMutex);
                        eventWake.wait(lock, [&] { return stopping || !eventQueue.empty(); });
                        if (stopping) return;
                        line = std::move(eventQueue.front());
                        eventQueue.pop_front();
                    }
                    if (!writeLine(eventPipe, eventIoEvent, line)) break;
                    if (stopping) return;
                }
            }
            DisconnectNamedPipe(eventPipe);
            if (result == Io::Failed && WaitForSingleObject(stopEvent, 50) == WAIT_OBJECT_0) return;
        }
    }

    void serve() {
        for (;;) {
            OVERLAPPED io = overlapped(ioEvent);
            DWORD ignored = 0;
            const BOOL started = ConnectNamedPipe(pipe, &io);
            const Io result = !started && GetLastError() == ERROR_PIPE_CONNECTED ? Io::Done : finishOn(pipe, io, started, &ignored);
            if (result == Io::Stopped) return;
            if (result == Io::Done && !serveClient()) return;
            DisconnectNamedPipe(pipe);
            if (result == Io::Failed && WaitForSingleObject(stopEvent, 50) == WAIT_OBJECT_0) return;
        }
    }

    bool serveClient() {
        std::string buffer;
        bool skipping = false;
        char chunk[4096];
        for (;;) {
            for (size_t end; (end = buffer.find('\n')) != std::string::npos;) {
                std::string line = buffer.substr(0, end);
                buffer.erase(0, end + 1);
                if (skipping) { skipping = false; continue; }
                if (!line.empty() && line.back() == '\r') line.pop_back();
                if (line.empty()) continue;
                const bool sent = writeLine(pipe, ioEvent, answer(line));
                if (stopping) return false;
                if (!sent) return true;
            }
            if (buffer.size() > kMaxLine) {
                buffer.clear();
                if (!skipping && !writeLine(pipe, ioEvent, reply("", Failure{"bad_request", "a request line is longer than " + std::to_string(kMaxLine) + " bytes", std::nullopt})))
                    return !stopping;
                skipping = true;
            }
            if (stopping) return false;
            OVERLAPPED io = overlapped(ioEvent);
            DWORD read = 0;
            const BOOL started = ReadFile(pipe, chunk, sizeof chunk, nullptr, &io);
            const Io result = finishOn(pipe, io, started, &read);
            if (result == Io::Stopped) return false;
            if (result == Io::Failed || read == 0) return true;
            buffer.append(chunk, read);
        }
    }

    std::string answer(const std::string& line) {
        auto job = std::make_shared<Job>();
        json::Parser parser(line);
        const auto& id = job->request.id;
        if (!parser.request(job->request)) return reply(id, Failure{"bad_request", parser.message(), std::nullopt});
        const Verb* verb = findVerb(job->request.verb);
        if (!verb) return reply(id, Failure{"unknown_verb", "no verb " + job->request.verb, std::nullopt});
        if (job->request.verb == "batch") {
            if (!job->request.args.empty())
                return reply(id, Failure{"bad_request", "batch takes ops, not args", std::nullopt});
            if (job->request.ops.empty() || job->request.ops.size() > kMaxBatchOps)
                return reply(id, Failure{"bad_request", "batch requires 1 to 64 ops", std::nullopt});
            job->opVerbs.reserve(job->request.ops.size());
            for (const auto& op : job->request.ops) {
                if (op.verb == "batch")
                    return reply(id, Failure{"bad_request", "batch cannot be nested", std::nullopt});
                const Verb* ov = findVerb(op.verb);
                if (!ov) return reply(id, Failure{"unknown_verb", "no verb " + op.verb, std::nullopt});
                for (const auto& entry : op.args)
                    if (!accepts(*ov, entry.first))
                        return reply(id, Failure{"bad_request", ov->name + std::string(" takes no argument ") + entry.first, std::nullopt});
                job->opVerbs.push_back(ov);
            }
        } else {
            if (!job->request.ops.empty())
                return reply(id, Failure{"bad_request", verb->name + std::string(" takes no ops"), std::nullopt});
            for (const auto& entry : job->request.args)
                if (!accepts(*verb, entry.first))
                    return reply(id, Failure{"bad_request", verb->name + std::string(" takes no argument ") + entry.first, std::nullopt});
        }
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
        return reply(id, Failure{"still_running", (stopping ? std::string("the bridge is disconnecting")
            : "the request passed its " + std::to_string(timeout) + " ms timeout") + " while running in the host; it may still finish", std::nullopt});
    }
};

struct Instance { Bridge* bridge = nullptr; };
std::vector<Instance*> instances;
std::atomic<Bridge*> live{nullptr};

void emitEvent(std::string line, bool isTime = false, const std::string& timeKey = {}) noexcept {
    if (Bridge* b = live.load()) b->pushEvent(std::move(line), isTime, timeKey);
}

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
        if (error != kSPNoError) { bridge->stop(); return error; }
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

template<class Ref> SPErr surfaceRef(ADOBESDK_ControlSurfaceRef ref, Ref* out) {
    if (!ref || !out) return kSPBadParameterError;
    *out = reinterpret_cast<Ref>(ref);
    return kSPNoError;
}
template<class... Ignored> SPErr ignore(Ignored...) { return kSPNoError; }

// Transport callbacks -> B10 event stream
template<const char* Name> SPErr onTransportBool(ADOBESDK_ControlSurfaceTransportRef, ADOBESDK_Boolean state) {
    emitEvent(json::Object().str("event", "transport.state").str("state", Name).boolean("value", state != 0).done());
    return kSPNoError;
}
constexpr char kEvStop[] = "stop", kEvPlay[] = "play", kEvRecord[] = "record", kEvRewind[] = "rewind",
               kEvForward[] = "forward", kEvCycle[] = "cycle", kEvPause[] = "pause";
SPErr onTimeDisplay(ADOBESDK_ControlSurfaceTransportRef, uint32_t mode, const ADOBESDK_String* str) {
    const std::string t = readHostString(str);
    emitEvent(json::Object().str("event", "transport.time").integer("mode", mode).str("time", t).done(),
        true, std::to_string(mode) + "|" + t);
    return kSPNoError;
}

// Mixer callbacks -> B10 event stream
SPErr onMixerChannelState(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t idx, ADOBESDK_Boolean state) {
    emitEvent(json::Object().str("event", "mixer.state").integer("channel", id).integer("index", idx).boolean("value", state != 0).done());
    return kSPNoError;
}
SPErr onMixerAutomation(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_ControlSurfaceChannelID id, ADOBESDK_ControlSurfaceAutomationMode mode) {
    emitEvent(json::Object().str("event", "mixer.automation").integer("channel", id).integer("mode", mode).done());
    return kSPNoError;
}
SPErr onMixerBypass(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, ADOBESDK_Boolean bypass) {
    emitEvent(json::Object().str("event", "mixer.component_bypass").integer("channel", id).integer("component", comp).boolean("bypass", bypass != 0).done());
    return kSPNoError;
}
SPErr onMixerParam(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t param, float value) {
    emitEvent(json::Object().str("event", "mixer.component_param").integer("channel", id).integer("component", comp).integer("param", param).real("value", value).done());
    return kSPNoError;
}

// Lumetri callbacks -> B10 event stream
SPErr onLumetriMode(ADOBESDK_ControlSurfaceLumetriRef, uint32_t mode) {
    emitEvent(json::Object().str("event", "lumetri.mode").integer("mode", mode).done());
    return kSPNoError;
}
SPErr onLumetriParam(ADOBESDK_ControlSurfaceLumetriRef, const ADOBESDK_String* id, float value) {
    emitEvent(json::Object().str("event", "lumetri.param").str("parameter", readHostString(id)).real("value", value).done());
    return kSPNoError;
}
SPErr onLumetriMenu(ADOBESDK_ControlSurfaceLumetriRef, const ADOBESDK_String* id, const ADOBESDK_String* disp) {
    emitEvent(json::Object().str("event", "lumetri.menu").str("menu", readHostString(id)).str("value", readHostString(disp)).done());
    return kSPNoError;
}
SPErr onLumetriAll(ADOBESDK_ControlSurfaceLumetriRef) {
    emitEvent(json::Object().str("event", "lumetri.all_changed").done());
    return kSPNoError;
}

// ColorGrade callbacks -> B10 event stream
SPErr onCgParam(ADOBESDK_ControlSurfaceColorGradeRef, const ADOBESDK_String* id, uint32_t zone, float value) {
    emitEvent(json::Object().str("event", "colorgrade.param").str("parameter", readHostString(id)).integer("zone", zone).real("value", value).done());
    return kSPNoError;
}
SPErr onCgBypass(ADOBESDK_ControlSurfaceColorGradeRef, const ADOBESDK_String* id, uint32_t zone, ADOBESDK_Boolean bypass) {
    emitEvent(json::Object().str("event", "colorgrade.bypass").str("parameter", readHostString(id)).integer("zone", zone).boolean("bypass", bypass != 0).done());
    return kSPNoError;
}
SPErr onCgZone(ADOBESDK_ControlSurfaceColorGradeRef, uint32_t zoneType, uint32_t activeZone) {
    emitEvent(json::Object().str("event", "colorgrade.zone").integer("zoneType", zoneType).integer("zone", activeZone).done());
    return kSPNoError;
}
SPErr onCgOp(ADOBESDK_ControlSurfaceColorGradeRef, uint32_t opType) {
    emitEvent(json::Object().str("event", "colorgrade.operation").integer("operation", opType).done());
    return kSPNoError;
}
SPErr onCgClip(ADOBESDK_ControlSurfaceColorGradeRef) {
    emitEvent(json::Object().str("event", "colorgrade.clip_changed").done());
    return kSPNoError;
}

SPErr buttonCount(ADOBESDK_ControlSurfaceCommandRef, uint32_t* out) {
    if (!out) return kSPBadParameterError;
    *out = 0;
    return kSPNoError;
}
SPErr buttonID(ADOBESDK_ControlSurfaceCommandRef, uint32_t, ADOBESDK_String*) { return kSPBadParameterError; }
SPErr buttonName(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, ADOBESDK_String*) { return kSPBadParameterError; }
SPErr setButton(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, const ADOBESDK_String*, const ADOBESDK_String*) { return kSPBadParameterError; }
SPErr getButton(ADOBESDK_ControlSurfaceCommandRef, const ADOBESDK_String*, ADOBESDK_String*, ADOBESDK_String*) { return kSPBadParameterError; }
SPErr maxChannelStrips(ADOBESDK_ControlSurfaceMixerRef, uint32_t* out) { *out = kADOBESDK_ControlSurfaceChannelChannelCount_Indeterminate; return kSPNoError; }
SPErr masterAsRegular(ADOBESDK_ControlSurfaceMixerRef, ADOBESDK_Boolean* out) { *out = kAdobesdk_False; return kSPNoError; }

ADOBESDK_ControlSurfaceCommandSuite1 commandSuite = {buttonCount, buttonID, buttonName, setButton, getButton};
ADOBESDK_ControlSurfaceTransportSuite1 transportSuite = {
    onTransportBool<kEvStop>, onTransportBool<kEvPlay>, onTransportBool<kEvRecord>,
    onTransportBool<kEvRewind>, onTransportBool<kEvForward>, onTransportBool<kEvCycle>,
    onTransportBool<kEvPause>, onTimeDisplay
};
ADOBESDK_ControlSurfaceMixerSuite2 mixerSuite = {
    maxChannelStrips, ignore, ignore, onMixerChannelState, onMixerAutomation,
    ignore, ignore, ignore, onMixerBypass, onMixerParam, masterAsRegular
};
ADOBESDK_ControlSurfaceMarkerSuite1 markerSuite = {ignore, ignore};
ADOBESDK_ControlSurfaceLumetriSuite1 lumetriSuite = {onLumetriMode, onLumetriParam, onLumetriMenu, onLumetriAll};
ADOBESDK_ControlSurfaceColorGradeSuite1 colorGradeSuite = {onCgParam, onCgBypass, onCgZone, onCgOp, onCgClip};
ADOBESDK_ControlSurfaceSuite3 surfaceSuite = {
    configID, flags, surfaceRef<ADOBESDK_ControlSurfaceTransportRef>, surfaceRef<ADOBESDK_ControlSurfaceMixerRef>,
    surfaceRef<ADOBESDK_ControlSurfaceMarkerRef>, surfaceRef<ADOBESDK_ControlSurfaceCommandRef>, update,
    surfaceRef<ADOBESDK_ControlSurfaceLumetriRef>, surfaceRef<ADOBESDK_ControlSurfaceColorGradeRef>
};
ADOBESDK_ControlSurfacePluginSuite1 pluginSuite = {
    connect, disconnect, pluginID, displayName, getSettings, setSettings, hasDialog, dialog, focus, focus
};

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
    char evName[256]{};
    const DWORD evLen = GetEnvironmentVariableA("CUTDECK_NATIVE_EVENTS_PIPE", evName, sizeof evName);
    eventPipePath = evLen && evLen < sizeof evName ? std::string("\\\\.\\pipe\\") + evName : (pipePath + "Events");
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
        {kADOBESDK_ControlSurfaceColorGradeSuite, 1, &colorGradeSuite},
        {kADOBESDK_ControlSurfaceSuite, 3, &surfaceSuite},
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
