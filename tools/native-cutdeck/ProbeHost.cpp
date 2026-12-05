// Loads the real compiled plugin against a synthetic SDK host, not Premiere, and drives it over the
// real named pipe.
//   CutDeckBridgeHarness <plugin.acsrf> <scratch>                 every scenario; prints PASS lines
//   CutDeckBridgeHarness <plugin.acsrf> <scratch> <case>...       only the named held-verb cases, or tick-path
//   CutDeckBridgeHarness serve <plugin.acsrf> <scratch> <seconds> ticks every 10 ms for tests/test_native_bridge.py
//   CutDeckBridgeHarness perf <plugin.acsrf> <scratch> <ticks>    time each empty-queue Update, 10 ms apart
// CUTDECK_NATIVE_PIPE must name a test pipe, and TMP points at the scratch folder, so nothing reaches
// a running Premiere.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <Windows.h>
#include <timeapi.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstring>
#include <functional>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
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
#pragma comment(lib, "winmm.lib")

namespace {
std::string scenario;
std::wstring pipePath;
std::map<std::string, int> acquisitions;  // "<suite>#<version>" -> outstanding count
std::map<std::string, const void*> registrations;
int liveStrings = 0, lists = 0;
int emptyDisposals = 0;                  // DisposeString calls on a string the host never filled
std::vector<std::string> calls;          // host functions the plugin called, with their arguments
std::map<std::string, SPErr> faults;     // host function name -> error it returns
DWORD hostThread = 0;
std::atomic<DWORD> secondHost{0};
std::atomic<int> offThread{0};           // SDK calls made on a thread other than the host's
// Freed suites are poisoned: once the plugin releases the host suite (stop() releases it last) or
// the string suite, the fake host serves no call into it and counts each one.
std::atomic<bool> hostReleased{false}, stringsReleased{false};
std::atomic<int> afterRelease{0};
std::atomic<const char*> hold{nullptr};
HANDLE held = nullptr, gate = nullptr;

void check(bool condition, const std::string& message) { if (!condition) throw std::runtime_error(scenario + ": " + message); }
bool contains(const std::string& text, const std::string& part) { return text.find(part) != std::string::npos; }
bool onHostThread() { return GetCurrentThreadId() == hostThread || GetCurrentThreadId() == secondHost; }
bool called(const std::string& call) { return std::find(calls.begin(), calls.end(), call) != calls.end(); }
std::string number(double value) { char text[32]; snprintf(text, sizeof text, "%g", value); return text; }

SPErr enter(const std::string& call) {
    if (hostReleased) { ++afterRelease; return kSPBadParameterError; }
    if (!onHostThread()) { ++offThread; return kSPBadParameterError; }
    calls.push_back(call);
    const char* name = hold;
    if (name && call == name && hold.compare_exchange_strong(name, nullptr)) {
        SetEvent(held);
        WaitForSingleObject(gate, INFINITE);
        if (hostReleased) { ++afterRelease; return kSPBadParameterError; }
    }
    const auto fault = faults.find(call.substr(0, call.find('(')));
    return fault == faults.end() ? kSPNoError : fault->second;
}

SPErr allocate(const ADOBESDK_UTF8Char* text, ADOBESDK_String* out) {
    if (stringsReleased) { ++afterRelease; return kSPBadParameterError; }
    if (!onHostThread()) ++offThread;
    out->opaque[0] = reinterpret_cast<int64_t>(new std::string(reinterpret_cast<const char*>(text)));
    ++liveStrings;
    return kSPNoError;
}
SPErr give(const std::string& text, ADOBESDK_String* out) { return allocate(reinterpret_cast<const ADOBESDK_UTF8Char*>(text.c_str()), out); }
SPErr dispose(const ADOBESDK_String* value) {
    if (stringsReleased) { ++afterRelease; return kSPBadParameterError; }
    if (!value->opaque[0]) { ++emptyDisposals; return kSPNoError; }
    delete reinterpret_cast<std::string*>(value->opaque[0]);
    --liveStrings;
    return kSPNoError;
}
SPErr copyString(const ADOBESDK_String* value, ADOBESDK_UTF8Char* out, uint32_t* count) {
    if (stringsReleased) { ++afterRelease; return kSPBadParameterError; }
    const std::string text = value->opaque[0] ? *reinterpret_cast<std::string*>(value->opaque[0]) : "";
    const uint32_t needed = static_cast<uint32_t>(text.size()) + 1;
    if (*count < needed) { *count = needed; return kADOBESDK_Error_StringBufferTooSmall; }
    memcpy(out, text.c_str(), needed);
    *count = needed;
    return kSPNoError;
}
std::string text(const ADOBESDK_String* value) { return value && value->opaque[0] ? *reinterpret_cast<std::string*>(value->opaque[0]) : ""; }

// The synthetic command table. Rows 3 to 8 are the ones the cmd.list and cmd.run checks name.
struct Row { const char* context; const char* contextName; std::string command, name; };
Row commandRow(uint32_t index) {
    switch (index) {
        case 3: return {"global", "Application", "cmd.sequence.razorateditline.all", "Add Edit to All Tracks"};
        case 4: return {"global", "Application", "cmd.edit.undo", "Undo"};
        case 5: return {"global", "Application", "cmd.file.exportmedia", "Export Media..."};
        case 6: return {"global", "Application", "cmd.file.exit", "Exit"};
        case 7: return {"global", "Application", "cmd.clip.speed", "Speed/Duration\xE2\x80\xA6"};
        case 8: return {"context.timeline", "Timeline", "cmd.timeline.label", "Label \xE0\xB8\x81"};
        default: return {"context.timeline", "Timeline", "test.command." + std::to_string(index), std::string(280, 'x') + "\n\"\\"};
    }
}
SPErr commandCount(ADOBESDK_ControlSurfaceHostCommandRef, uint32_t* out) { *out = 130; return enter("GetCommandCount"); }
SPErr getCommand(ADOBESDK_ControlSurfaceHostCommandRef, uint32_t index, ADOBESDK_String* context, ADOBESDK_String* contextName,
                 ADOBESDK_String* command, ADOBESDK_String* name) {
    if (SPErr error = enter("GetCommand(" + std::to_string(index) + ")")) return error;
    const Row row = commandRow(index);
    give(row.context, context); give(row.contextName, contextName); give(row.command, command); give(row.name, name);
    return kSPNoError;
}
SPErr execute(ADOBESDK_ControlSurfaceHostCommandRef, const ADOBESDK_String* context, const ADOBESDK_String* command) {
    return enter("ExecuteCommand(" + text(context) + "," + text(command) + ")");
}

struct Channel {
    const char* name; uint32_t flags; float fader; bool states[3];
    uint32_t automationMode; bool compBypass; float compParam;
};
std::map<ADOBESDK_ControlSurfaceChannelID, Channel> channels;
const ADOBESDK_ControlSurfaceChannelID kChannelIDs[] = {11, 12, 13};
ADOBESDK_ControlSurfaceChannelID selectedChannel = 11;
bool clipMixerMode = false;
uint32_t trackControlsMode = 0;
void resetMixer() {
    channels = {
        {11, {"Audio 1", kADOBESDK_ControlSurfaceChannelFlag_HasMute | kADOBESDK_ControlSurfaceChannelFlag_HasSolo | kADOBESDK_ControlSurfaceChannelFlag_HasRecord, 0.f, {}, 1, false, 0.5f}},
        {12, {"Audio 2", kADOBESDK_ControlSurfaceChannelFlag_HasMute | kADOBESDK_ControlSurfaceChannelFlag_HasSolo | kADOBESDK_ControlSurfaceChannelFlag_IsAudioClip, -6.f, {}, 0, true, 0.25f}},
        {13, {"Bus \xE0\xB8\x81", kADOBESDK_ControlSurfaceChannelFlag_HasMute | kADOBESDK_ControlSurfaceChannelFlag_IsBus, 0.f, {}, 2, false, 0.75f}},
        {99, {"Master", kADOBESDK_ControlSurfaceChannelFlag_IsMaster, 0.f, {}, 0, false, 0.f}},
    };
    selectedChannel = 11;
    clipMixerMode = false;
    trackControlsMode = 0;
}
SPErr setClipMode(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_Boolean mode) { clipMixerMode = mode; return enter("SetClipMixerMode(" + std::to_string(mode) + ")"); }
SPErr getClipMode(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_Boolean* out) { *out = clipMixerMode; return enter("GetClipMixerMode"); }
SPErr channelCount(ADOBESDK_ControlSurfaceHostMixerRef, uint32_t* out) { *out = 3; return enter("GetChannelCount"); }
SPErr channelForIndex(ADOBESDK_ControlSurfaceHostMixerRef, uint32_t index, ADOBESDK_ControlSurfaceChannelID* out) {
    *out = kChannelIDs[index];
    return enter("GetChannelIDForIndex(" + std::to_string(index) + ")");
}
SPErr masterChannel(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID* out) { *out = 99; return enter("GetMasterChannelID"); }
SPErr setState(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t index, ADOBESDK_Boolean value) {
    channels.at(id).states[index] = value;
    return enter("SetChannelState(" + std::to_string(id) + "," + std::to_string(index) + "," + std::to_string(value) + ")");
}
SPErr getState(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t index, ADOBESDK_Boolean* out) {
    *out = channels.at(id).states[index];
    return enter("GetChannelState(" + std::to_string(id) + "," + std::to_string(index) + ")");
}
SPErr channelFlags(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t* out) { *out = channels.at(id).flags; return enter("GetChannelFlags(" + std::to_string(id) + ")"); }
SPErr selectChannel(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id) { selectedChannel = id; return enter("SetSelectedChannelID(" + std::to_string(id) + ")"); }
SPErr selected(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID* out) { *out = selectedChannel; return enter("GetSelectedChannelID"); }
SPErr addOffset(ADOBESDK_ControlSurfaceHostMixerRef, int32_t offset) { return enter("AddChannelOffset(" + std::to_string(offset) + ")"); }
SPErr setFader(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, float db) {
    channels.at(id).fader = db;
    return enter("SetChannelFaderValue(" + std::to_string(id) + "," + number(db) + ")");
}
SPErr getFader(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, float* out) { *out = channels.at(id).fader; return enter("GetChannelFaderValue(" + std::to_string(id) + ")"); }
SPErr channelName(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t length, ADOBESDK_String* out) {
    if (SPErr error = enter("GetChannelName(" + std::to_string(id) + "," + std::to_string(length) + ")")) return error;
    return give(channels.at(id).name, out);
}
SPErr selectNextChannel(ADOBESDK_ControlSurfaceHostMixerRef) {
    for (size_t i = 0; i < std::size(kChannelIDs); ++i)
        if (kChannelIDs[i] == selectedChannel) { selectedChannel = kChannelIDs[(i + 1) % std::size(kChannelIDs)]; break; }
    return enter("SelectNextChannel");
}
SPErr selectPrevChannel(ADOBESDK_ControlSurfaceHostMixerRef) {
    for (size_t i = 0; i < std::size(kChannelIDs); ++i)
        if (kChannelIDs[i] == selectedChannel) { selectedChannel = kChannelIDs[(i + std::size(kChannelIDs) - 1) % std::size(kChannelIDs)]; break; }
    return enter("SelectPreviousChannel");
}
SPErr numAudioChannels(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t* out) {
    *out = 2; return enter("GetChannelNumAudioChannels(" + std::to_string(id) + ")");
}
SPErr meterValues(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t n, float* out) {
    for (uint32_t i = 0; i < n; ++i) out[i] = -12.f - float(i) * 3.f;
    return enter("GetChannelMeterValues(" + std::to_string(id) + "," + std::to_string(n) + ")");
}
SPErr hasComponent(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, ADOBESDK_Boolean* out) {
    *out = ADOBESDK_Boolean(comp == kADOBESDK_ControlSurfaceComponentIndex_Insert1 ? kAdobesdk_True : kAdobesdk_False);
    return enter("HasComponent(" + std::to_string(id) + "," + std::to_string(comp) + ")");
}
SPErr componentName(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t len, ADOBESDK_String* out) {
    if (SPErr error = enter("GetComponentName(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(len) + ")")) return error;
    return give("Parametric EQ", out);
}
SPErr setComponentBypass(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, ADOBESDK_Boolean b) {
    channels.at(id).compBypass = b;
    return enter("SetComponentBypass(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(b) + ")");
}
SPErr getComponentBypass(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, ADOBESDK_Boolean* out) {
    *out = channels.at(id).compBypass;
    return enter("GetComponentBypass(" + std::to_string(id) + "," + std::to_string(comp) + ")");
}
SPErr componentParamCount(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t* out) {
    *out = 1; return enter("GetComponentParameterCount(" + std::to_string(id) + "," + std::to_string(comp) + ")");
}
SPErr componentParamName(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t p, uint32_t, ADOBESDK_String* out) {
    if (SPErr error = enter("GetComponentParameterName(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(p) + ")")) return error;
    return give("Gain", out);
}
SPErr componentParamDisplay(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t p, uint32_t, ADOBESDK_String* out) {
    if (SPErr error = enter("GetComponentParameterDisplay(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(p) + ")")) return error;
    return give("0.0 dB", out);
}
SPErr setComponentParamValue(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t p, float v) {
    channels.at(id).compParam = v;
    return enter("SetComponentParameterValue(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(p) + "," + number(v) + ")");
}
SPErr getComponentParamValue(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t p, float* out) {
    *out = channels.at(id).compParam;
    return enter("GetComponentParameterValue(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(p) + ")");
}
SPErr spinComponentParamValue(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, uint32_t comp, uint32_t p, float amt) {
    channels.at(id).compParam += amt;
    return enter("SpinComponentParameterValue(" + std::to_string(id) + "," + std::to_string(comp) + "," + std::to_string(p) + "," + number(amt) + ")");
}
SPErr setAutomationMode(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, ADOBESDK_ControlSurfaceAutomationMode m) {
    channels.at(id).automationMode = m;
    return enter("SetAutomationMode(" + std::to_string(id) + "," + std::to_string(m) + ")");
}
SPErr getAutomationMode(ADOBESDK_ControlSurfaceHostMixerRef, ADOBESDK_ControlSurfaceChannelID id, ADOBESDK_ControlSurfaceAutomationMode* out) {
    *out = channels.at(id).automationMode;
    return enter("GetAutomationMode(" + std::to_string(id) + ")");
}
SPErr setTrackControlsMode(ADOBESDK_ControlSurfaceHostMixerRef, uint32_t mode) {
    trackControlsMode = mode;
    return enter("SetTrackControlsMode(" + std::to_string(mode) + ")");
}

std::map<std::string, float> cgParams;
std::map<std::string, bool> cgBypass;
void resetColorGrade() { cgParams = {{"cg.exposure", 0.25f}}; cgBypass = {{"cg.exposure", false}}; }
SPErr cgActiveOp(ADOBESDK_ControlSurfaceHostColorGradeRef, uint32_t* out) { *out = kADOBESDK_ControlSurfaceColorGradeOperation_Adjust; return enter("GetActiveOperationType"); }
SPErr cgActiveZone(ADOBESDK_ControlSurfaceHostColorGradeRef, uint32_t ztype, uint32_t* out) {
    if (SPErr err = enter("GetActiveZone(" + std::to_string(ztype) + ")")) return err;
    if (ztype == kADOBESDK_ControlSurfaceColorGradeZoneType_Luminance) { *out = kADOBESDK_ControlSurfaceColorGradeZone_Global; return kSPNoError; }
    return kSPBadParameterError;
}
SPErr cgFloatCount(ADOBESDK_ControlSurfaceHostColorGradeRef, uint32_t op, uint32_t mod, uint32_t* out) {
    *out = 1; return enter("GetFloatParameterCount(" + std::to_string(op) + "," + std::to_string(mod) + ")");
}
SPErr cgFloatParam(ADOBESDK_ControlSurfaceHostColorGradeRef, uint32_t op, uint32_t mod, uint32_t idx,
    ADOBESDK_String* id, ADOBESDK_String* name, ADOBESDK_String* shortName,
    float* def, float* mn, float* mx, uint32_t* zoneAvail, float* step, uint32_t* dispType) {
    if (SPErr err = enter("GetFloatParameter(" + std::to_string(op) + "," + std::to_string(mod) + "," + std::to_string(idx) + ")")) return err;
    give("cg.exposure", id); give("Exposure", name); give("Exp", shortName);
    *def = 0.f; *mn = -5.f; *mx = 5.f; *zoneAvail = kADOBESDK_ControlSurfaceColorGradeZoneAvailability_All;
    *step = 0.05f; *dispType = kADOBESDK_ControlSurfaceFloatParamDisplayType_Number;
    return kSPNoError;
}
SPErr cgGetFloat(ADOBESDK_ControlSurfaceHostColorGradeRef, const ADOBESDK_String* id, uint32_t zone, float* out) {
    if (SPErr err = enter("GetFloatParameterValue(" + text(id) + "," + std::to_string(zone) + ")")) return err;
    *out = cgParams.at(text(id)); return kSPNoError;
}
SPErr cgChangeFloat(ADOBESDK_ControlSurfaceHostColorGradeRef, const ADOBESDK_String* id, uint32_t zone, float delta, float* out) {
    if (SPErr err = enter("ChangeFloatParameterValue(" + text(id) + "," + std::to_string(zone) + "," + number(delta) + ")")) return err;
    *out = cgParams.at(text(id)) += delta; return kSPNoError;
}
SPErr cgResetFloat(ADOBESDK_ControlSurfaceHostColorGradeRef, const ADOBESDK_String* id, uint32_t zone, float* out) {
    if (SPErr err = enter("ResetFloatParameter(" + text(id) + "," + std::to_string(zone) + ")")) return err;
    *out = cgParams.at(text(id)) = 0.f; return kSPNoError;
}
SPErr cgGetBypass(ADOBESDK_ControlSurfaceHostColorGradeRef, const ADOBESDK_String* id, uint32_t zone, ADOBESDK_Boolean* out) {
    if (SPErr err = enter("GetParameterBypass(" + text(id) + "," + std::to_string(zone) + ")")) return err;
    *out = cgBypass.at(text(id)); return kSPNoError;
}
SPErr cgToggleBypass(ADOBESDK_ControlSurfaceHostColorGradeRef, const ADOBESDK_String* id, uint32_t zone, ADOBESDK_Boolean* out) {
    if (SPErr err = enter("ToggleParameterBypass(" + text(id) + "," + std::to_string(zone) + ")")) return err;
    bool& b = cgBypass.at(text(id)); b = !b; *out = b; return kSPNoError;
}

std::map<std::string, float> parameters;
const char* const kLooks[] = {"None", "SL BLUE"};
int look = 0;
void resetLumetri() { parameters = {{"basic.exposure", 0.5f}, {"basic.contrast", 0.f}}; look = 0; }
SPErr parameterCount(ADOBESDK_ControlSurfaceHostLumetriRef, uint32_t* out) { *out = 2; return enter("GetParameterCount"); }
SPErr parameter(ADOBESDK_ControlSurfaceHostLumetriRef, uint32_t index, ADOBESDK_String* id, ADOBESDK_String* name, float* minimum, float* maximum) {
    if (SPErr error = enter("GetParameter(" + std::to_string(index) + ")")) return error;
    give(index ? "basic.contrast" : "basic.exposure", id);
    give(index ? "Contrast" : "Exposure", name);
    *minimum = index ? -100.f : -4.f;
    *maximum = index ? 100.f : 4.f;
    return kSPNoError;
}
SPErr parameterValue(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, float* out) {
    if (SPErr error = enter("GetParameterValue(" + text(id) + ")")) return error;
    *out = parameters.at(text(id));
    return kSPNoError;
}
SPErr changeParameter(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, float delta, float* out) {
    if (SPErr error = enter("ChangeParameterValue(" + text(id) + "," + number(delta) + ")")) return error;
    *out = parameters.at(text(id)) += delta;
    return kSPNoError;
}
SPErr resetParameter(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, float* out) {
    if (SPErr error = enter("ResetParameter(" + text(id) + ")")) return error;
    *out = parameters.at(text(id)) = 0.f;
    return kSPNoError;
}
SPErr menuCount(ADOBESDK_ControlSurfaceHostLumetriRef, uint32_t* out) { *out = 1; return enter("GetMenuCount"); }
SPErr menu(ADOBESDK_ControlSurfaceHostLumetriRef, uint32_t index, ADOBESDK_String* id, ADOBESDK_String* name) {
    if (SPErr error = enter("GetMenu(" + std::to_string(index) + ")")) return error;
    give("creative.look", id);
    return give("Look", name);
}
SPErr menuValue(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, ADOBESDK_String* out) {
    if (SPErr error = enter("GetMenuValue(" + text(id) + ")")) return error;
    return give(kLooks[look], out);
}
SPErr changeMenu(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, int32_t delta, ADOBESDK_String* out) {
    if (SPErr error = enter("ChangeMenuValue(" + text(id) + "," + std::to_string(delta) + ")")) return error;
    look = std::clamp(look + delta, 0, 1);
    return give(kLooks[look], out);
}
SPErr resetMenu(ADOBESDK_ControlSurfaceHostLumetriRef, const ADOBESDK_String* id, ADOBESDK_String* out) {
    if (SPErr error = enter("ResetMenu(" + text(id) + ")")) return error;
    look = 0;
    return give(kLooks[look], out);
}
SPErr setMode(ADOBESDK_ControlSurfaceHostLumetriRef, uint32_t mode, uint32_t* out) { *out = mode; return enter("SetMode(" + std::to_string(mode) + ")"); }

// The synthetic transport: every action only records its name.
template<const char* Name> SPErr action(ADOBESDK_ControlSurfaceHostTransportRef) { return enter(Name); }
#define TRANSPORT_ACTION(name) constexpr char k##name[] = #name;
TRANSPORT_ACTION(BeginRewind) TRANSPORT_ACTION(EndRewind) TRANSPORT_ACTION(BeginForward) TRANSPORT_ACTION(EndForward)
TRANSPORT_ACTION(Stop) TRANSPORT_ACTION(Play) TRANSPORT_ACTION(Record) TRANSPORT_ACTION(Pause) TRANSPORT_ACTION(ToggleCycle)
TRANSPORT_ACTION(GotoPrevious) TRANSPORT_ACTION(GotoNext) TRANSPORT_ACTION(GotoStart)
TRANSPORT_ACTION(ShuttleLeft) TRANSPORT_ACTION(ShuttleStop) TRANSPORT_ACTION(ShuttleRight)
SPErr jog(ADOBESDK_ControlSurfaceHostTransportRef, float ticks, float perRevolution, ADOBESDK_Boolean shuttle) {
    return enter("JogDial(" + number(ticks) + "," + number(perRevolution) + "," + std::to_string(shuttle) + ")");
}
SPErr timeDisplay(ADOBESDK_ControlSurfaceHostTransportRef, uint32_t* mode, uint32_t length, ADOBESDK_String* out) {
    if (SPErr error = enter("GetTimeDisplayString(" + std::to_string(length) + ")")) return error;
    *mode = kADOBESDK_ControlSurfaceTimeDisplayMode_SMPTE;
    return give("00:00:04:00", out);
}
template<bool Value> SPErr state(ADOBESDK_ControlSurfaceHostTransportRef, ADOBESDK_Boolean* out) { *out = Value; return enter("TransportState"); }

std::vector<std::string> markers = {"Intro", "\xE0\xB8\x81 marker"};
SPErr markerCount(ADOBESDK_ControlSurfaceHostMarkerRef, uint32_t* out) { *out = uint32_t(markers.size()); return enter("GetMarkerCount"); }
SPErr markerName(ADOBESDK_ControlSurfaceHostMarkerRef, uint32_t index, uint32_t length, ADOBESDK_String* out) {
    if (SPErr error = enter("GetMarkerName(" + std::to_string(index) + "," + std::to_string(length) + ")")) return error;
    return give(markers.at(index), out);
}
SPErr gotoMarker(ADOBESDK_ControlSurfaceHostMarkerRef, uint32_t index) { return enter("GotoMarker(" + std::to_string(index) + ")"); }

ADOBESDK_StringSuite1 stringSuite{};
SPSuitesSuite suitesSuite{};
ADOBESDK_ControlSurfaceHostSuite3 hostSuite{};
ADOBESDK_ControlSurfaceHostCommandSuite1 commandSuite{};
ADOBESDK_ControlSurfaceHostMixerSuite1 mixerSuite{};
ADOBESDK_ControlSurfaceHostLumetriSuite1 lumetriSuite{};
ADOBESDK_ControlSurfaceHostTransportSuite1 transportSuite{};
ADOBESDK_ControlSurfaceHostMarkerSuite1 markerSuite{};
ADOBESDK_ControlSurfaceHostColorGradeSuite1 colorGradeSuite{};

template<class Ref> SPErr hostRef(const char* name, void* suite, Ref* out) {
    if (SPErr error = enter(name)) return error;
    *out = reinterpret_cast<Ref>(suite);
    return kSPNoError;
}
SPErr commandRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostCommandRef* out) { return hostRef("GetCommandRef", &commandSuite, out); }
SPErr mixerRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostMixerRef* out) { return hostRef("GetMixerRef", &mixerSuite, out); }
SPErr lumetriRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostLumetriRef* out) { return hostRef("GetLumetriRef", &lumetriSuite, out); }
SPErr transportRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostTransportRef* out) { return hostRef("GetTransportRef", &transportSuite, out); }
SPErr markerRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostMarkerRef* out) { return hostRef("GetMarkerRef", &markerSuite, out); }
SPErr colorGradeRef(ADOBESDK_ControlSurfaceHostRef, ADOBESDK_ControlSurfaceHostColorGradeRef* out) { return hostRef("GetColorGradeRef", &colorGradeSuite, out); }
SPErr appMode(ADOBESDK_ControlSurfaceHostRef, uint32_t* out) { *out = kADOBESDK_ControlSurfaceAppMode_Color; return enter("GetAppMode"); }

SPErr allocateList(SPStringPoolRef, SPPluginListRef, SPSuiteListRef* out) { *out = reinterpret_cast<SPSuiteListRef>(new int(1)); ++lists; return kSPNoError; }
SPErr freeList(SPSuiteListRef ref) { delete reinterpret_cast<int*>(ref); --lists; registrations.clear(); return kSPNoError; }
SPErr addSuite(SPSuiteListRef, SPPluginRef, const char* name, int version, int, const void* methods, SPSuiteRef* out) {
    registrations[std::string(name) + "#" + std::to_string(version)] = methods;
    *out = reinterpret_cast<SPSuiteRef>(&suitesSuite);
    return kSPNoError;
}
SPErr acquire(const char* name, int version, const void** out) {
    *out = nullptr;
    const std::string suite = name;
    if (scenario == "startup-failure" && suite == kSPSuitesSuite) return kSPCantAcquirePluginError;
    if (suite == kADOBESDK_ControlSurfaceHostSuite && (scenario == "host-failure" || (scenario == "host-v1" && version > 1))) return kSPCantAcquirePluginError;
    const std::map<std::string, const void*> offered = {
        {kADOBESDK_StringSuite, &stringSuite}, {kSPSuitesSuite, &suitesSuite}, {kADOBESDK_ControlSurfaceHostSuite, &hostSuite},
        {kADOBESDK_ControlSurfaceHostCommandSuite, &commandSuite}, {kADOBESDK_ControlSurfaceHostMixerSuite, &mixerSuite},
        {kADOBESDK_ControlSurfaceHostLumetriSuite, &lumetriSuite}, {kADOBESDK_ControlSurfaceHostTransportSuite, &transportSuite},
        {kADOBESDK_ControlSurfaceHostMarkerSuite, &markerSuite}, {kADOBESDK_ControlSurfaceHostColorGradeSuite, &colorGradeSuite}};
    const auto found = offered.find(suite);
    if (found == offered.end()) return kSPCantAcquirePluginError;
    *out = found->second;
    ++acquisitions[suite + "#" + std::to_string(version)];
    if (suite == kADOBESDK_ControlSurfaceHostSuite) hostReleased = false;
    if (suite == kADOBESDK_StringSuite) stringsReleased = false;
    return kSPNoError;
}
SPErr release(const char* name, int version) {
    if (--acquisitions[std::string(name) + "#" + std::to_string(version)] == 0) {
        if (std::string(name) == kADOBESDK_ControlSurfaceHostSuite) hostReleased = true;
        if (std::string(name) == kADOBESDK_StringSuite) stringsReleased = true;
    }
    return kSPNoError;
}

void installFakes(SPBasicSuite& basic) {
    stringSuite.AllocateFromUTF8 = allocate; stringSuite.DisposeString = dispose; stringSuite.CopyToUTF8String = copyString;
    suitesSuite.AllocateSuiteList = allocateList; suitesSuite.FreeSuiteList = freeList; suitesSuite.AddSuite = addSuite;
    hostSuite.GetCommandRef = commandRef; hostSuite.GetMixerRef = mixerRef; hostSuite.GetLumetriRef = lumetriRef;
    hostSuite.GetTransportRef = transportRef; hostSuite.GetMarkerRef = markerRef;
    hostSuite.GetColorGradeRef = colorGradeRef; hostSuite.GetAppMode = appMode;
    commandSuite.GetCommandCount = commandCount; commandSuite.GetCommand = getCommand; commandSuite.ExecuteCommand = execute;
    mixerSuite.SetClipMixerMode = setClipMode; mixerSuite.GetClipMixerMode = getClipMode; mixerSuite.GetChannelCount = channelCount;
    mixerSuite.GetChannelIDForIndex = channelForIndex; mixerSuite.GetMasterChannelID = masterChannel;
    mixerSuite.SetChannelState = setState; mixerSuite.GetChannelState = getState; mixerSuite.GetChannelFlags = channelFlags;
    mixerSuite.SetSelectedChannelID = selectChannel; mixerSuite.GetSelectedChannelID = selected;
    mixerSuite.SelectNextChannel = selectNextChannel; mixerSuite.SelectPreviousChannel = selectPrevChannel;
    mixerSuite.AddChannelOffset = addOffset;
    mixerSuite.SetChannelFaderValue = setFader; mixerSuite.GetChannelFaderValue = getFader;
    mixerSuite.GetChannelNumAudioChannels = numAudioChannels; mixerSuite.GetChannelMeterValues = meterValues;
    mixerSuite.GetChannelName = channelName;
    mixerSuite.HasComponent = hasComponent; mixerSuite.GetComponentName = componentName;
    mixerSuite.SetComponentBypass = setComponentBypass; mixerSuite.GetComponentBypass = getComponentBypass;
    mixerSuite.GetComponentParameterCount = componentParamCount; mixerSuite.GetComponentParameterName = componentParamName;
    mixerSuite.GetComponentParameterDisplay = componentParamDisplay;
    mixerSuite.SetComponentParameterValue = setComponentParamValue; mixerSuite.GetComponentParameterValue = getComponentParamValue;
    mixerSuite.SpinComponentParameterValue = spinComponentParamValue;
    mixerSuite.SetAutomationMode = setAutomationMode; mixerSuite.GetAutomationMode = getAutomationMode;
    mixerSuite.SetTrackControlsMode = setTrackControlsMode;
    colorGradeSuite.GetActiveOperationType = cgActiveOp; colorGradeSuite.GetActiveZone = cgActiveZone;
    colorGradeSuite.GetFloatParameterCount = cgFloatCount; colorGradeSuite.GetFloatParameter = cgFloatParam;
    colorGradeSuite.GetFloatParameterValue = cgGetFloat; colorGradeSuite.ChangeFloatParameterValue = cgChangeFloat;
    colorGradeSuite.ResetFloatParameter = cgResetFloat; colorGradeSuite.GetParameterBypass = cgGetBypass;
    colorGradeSuite.ToggleParameterBypass = cgToggleBypass;
    lumetriSuite.GetParameterCount = parameterCount; lumetriSuite.GetParameter = parameter; lumetriSuite.GetParameterValue = parameterValue;
    lumetriSuite.ChangeParameterValue = changeParameter; lumetriSuite.ResetParameter = resetParameter; lumetriSuite.GetMenuCount = menuCount;
    lumetriSuite.GetMenu = menu; lumetriSuite.GetMenuValue = menuValue; lumetriSuite.ChangeMenuValue = changeMenu;
    lumetriSuite.ResetMenu = resetMenu; lumetriSuite.SetMode = setMode;
    transportSuite.BeginRewind = action<kBeginRewind>; transportSuite.EndRewind = action<kEndRewind>;
    transportSuite.BeginForward = action<kBeginForward>; transportSuite.EndForward = action<kEndForward>;
    transportSuite.Stop = action<kStop>; transportSuite.Play = action<kPlay>; transportSuite.Record = action<kRecord>;
    transportSuite.Pause = action<kPause>; transportSuite.ToggleCycle = action<kToggleCycle>;
    transportSuite.GotoPrevious = action<kGotoPrevious>; transportSuite.GotoNext = action<kGotoNext>; transportSuite.GotoStart = action<kGotoStart>;
    transportSuite.ShuttleLeft = action<kShuttleLeft>; transportSuite.ShuttleStop = action<kShuttleStop>; transportSuite.ShuttleRight = action<kShuttleRight>;
    transportSuite.JogDial = jog; transportSuite.GetTimeDisplayString = timeDisplay;
    transportSuite.GetRecordState = state<false>; transportSuite.GetStopState = state<true>;
    transportSuite.GetPlayState = state<false>; transportSuite.GetSoloState = state<false>;
    markerSuite.GetMarkerCount = markerCount; markerSuite.GetMarkerName = markerName; markerSuite.GotoMarker = gotoMarker;
    basic.AcquireSuite = acquire;
    basic.ReleaseSuite = release;
}

void clean() {
    check(afterRelease == 0, std::to_string(afterRelease) + " calls reached a suite after the plugin released it");
    check(offThread == 0, std::to_string(offThread) + " SDK calls ran off the host thread");
    check(liveStrings == 0, std::to_string(liveStrings) + " SDK strings leaked");
    check(emptyDisposals == 0, std::to_string(emptyDisposals) + " strings the host never filled were disposed");
    check(lists == 0, "suite list leaked");
    for (const auto& entry : acquisitions) check(entry.second == 0, "suite acquisitions unbalanced for " + entry.first);
}

// A pipe client, as the Python helper is: open, one line out, one line back.
HANDLE openPipe() {
    for (int attempt = 0; attempt < 50; ++attempt) {
        HANDLE pipe = CreateFileW(pipePath.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
        if (pipe != INVALID_HANDLE_VALUE || GetLastError() != ERROR_PIPE_BUSY) return pipe;
        WaitNamedPipeW(pipePath.c_str(), 100);
    }
    return INVALID_HANDLE_VALUE;
}
bool sendLine(HANDLE pipe, const std::string& line) {
    const std::string data = line + '\n';
    DWORD written = 0;
    return WriteFile(pipe, data.data(), DWORD(data.size()), &written, nullptr) && written == data.size();
}
std::string readLine(HANDLE pipe) {
    std::string data;
    char chunk[4096];
    DWORD read = 0;
    while (data.find('\n') == std::string::npos && ReadFile(pipe, chunk, sizeof chunk, &read, nullptr) && read) data.append(chunk, read);
    return data.substr(0, data.find('\n'));
}
bool pipeExists() {
    HANDLE pipe = CreateFileW(pipePath.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, 0, nullptr);
    if (pipe != INVALID_HANDLE_VALUE) { CloseHandle(pipe); return true; }
    return GetLastError() != ERROR_FILE_NOT_FOUND;
}

// Runs a client on its own thread so this thread can be Premiere's host thread.
class Client {
    std::thread thread;
    std::atomic<bool> finished{false};
public:
    std::string reply, failure;
    Client(const std::string& line, bool readOnly = false) {
        thread = std::thread([this, line, readOnly] {
            HANDLE pipe = openPipe();
            if (pipe == INVALID_HANDLE_VALUE) failure = "could not open the pipe: " + std::to_string(GetLastError());
            else {
                if (!readOnly && !sendLine(pipe, line)) failure = "could not write the request";
                else reply = readLine(pipe);
                CloseHandle(pipe);
            }
            finished = true;
        });
    }
    ~Client() { if (thread.joinable()) thread.join(); }
    bool done() const { return finished; }
    std::string join() { thread.join(); check(failure.empty(), failure); return reply; }
};

struct Plugin {
    ADOBESDK_ControlSurfacePluginFuncs funcs{};
    const ADOBESDK_ControlSurfacePluginSuite1* plugin = nullptr;
    const ADOBESDK_ControlSurfaceSuite3* surface = nullptr;
    ADOBESDK_ControlSurfacePluginRef instance = nullptr;
    ADOBESDK_ControlSurfaceRef ref = nullptr;
    bool shut = false;

    template<class T> const T* registered(const char* name, int version) {
        const auto found = registrations.find(std::string(name) + "#" + std::to_string(version));
        check(found != registrations.end(), std::string("plugin did not register ") + name + " " + std::to_string(version));
        return static_cast<const T*>(found->second);
    }
    void start() {
        check(funcs.Startup() == kSPNoError, "Startup failed");
        plugin = registered<ADOBESDK_ControlSurfacePluginSuite1>(kADOBESDK_ControlSurfacePluginSuite, 1);
        surface = registered<ADOBESDK_ControlSurfaceSuite3>(kADOBESDK_ControlSurfaceSuite, 3);
        check(registered<ADOBESDK_ControlSurfaceSuite3>(kADOBESDK_ControlSurfaceSuite, 2) == surface, "surface suite 2 differs");
        check(registered<ADOBESDK_ControlSurfaceSuite3>(kADOBESDK_ControlSurfaceSuite, 1) == surface, "surface suite 1 differs");
        check(funcs.CreatePluginInstance(&instance) == kSPNoError && instance, "CreatePluginInstance failed");
    }
    SPErr connect() {
        ref = nullptr;
        return plugin->Connect(instance, reinterpret_cast<ADOBESDK_ControlSurfaceHostRef>(&hostSuite), &ref);
    }
    void tick() { check(surface->Update(ref) == kSPNoError, "Update failed"); }
    void stop() {
        check(plugin->Disconnect(instance) == kSPNoError, "Disconnect failed");
        check(funcs.DeletePluginInstance(instance) == kSPNoError, "DeletePluginInstance failed");
        check(funcs.Shutdown() == kSPNoError, "Shutdown failed");
    }
    std::string call(const std::string& line) {
        Client client(line);
        while (!client.done()) { tick(); Sleep(1); }
        return client.join();
    }
};

void expectOk(const std::string& reply, const std::vector<std::string>& parts, const std::string& request) {
    check(contains(reply, "\"ok\":true"), "not ok: " + request + " -> " + reply);
    for (const auto& part : parts) check(contains(reply, part), "missing " + part + " in " + reply);
}
void expectError(const std::string& reply, const std::string& code, const std::string& request) {
    check(contains(reply, "\"ok\":false") && contains(reply, "\"code\":\"" + code + "\""), "wanted " + code + ": " + request + " -> " + reply);
}

struct Case { std::string request; std::vector<std::string> reply, calls, absent; };

void verbs(Plugin& p) {
    const std::vector<Case> cases = {
        {R"({"id":"a1","verb":"host.info"})",
         {R"("id":"a1")", R"("plugin":"CutDeck Bridge")", R"("version":"0.2.0")", R"("hostSuiteVersion":3)", R"("appMode":1)",
          R"("maxConcurrentTicks":1)", R"("tableHash":")", R"("denyHash":")", R"("eventPipe":")",
          R"("suites":{"command":true,"mixer":true,"lumetri":true,"transport":true,"marker":true,"colorgrade":true})"}, {"GetAppMode"}},
        {R"({"id":"a2","verb":"cmd.list","args":{"offset":2,"limit":3}})",
         {R"("total":130,"offset":2)", R"({"index":2,"contextID":"context.timeline")",
          R"({"index":4,"contextID":"global","contextName":"Application","commandID":"cmd.edit.undo","commandName":"Undo"})"},
         {"GetCommandCount", "GetCommand(2)", "GetCommand(4)"}, {"GetCommand(5)", "GetCommand(1)"}},
        {R"({"id":"a3","verb":"cmd.list","args":{"offset":8,"limit":2}})",
         {"\"commandName\":\"Label \xE0\xB8\x81\"", R"(xx\u000a\"\\"})"}, {"GetCommand(9)"}},
        {R"({"id":"a4","verb":"cmd.run","args":{"context":"global","command":"cmd.sequence.razorateditline.all"}})",
         {R"("status":"dispatched")", R"("commandName":"Add Edit to All Tracks")"}, {"ExecuteCommand(global,cmd.sequence.razorateditline.all)"}},
        {R"({"id":"a6","verb":"host.info","timeout_ms":99999})", {R"("id":"a6")"}, {"GetAppMode"}},
        {R"({"id":"a5","verb":"cmd.run","args":{"context":"global","command":"cmd.edit.undo"}})",
         {R"("status":"dispatched")"}, {"ExecuteCommand(global,cmd.edit.undo)"}},
        {R"({"id":"m1","verb":"mixer.list"})",
         {R"("clipMixerMode":false,"master":99,"selected":11)", R"({"index":0,"id":11,"name":"Audio 1","flags":7})",
          "{\"index\":2,\"id\":13,\"name\":\"Bus \xE0\xB8\x81\""}, {"GetChannelIDForIndex(2)", "GetChannelName(13,256)"}},
        {R"({"id":"m2","verb":"mixer.get","args":{"channel":12}})",
         {R"("id":12,"name":"Audio 2")", R"("fader":-6)", R"("mute":false,"solo":false,"record":null)"},
         {"GetChannelState(12,0)", "GetChannelState(12,1)"}, {"GetChannelState(12,2)"}},
        {R"({"id":"m3","verb":"mixer.set","args":{"channel":12,"mute":true}})", {R"("status":"dispatched","id":12,"mute":true)"}, {"SetChannelState(12,0,1)"}, {"GetChannelState(12,0)"}},
        {R"({"id":"m4","verb":"mixer.set","args":{"channel":11,"fader":-3.5}})", {R"("fader":-3.5)"}, {"SetChannelFaderValue(11,-3.5)"}, {"GetChannelFaderValue(11)"}},
        {R"({"id":"m5","verb":"mixer.set","args":{"clip_mixer_mode":true}})", {R"("clipMixerMode":true)"}, {"SetClipMixerMode(1)"}},
        {R"({"id":"m6","verb":"mixer.set","args":{"select":13}})", {R"("selected":13)"}, {"SetSelectedChannelID(13)"}},
        {R"({"id":"m6b","verb":"mixer.set","args":{"select_next":true}})", {R"("action":"select_next")"}, {"SelectNextChannel"}},
        {R"({"id":"m6c","verb":"mixer.set","args":{"select_prev":true}})", {R"("action":"select_prev")"}, {"SelectPreviousChannel"}},
        {R"({"id":"m6d","verb":"mixer.set","args":{"track_controls_mode":2}})", {R"("trackControlsMode":2)"}, {"SetTrackControlsMode(2)"}},
        {R"({"id":"m6e","verb":"mixer.set","args":{"channel":11,"to":-2.0}})", {R"("fader":-2)"}, {"SetChannelFaderValue(11,-2)"}},
        {R"({"id":"m6f","verb":"mixer.set","args":{"channel":11,"delta":1.5}})", {R"("fader":-0.5)"}, {"GetChannelFaderValue(11)", "SetChannelFaderValue(11,-0.5)"}},
        {R"({"id":"mm1","verb":"mixer.meters","args":{"channel":11}})", {R"("channels":2,"levels":[-12,-15])"}, {"GetChannelNumAudioChannels(11)", "GetChannelMeterValues(11,2)"}},
        {R"({"id":"mc1","verb":"mixer.components","args":{"channel":11,"start":101,"count":2}})", {R"("name":"Parametric EQ","bypass":false,"paramCount":1)"}, {"HasComponent(11,101)"}},
        {R"({"id":"mc2","verb":"mixer.component_get","args":{"channel":11,"component":101,"param":0}})", {R"("name":"Gain","display":"0.0 dB","value":0.5)"}, {"GetComponentParameterValue(11,101,0)"}},
        {R"({"id":"mc3","verb":"mixer.component_set","args":{"channel":11,"component":101,"bypass":true}})", {R"("bypass":true)"}, {"SetComponentBypass(11,101,1)"}},
        {R"({"id":"mc4","verb":"mixer.component_set","args":{"channel":11,"component":101,"param":0,"value":0.8}})", {R"("value":0.8)"}, {"SetComponentParameterValue(11,101,0,0.8)"}},
        {R"({"id":"mc5","verb":"mixer.component_set","args":{"channel":11,"component":101,"param":0,"spin":0.1}})", {R"("spin":0.1)"}, {"SpinComponentParameterValue(11,101,0,0.1)"}},
        {R"({"id":"ma1","verb":"mixer.automation","args":{"channel":11}})", {R"("mode":1)"}, {"GetAutomationMode(11)"}},
        {R"({"id":"ma2","verb":"mixer.automation","args":{"channel":11,"mode":3}})", {R"("mode":3)"}, {"SetAutomationMode(11,3)"}},
        {R"({"id":"m7","verb":"mixer.set","args":{"offset":-2}})", {R"("offsetAdded":-2)"}, {"AddChannelOffset(-2)"}},
        {R"({"id":"l1","verb":"lumetri.list"})",
         {R"({"id":"basic.exposure","name":"Exposure","min":-4,"max":4})", R"("menus":[{"id":"creative.look","name":"Look"}])"}, {"GetParameter(1)", "GetMenu(0)"}},
        {R"({"id":"l2","verb":"lumetri.get","args":{"parameter":"basic.exposure"}})", {R"("value":0.5)"}, {"GetParameterValue(basic.exposure)"}},
        {R"({"id":"l3","verb":"lumetri.get","args":{"menu":"creative.look"}})", {R"("value":"None")"}, {"GetMenuValue(creative.look)"}},
        {R"({"id":"l4","verb":"lumetri.set","args":{"parameter":"basic.exposure","delta":0.25}})", {R"("value":0.75)"}, {"ChangeParameterValue(basic.exposure,0.25)"}},
        {R"({"id":"l4b","verb":"lumetri.set","args":{"parameter":"basic.exposure","to":1.25}})", {R"("value":1.25)"}, {"GetParameterValue(basic.exposure)", "ChangeParameterValue(basic.exposure,0.5)"}},
        {R"({"id":"cg1","verb":"colorgrade.info"})", {R"("operation":1,"luminanceZone":1,"hueZone":null)"}, {"GetActiveOperationType", "GetActiveZone(0)", "GetActiveZone(1)"}},
        {R"({"id":"cg2","verb":"colorgrade.list","args":{"operation":1,"module":0}})", {R"({"id":"cg.exposure","name":"Exposure","shortName":"Exp")"}, {"GetFloatParameterCount(1,0)", "GetFloatParameter(1,0,0)"}},
        {R"({"id":"cg3","verb":"colorgrade.get","args":{"parameter":"cg.exposure","zone":1}})", {R"("value":0.25,"bypass":false)"}, {"GetFloatParameterValue(cg.exposure,1)", "GetParameterBypass(cg.exposure,1)"}},
        {R"({"id":"cg4","verb":"colorgrade.set","args":{"parameter":"cg.exposure","zone":1,"to":1.5}})", {R"("value":1.5)"}, {"ChangeFloatParameterValue(cg.exposure,1,1.25)"}},
        {R"({"id":"cg5","verb":"colorgrade.set","args":{"parameter":"cg.exposure","zone":1,"toggle_bypass":true}})", {R"("bypass":true)"}, {"ToggleParameterBypass(cg.exposure,1)"}},
        {R"({"id":"cg6","verb":"colorgrade.reset","args":{"parameter":"cg.exposure","zone":1}})", {R"("value":0)"}, {"ResetFloatParameter(cg.exposure,1)"}},
        {R"({"id":"b1","verb":"batch","ops":[{"verb":"mixer.get","args":{"channel":12}},{"verb":"transport.do","args":{"action":"play"}}]})",
         {R"("completed":2,"total":2)", R"("error":null)"}, {"GetChannelFaderValue(12)", "Play"}},
        {R"({"id":"b2","verb":"batch","ops":[{"verb":"transport.do","args":{"action":"stop"}},{"verb":"cmd.run","args":{"context":"global","command":"cmd.file.exit"}}]})",
         {R"("completed":1,"total":2)", R"("index":1,"code":"denied")"}, {"Stop"}},
        {R"({"id":"l5","verb":"lumetri.set","args":{"menu":"creative.look","delta":1}})", {R"("value":"SL BLUE")"}, {"ChangeMenuValue(creative.look,1)"}},
        {R"({"id":"l6","verb":"lumetri.set","args":{"mode":3}})", {R"("mode":3)"}, {"SetMode(3)"}},
        {R"({"id":"l7","verb":"lumetri.reset","args":{"parameter":"basic.exposure"}})", {R"("value":0)"}, {"ResetParameter(basic.exposure)"}},
        {R"({"id":"l8","verb":"lumetri.reset","args":{"menu":"creative.look"}})", {R"("value":"None")"}, {"ResetMenu(creative.look)"}},
        {R"({"id":"t1","verb":"transport.get"})",
         {R"("play":false,"stop":true,"record":false,"solo":false,"timeDisplayMode":2,"time":"00:00:04:00")"}, {"GetTimeDisplayString(64)"}},
        {R"({"id":"t2","verb":"transport.do","args":{"action":"jog","ticks":-12,"ticks_per_revolution":360,"shuttle":true}})",
         {R"("status":"dispatched","action":"jog")"}, {"JogDial(-12,360,1)"}},
        {R"({"id":"k1","verb":"marker.list"})", {"{\"index\":1,\"name\":\"\xE0\xB8\x81 marker\"}"}, {"GetMarkerName(1,256)"}},
        {R"({"id":"k2","verb":"marker.goto","args":{"index":1}})", {R"("status":"dispatched","index":1)"}, {"GotoMarker(1)"}},
        {R"({"id":"ก\"x😀","verb":"host.info","timeout_ms":5000})", {"\"id\":\"\xE0\xB8\x81\\\"x\xF0\x9F\x98\x80\""}, {}},
    };
    std::vector<Case> all = cases;
    const std::pair<const char*, const char*> actions[] = {
        {"play", "Play"}, {"stop", "Stop"}, {"pause", "Pause"}, {"record", "Record"}, {"toggle_cycle", "ToggleCycle"},
        {"goto_start", "GotoStart"}, {"goto_previous", "GotoPrevious"}, {"goto_next", "GotoNext"},
        {"shuttle_left", "ShuttleLeft"}, {"shuttle_stop", "ShuttleStop"}, {"shuttle_right", "ShuttleRight"},
        {"rewind_begin", "BeginRewind"}, {"rewind_end", "EndRewind"}, {"forward_begin", "BeginForward"}, {"forward_end", "EndForward"}};
    for (const auto& [name, function] : actions)
        all.push_back({std::string(R"({"id":"ta","verb":"transport.do","args":{"action":")") + name + "\"}}", {R"("status":"dispatched")"}, {function}});
    for (const auto& c : all) {
        calls.clear();
        const std::string reply = p.call(c.request);
        expectOk(reply, c.reply, c.request);
        for (const auto& call : c.calls) check(called(call), c.request + " did not call " + call);
        for (const auto& call : c.absent) check(!called(call), c.request + " called " + call);
    }
    std::cout << "PASS " << all.size() << " verb requests, each checked against the host call it made\n";
}

void errors(Plugin& p) {
    const std::pair<std::string, std::string> refusals[] = {
        {"not json", "bad_request"},
        {R"({"id":"e1","verb":"host.info","args":{"x":{"y":1}}})", "bad_request"},
        {R"({"id":"e2","verb":"host.info","args":{"x":null}})", "bad_request"},
        {R"({"id":"e3","verb":"host.info","extra":1})", "bad_request"},
        {R"({"id":"e4","verb":"cmd.list","args":{"limit":"3"}})", "bad_request"},
        {R"({"id":"e5","verb":"cmd.list","args":{"bogus":1}})", "bad_request"},
        {R"({"id":"e6","verb":"mixer.get"})", "bad_request"},
        {R"({"id":"e7","verb":"mixer.set","args":{"channel":11,"mute":true,"solo":true}})", "bad_request"},
        {R"({"id":"e8","verb":"host.info","timeout_ms":0})", "bad_request"},
        {R"({"id":"e9","verb":"host.info"} x)", "bad_request"},
        {R"({"id":"e10","verb":"host.info","id":"again"})", "bad_request"},
        {R"({"id":"e11","verb":"cmd.list","args":{"limit":501}})", "bad_request"},
        {R"({"id":"e12","verb":"transport.do","args":{"action":"warp"}})", "bad_request"},
        {R"({"id":"e13","verb":"lumetri.set","args":{"mode":3,"delta":1}})", "bad_request"},
        {R"({"id":"e14","verb":"nope.nope"})", "unknown_verb"},
        {R"({"id":"d1","verb":"cmd.run","args":{"context":"global","command":"cmd.file.exportmedia"}})", "denied"},
        {R"({"id":"d2","verb":"cmd.run","args":{"context":"global","command":"cmd.file.exit"}})", "denied"},
        {R"({"id":"d3","verb":"cmd.run","args":{"context":"global","command":"cmd.clip.speed"}})", "denied"},
        {R"({"id":"d4","verb":"cmd.run","args":{"context":"context.timeline","command":"cmd.edit.undo"}})", "not_found"},
    };
    for (const auto& [request, code] : refusals) {
        calls.clear();
        expectError(p.call(request), code, request);
        for (const auto& call : calls) check(call.rfind("ExecuteCommand", 0) != 0, request + " executed a command");
    }
    check(contains(p.call("not json"), "\"id\":null"), "a request that did not parse must answer id null");

    faults["GetMarkerCount"] = kSPBadParameterError;
    faults["ExecuteCommand"] = kSPUnimplementedError;
    faults["GetMenuValue"] = kSPBadParameterError;
    const std::string markerReply = p.call(R"({"id":"s1","verb":"marker.list"})");
    const std::string run = p.call(R"({"id":"s2","verb":"cmd.run","args":{"context":"global","command":"cmd.edit.undo"}})");
    expectError(p.call(R"({"id":"s3","verb":"lumetri.get","args":{"menu":"creative.look"}})"), "sdk_error", "GetMenuValue failure");
    faults.clear();
    expectError(markerReply, "sdk_error", "marker.list");
    check(contains(markerReply, "\"sdk\":" + std::to_string(kSPBadParameterError)), "SDK error code lost: " + markerReply);
    check(contains(run, "\"sdk\":" + std::to_string(kSPUnimplementedError)) && contains(run, "ExecuteCommand failed"), "SDK error code lost: " + run);

    // An oversized line is refused, and the same connection still serves the next line.
    HANDLE pipe = openPipe();
    check(pipe != INVALID_HANDLE_VALUE, "could not open the pipe");
    std::string first, second;
    std::atomic<bool> finished{false};
    std::thread talk([&] {
        sendLine(pipe, std::string(70000, 'x'));
        first = readLine(pipe);
        sendLine(pipe, R"({"id":"after","verb":"host.info"})");
        second = readLine(pipe);
        finished = true;
    });
    for (int i = 0; i < 5000 && !finished; ++i) { p.tick(); Sleep(1); }
    talk.join();
    CloseHandle(pipe);
    expectError(first, "bad_request", "70000-byte line");
    expectOk(second, {R"("id":"after")"}, "host.info after an oversized line");
    std::cout << "PASS " << std::size(refusals) << " refusals, SDK error codes passed through, oversized line\n";
}

void timeout(Plugin& p) {
    calls.clear();
    Client client(R"({"id":"late","verb":"transport.do","args":{"action":"play"},"timeout_ms":100})");
    const auto began = std::chrono::steady_clock::now();
    while (!client.done()) Sleep(1);
    const auto waited = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - began).count();
    expectError(client.join(), "timeout", "play with no ticks");
    check(waited >= 90 && waited < 2000, "timeout took " + std::to_string(waited) + " ms");
    for (int i = 0; i < 5; ++i) p.tick();
    check(!called("Play"), "an expired request ran when ticks resumed");
    expectOk(p.call(R"({"id":"next","verb":"transport.do","args":{"action":"play"}})"), {}, "play after the timeout");
    check(std::count(calls.begin(), calls.end(), "Play") == 1, "Play ran other than once");
    std::cout << "PASS timeout after " << waited << " ms; the expired request never ran\n";
}

// Disconnect while a client sits idle on the pipe, then reconnect on the same pipe name: with
// FILE_FLAG_FIRST_PIPE_INSTANCE that only succeeds if the old pipe handle was closed.
void disconnectIdle(Plugin& p) {
    Client client("", true);
    Sleep(100);
    const auto began = std::chrono::steady_clock::now();
    check(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed");
    const auto took = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - began).count();
    check(client.join().empty(), "idle client got a reply");
    check(took < 1000, "Disconnect took " + std::to_string(took) + " ms");
    check(!pipeExists(), "pipe still exists after Disconnect");
    check(p.connect() == kSPNoError && p.ref, "reconnect on the same pipe name failed");
    expectOk(p.call(R"({"id":"again","verb":"host.info"})"), {}, "host.info after reconnect");
    std::cout << "PASS Disconnect with an idle client in " << took << " ms; reconnect on the same pipe\n";
}

// A request waits for a tick that never comes, and the host tears the plugin down instead.
void teardownMidRequest(Plugin& p, const char* how) {
    calls.clear();
    Client client(R"({"id":"cut","verb":"transport.do","args":{"action":"play"},"timeout_ms":10000})");
    Sleep(200);
    const auto began = std::chrono::steady_clock::now();
    if (std::string(how) == "Disconnect") check(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed");
    else if (std::string(how) == "DeletePluginInstance") { check(p.funcs.DeletePluginInstance(p.instance) == kSPNoError, "Delete failed"); p.instance = nullptr; }
    else check(p.funcs.Shutdown() == kSPNoError, "Shutdown failed");
    const auto took = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - began).count();
    expectError(client.join(), "shutting_down", std::string(how) + " mid-request");
    check(took < 1000, how + std::string(" took ") + std::to_string(took) + " ms");
    check(!called("Play"), "the request ran during teardown");
    check(!pipeExists(), "pipe still exists after teardown");
    std::cout << "PASS " << how << " mid-request in " << took << " ms; client told shutting_down\n";
}

void pluginSuites(Plugin& p) {
    for (const auto& [name, version] : std::vector<std::pair<const char*, int>>{
             {kADOBESDK_ControlSurfaceCommandSuite, 1}, {kADOBESDK_ControlSurfaceTransportSuite, 1}, {kADOBESDK_ControlSurfaceMixerSuite, 2},
             {kADOBESDK_ControlSurfaceMixerSuite, 1}, {kADOBESDK_ControlSurfaceMarkerSuite, 1}, {kADOBESDK_ControlSurfaceLumetriSuite, 1},
             {kADOBESDK_ControlSurfaceColorGradeSuite, 1}})
        p.registered<void>(name, version);
    ADOBESDK_ControlSurfaceTransportRef transport = nullptr;
    ADOBESDK_ControlSurfaceMixerRef mixer = nullptr;
    ADOBESDK_ControlSurfaceMarkerRef marker = nullptr;
    ADOBESDK_ControlSurfaceCommandRef command = nullptr;
    ADOBESDK_ControlSurfaceLumetriRef lumetri = nullptr;
    ADOBESDK_ControlSurfaceColorGradeRef colorGrade = nullptr;
    check(p.surface->GetTransportRef(p.ref, &transport) == kSPNoError && transport, "no plugin transport ref");
    check(p.surface->GetMixerRef(p.ref, &mixer) == kSPNoError && mixer, "no plugin mixer ref");
    check(p.surface->GetMarkerRef(p.ref, &marker) == kSPNoError && marker, "no plugin marker ref");
    check(p.surface->GetCommandRef(p.ref, &command) == kSPNoError && command, "no plugin command ref");
    check(p.surface->GetLumetriRef(p.ref, &lumetri) == kSPNoError && lumetri, "no plugin Lumetri ref");
    check(p.surface->GetColorGradeRef(p.ref, &colorGrade) == kSPNoError && colorGrade, "no plugin ColorGrade ref");
    // B10: verify event pipe receives plugin callbacks (with time display dedupe).
    const std::wstring evPath = pipePath + L"Events";
    HANDLE evPipe = INVALID_HANDLE_VALUE;
    for (int attempt = 0; attempt < 50 && evPipe == INVALID_HANDLE_VALUE; ++attempt) {
        evPipe = CreateFileW(evPath.c_str(), GENERIC_READ, 0, nullptr, OPEN_EXISTING, 0, nullptr);
        if (evPipe == INVALID_HANDLE_VALUE) Sleep(10);
    }
    check(evPipe != INVALID_HANDLE_VALUE, "could not open event pipe");
    auto* pluginTransport = p.registered<ADOBESDK_ControlSurfaceTransportSuite1>(kADOBESDK_ControlSurfaceTransportSuite, 1);
    auto* pluginCg = p.registered<ADOBESDK_ControlSurfaceColorGradeSuite1>(kADOBESDK_ControlSurfaceColorGradeSuite, 1);
    ADOBESDK_String td{}, cgId{};
    give("00:00:05:00", &td);
    give("cg.exposure", &cgId);
    check(pluginTransport->SetPlayState(transport, kAdobesdk_True) == kSPNoError, "SetPlayState");
    check(pluginTransport->SetTimeDisplay(transport, 2, &td) == kSPNoError, "SetTimeDisplay 1");
    check(pluginTransport->SetTimeDisplay(transport, 2, &td) == kSPNoError, "SetTimeDisplay 2");
    check(pluginCg->FloatParameterValueChanged(colorGrade, &cgId, 1, 0.75f) == kSPNoError, "FloatParameterValueChanged");
    dispose(&td);
    dispose(&cgId);
    const std::string ev1 = [&] {
        std::string buf;
        char chunk[4096];
        DWORD nread = 0;
        while (std::count(buf.begin(), buf.end(), '\n') < 3 && ReadFile(evPipe, chunk, sizeof chunk, &nread, nullptr) && nread)
            buf.append(chunk, nread);
        return buf;
    }();
    CloseHandle(evPipe);
    size_t p1 = ev1.find('\n'), p2 = p1 == std::string::npos ? std::string::npos : ev1.find('\n', p1 + 1),
           p3 = p2 == std::string::npos ? std::string::npos : ev1.find('\n', p2 + 1);
    check(p1 != std::string::npos && p2 != std::string::npos && p3 != std::string::npos, "expected 3 event lines, got: " + ev1);
    const std::string line1 = ev1.substr(0, p1), line2 = ev1.substr(p1 + 1, p2 - p1 - 1), line3 = ev1.substr(p2 + 1, p3 - p2 - 1);
    check(contains(line1, R"("event":"transport.state")") && contains(line1, R"("state":"play")"), "event 1 missing play: " + line1);
    check(contains(line2, R"("event":"transport.time")") && contains(line2, R"("time":"00:00:05:00")"), "event 2 missing time: " + line2);
    check(contains(line3, R"("event":"colorgrade.param")") && contains(line3, R"("parameter":"cg.exposure")"), "event 3 missing colorgrade (dedup check): " + line3);
    auto* pluginMixer = p.registered<ADOBESDK_ControlSurfaceMixerSuite2>(kADOBESDK_ControlSurfaceMixerSuite, 2);
    uint32_t strips = 0;
    ADOBESDK_Boolean master = kAdobesdk_True;
    check(pluginMixer->GetMaxChannelStripCount(mixer, &strips) == kSPNoError && strips == kADOBESDK_ControlSurfaceChannelChannelCount_Indeterminate, "strip count");
    check(pluginMixer->AddMasterFaderAsRegularChannel(mixer, &master) == kSPNoError && !master, "master fader");
    check(pluginMixer->SetChannelState(mixer, 11, 0, kAdobesdk_True) == kSPNoError, "mixer notification refused");
    auto* buttons = p.registered<ADOBESDK_ControlSurfaceCommandSuite1>(kADOBESDK_ControlSurfaceCommandSuite, 1);
    uint32_t buttonTotal = 99;
    check(buttons->GetUserButtonCount(command, &buttonTotal) == kSPNoError && buttonTotal == 0, "plugin exposed buttons");
    uint32_t flags = 0;
    check(p.surface->GetControlSurfaceFlags(p.ref, &flags) == kSPNoError && flags == kADOBESDK_ControlSurfaceFlag_CanDisplayUnicode, "flags");
    std::cout << "PASS plugin-side suites registered + ColorGrade + event pipe\n";
}

// One scenario: Startup, Connect, run `body`, then the host's normal teardown and leak checks.
void run(const ADOBESDK_ControlSurfacePluginFuncs& funcs, const std::string& name, const std::function<void(Plugin&)>& body,
         SPErr expectConnect = kSPNoError) {
    scenario = name;
    calls.clear();
    faults.clear();
    if (name == "partial") faults["GetMixerRef"] = kSPBadParameterError;
    resetMixer();
    resetLumetri();
    resetColorGrade();
    Plugin p;
    p.funcs = funcs;
    if (name == "startup-failure") {
        check(p.funcs.Startup() != kSPNoError, "Startup failure hidden");
        clean();
        std::cout << "PASS " << name << '\n';
        return;
    }
    p.start();
    const SPErr error = p.connect();
    if (expectConnect != kSPNoError) {
        check(error != kSPNoError && !p.ref, "Connect failure hidden");
    } else {
        check(error == kSPNoError && p.ref, "Connect failed: " + std::to_string(error));
        body(p);
    }
    if (p.instance) {
        check(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed");
        check(p.funcs.DeletePluginInstance(p.instance) == kSPNoError, "DeletePluginInstance failed");
    }
    check(p.funcs.Shutdown() == kSPNoError, "Shutdown failed");
    clean();
    check(name == "pipe-in-use" || !pipeExists(), "pipe outlived the plugin");
    std::cout << "PASS " << name << '\n';
}

// Every wait has a deadline, and a failed case prints FAIL and ends the process at once: its threads
// may never return.

using Clock = std::chrono::steady_clock;
long long since(Clock::time_point began) { return std::chrono::duration_cast<std::chrono::milliseconds>(Clock::now() - began).count(); }
constexpr long long kHang = 2000;
std::atomic<bool> ticking{false};
std::atomic<int> updatesDone{0};

[[noreturn]] void die(const std::string& message) {
    std::cout << "FAIL " << scenario << ": " << message << std::endl;
    TerminateProcess(GetCurrentProcess(), 1);
    std::abort();
}
void need(bool condition, const std::string& message) { if (!condition) die(message); }
void await(const std::function<bool()>& done, const std::string& what) {
    const auto began = Clock::now();
    while (!done()) { need(since(began) <= kHang, what + " within " + std::to_string(kHang) + " ms"); Sleep(1); }
}

void holdNext(const char* call) { ResetEvent(held); ResetEvent(gate); hold = call; }
void entered() { need(WaitForSingleObject(held, DWORD(kHang)) == WAIT_OBJECT_0, "the verb never reached the host"); }
void letGo() {
    const int before = updatesDone;
    SetEvent(gate);
    await([&] { return updatesDone > before; }, "the held Update returned after the verb was let go");
}
std::string answer(Client& client, const std::string& what) {
    await([&] { return client.done(); }, what);
    return client.join();
}

long long disconnect(Plugin& p, const std::string& before = "") {
    const auto began = Clock::now();
    std::atomic<long long> took{-1};
    std::thread call([&] { need(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed"); took = since(began); });
    while (took < 0 && since(began) <= kHang) Sleep(1);
    if (took < 0) {
        const long long stuck = since(began);
        SetEvent(gate);
        const auto opened = Clock::now();
        while (took < 0 && since(opened) <= kHang) Sleep(1);
        die(before + "Disconnect still inside after " + std::to_string(stuck) + " ms while a verb was held in the host; " +
            (took < 0 ? "still inside " + std::to_string(kHang) + " ms after the verb was let go"
                      : "it returned " + std::to_string(since(opened)) + " ms after the verb was let go"));
    }
    call.join();
    return took;
}

// transport.get makes three more host calls and three string calls after its first state getter,
// so holding that getter leaves later calls that find a released suite poisoned.
const char* const kHeldCall = "TransportState";

void stuckVerb(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"stuck","verb":"transport.get","timeout_ms":200})");
    entered();
    const auto began = Clock::now();
    while (!client.done() && since(began) <= kHang) Sleep(1);
    const long long replied = client.done() ? since(began) : -1;
    const long long took = disconnect(p, replied < 0 ? "no reply " + std::to_string(kHang) + " ms after the verb entered the host; " : "");
    need(replied >= 0, "no reply " + std::to_string(kHang) + " ms after the verb entered the host");
    expectError(client.join(), "still_running", "a verb held past its deadline");
    letGo();
    std::cout << "PASS still_running " << replied << " ms after the verb entered; Disconnect returned in " << took << " ms with it inside\n";
}

// (b) Disconnect comes from another thread while the request is inside its 10 s deadline and the
// verb runs. The verb returns only after Disconnect has returned, so the held Update finishes on a
// bridge that has left the slot: an AddressSanitizer build reports any access after a free.
void disconnectDuringVerb(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"slow","verb":"transport.get","timeout_ms":10000})");
    entered();
    Sleep(100);
    const long long took = disconnect(p);
    expectError(answer(client, "a reply once Disconnect returned"), "still_running", "Disconnect during a running verb");
    letGo();
    std::cout << "PASS Disconnect returned in " << took << " ms during a running verb; the verb then ran to the end\n";
}

// (c) Disconnect while the verb is still inside the host after its still_running reply. It returns
// inside the fence: Disconnect waits for it and releases the suites only after it (the poisoned
// suites catch any later call).
void fenceWaits(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"f1","verb":"transport.get","timeout_ms":200})");
    entered();
    expectError(answer(client, "a reply while the verb is held past its deadline"), "still_running", "a verb held past its deadline");
    const auto began = Clock::now();
    std::atomic<long long> took{-1};
    std::thread call([&] { need(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed"); took = since(began); });
    Sleep(300);
    need(took < 0, "Disconnect returned in " + std::to_string(took) + " ms with the verb still inside the host");
    const long long opened = since(began);
    letGo();
    await([&] { return took >= 0; }, "Disconnect returned after the verb left the host");
    call.join();
    std::cout << "PASS Disconnect waited " << opened << " ms for the verb, returned " << took - opened << " ms after it left\n";
}

// (c) The fence times out: Disconnect, DeletePluginInstance and Shutdown all return with the verb
// inside. The plugin releases no host suite and keeps the string suite, so the verb's later calls work.
void fenceExpires(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"f2","verb":"transport.get","timeout_ms":200})");
    entered();
    expectError(answer(client, "a reply while the verb is held past its deadline"), "still_running", "a verb held past its deadline");
    const long long took = disconnect(p);
    ticking = false;
    need(p.funcs.DeletePluginInstance(p.instance) == kSPNoError, "DeletePluginInstance failed");
    p.instance = nullptr;
    need(p.funcs.Shutdown() == kSPNoError, "Shutdown failed");
    p.shut = true;
    letGo();
    std::cout << "PASS fence expired: Disconnect returned in " << took << " ms; the verb ran on after Shutdown\n";
}

// (d) After a fence expired, the next bridge's fence holds, yet it keeps its host suites too: the
// verb still inside the host may be using suites the host hands out shared.
void fenceExpiredThenReconnect(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"f3","verb":"transport.get","timeout_ms":200})");
    entered();
    expectError(answer(client, "a reply while the verb is held past its deadline"), "still_running", "a verb held past its deadline");
    disconnect(p);
    const auto kept = acquisitions;
    secondHost = GetCurrentThreadId();  // the host's own thread is held inside the verb
    need(p.connect() == kSPNoError && p.ref, "Connect after an expired fence failed");
    const std::string host = std::string(kADOBESDK_ControlSurfaceHostSuite) + "#" + std::to_string(kADOBESDK_ControlSurfaceHostSuite_Version3);
    const int acquired = acquisitions[host] - kept.at(host);
    disconnect(p);
    for (const auto& [suite, count] : kept)
        check(acquisitions[suite] >= count, suite + " fell from " + std::to_string(count) + " to " + std::to_string(acquisitions[suite]) + " across the second bridge");
    check(acquired == 1 && acquisitions[host] == kept.at(host) + 1, "the second bridge released its host suite after an expired fence");
    secondHost = 0;
    ticking = false;
    need(p.funcs.DeletePluginInstance(p.instance) == kSPNoError, "DeletePluginInstance failed");
    p.instance = nullptr;
    need(p.funcs.Shutdown() == kSPNoError, "Shutdown failed");
    p.shut = true;
    letGo();
    acquisitions.clear();
    std::cout << "PASS after an expired fence the next bridge released no host suite\n";
}

void overlap(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"o1","verb":"transport.get","timeout_ms":5000})");
    entered();
    for (int i = 0; i < 3; ++i) need(p.surface->Update(p.ref) == kSPNoError, "an overlapping Update failed");
    letGo();
    expectOk(answer(client, "transport.get after the overlap"), {R"("time":"00:00:04:00")"}, "transport.get");
    Client info(R"({"id":"o2","verb":"host.info"})");
    expectOk(answer(info, "host.info after the overlap"), {R"("maxConcurrentTicks":2)"}, "host.info after two ticks overlapped");
    std::cout << "PASS maxConcurrentTicks 2 after an Update on a second thread overlapped a running verb\n";
}

// One verb inside the host at a time. Verb 1 is held past its deadline (still_running), and this
// thread becomes a second host thread that ticks. Request 2 must not enter the host while verb 1 is
// inside: with a short deadline it answers busy and never runs, with a long one it runs after verb 1.
void oneVerbInHost(Plugin& p) {
    holdNext(kHeldCall);
    Client first(R"({"id":"v1","verb":"transport.get","timeout_ms":200})");
    entered();
    expectError(answer(first, "a reply while verb 1 is held past its deadline"), "still_running", "verb 1 held");
    secondHost = GetCurrentThreadId();
    const auto tickUntil = [&](Client& client, long long ms) {
        const auto began = Clock::now();
        while (!client.done() && since(began) <= ms) { p.surface->Update(p.ref); Sleep(1); }
    };
    Client brief(R"({"id":"v2","verb":"transport.do","args":{"action":"play"},"timeout_ms":300})");
    tickUntil(brief, kHang);
    need(!called("Play"), "Play entered the host while TransportState was still inside it");
    expectError(answer(brief, "a reply to request 2"), "busy", "request 2 behind a held verb");
    Client patient(R"({"id":"v3","verb":"transport.do","args":{"action":"play"},"timeout_ms":5000})");
    tickUntil(patient, 300);
    need(!called("Play") && !patient.done(), "request 3 was answered while verb 1 was still inside the host");
    secondHost = 0;
    letGo();
    expectOk(answer(patient, "request 3 after verb 1 left the host"), {R"("status":"dispatched")"}, "request 3");
    need(std::count(calls.begin(), calls.end(), "Play") == 1, "Play ran other than once: the busy request ran later");
    std::cout << "PASS one verb in the host: request 2 answered busy and never ran, request 3 ran after verb 1 left\n";
}

// end() clears the slot before stop(). Disconnect parks in the fence behind a held verb, and four
// threads call Update. Not one may enter the stopping bridge, or a tick storm could hold the fence.
void fenceStorm(Plugin& p) {
    holdNext(kHeldCall);
    Client client(R"({"id":"fs","verb":"transport.get","timeout_ms":10000})");
    entered();
    const auto began = Clock::now();
    std::atomic<long long> took{-1};
    std::thread call([&] { need(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed"); took = since(began); });
    // still_running comes once stop() has woken the request, so the slot is already clear.
    expectError(answer(client, "a reply once Disconnect began"), "still_running", "Disconnect during a held verb");
    std::atomic<bool> go{true};
    std::atomic<long long> updates{0}, served{0};
    std::vector<std::thread> storm;
    for (int i = 0; i < 4; ++i) storm.emplace_back([&] {
        while (go) { if (p.surface->Update(p.ref) == kSPNoError) ++served; ++updates; }
    });
    Sleep(200);
    go = false;
    for (auto& thread : storm) thread.join();
    need(took < 0, "Disconnect returned in " + std::to_string(took) + " ms with the verb still inside the host");
    need(served == 0, std::to_string(served) + " of " + std::to_string(updates) + " Updates entered the bridge while Disconnect waited on its fence");
    const long long opened = since(began);
    letGo();
    await([&] { return took >= 0; }, "Disconnect returned after the verb left the host");
    call.join();
    std::cout << "PASS " << updates << " Updates during the fence, none entered the bridge; Disconnect returned " << took - opened << " ms after the verb left\n";
}

void expectKept() {
    int kept = 0;
    for (const auto& [suite, count] : acquisitions) {
        if (count == 0) continue;
        const bool keeps = suite.rfind("ADOBESDK ControlSurfaceHost", 0) == 0 || suite.rfind(kADOBESDK_StringSuite, 0) == 0;
        check(keeps && count == 1, suite + " held " + std::to_string(count) + " times after the fence expired");
        ++kept;
    }
    check(kept == 8, std::to_string(kept) + " suites kept after the fence expired, not 8");
    acquisitions.clear();
}

// One held-verb case on a freshly loaded plugin (`fenceExpired` is static): Startup, Connect, then
// `body` on a driver thread while this thread ticks, then the rest of the host's teardown.
void runHeld(const ADOBESDK_ControlSurfacePluginFuncs& funcs, const std::string& name, void (*body)(Plugin&), bool fenceExpires) {
    scenario = name;
    calls.clear();
    faults.clear();
    afterRelease = 0;
    resetMixer();
    resetLumetri();
    resetColorGrade();
    Plugin p;
    p.funcs = funcs;
    p.start();
    check(p.connect() == kSPNoError && p.ref, "Connect failed");
    std::atomic<bool> finished{false};
    ticking = true;
    std::thread driver([&] {
        try { body(p); } catch (const std::exception& error) { die(error.what()); }
        finished = true;
    });
    while (!finished) {
        if (ticking) { p.surface->Update(p.ref); ++updatesDone; }
        Sleep(1);
    }
    driver.join();
    ticking = false;
    if (p.instance) {
        check(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed");
        check(p.funcs.DeletePluginInstance(p.instance) == kSPNoError, "DeletePluginInstance failed");
    }
    if (!p.shut) check(p.funcs.Shutdown() == kSPNoError, "Shutdown failed");
    if (fenceExpires) expectKept();
    clean();
    check(!pipeExists(), "pipe outlived the plugin");
    std::cout << "PASS " << name << '\n';
}

// A client writes without pause, `fill` bytes and never a request, while Disconnect runs on another
// thread. It keeps four writes outstanding, so every read the plugin makes finds bytes waiting.
// Disconnect must return within kFloodBound however fast the bytes arrive.
constexpr long long kFloodBound = 1500;
void flood(Plugin& p, char fill, const std::string& what) {
    HANDLE pipe = INVALID_HANDLE_VALUE;
    for (int attempt = 0; attempt < 50 && pipe == INVALID_HANDLE_VALUE; ++attempt) {
        pipe = CreateFileW(pipePath.c_str(), GENERIC_READ | GENERIC_WRITE, 0, nullptr, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, nullptr);
        if (pipe == INVALID_HANDLE_VALUE) WaitNamedPipeW(pipePath.c_str(), 100);
    }
    need(pipe != INVALID_HANDLE_VALUE, "could not open the pipe");
    std::atomic<bool> stop{false};
    std::atomic<long long> sent{0};
    std::thread writer([&] {
        const std::string block(1024 * 1024, fill);
        OVERLAPPED writes[4]{};
        HANDLE events[4]{};
        bool pending[4]{};
        for (int i = 0; i < 4; ++i) events[i] = writes[i].hEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        for (bool broken = false; !stop && !broken;) {
            for (int i = 0; i < 4 && !broken; ++i) {
                if (pending[i]) continue;
                ResetEvent(events[i]);
                broken = !WriteFile(pipe, block.data(), DWORD(block.size()), nullptr, &writes[i]) && GetLastError() != ERROR_IO_PENDING;
                pending[i] = !broken;
            }
            WaitForMultipleObjects(4, events, FALSE, 50);
            for (int i = 0; i < 4; ++i) {
                DWORD written = 0;
                if (!pending[i] || WaitForSingleObject(events[i], 0) != WAIT_OBJECT_0) continue;
                pending[i] = false;
                if (GetOverlappedResult(pipe, &writes[i], &written, FALSE)) sent += written; else broken = true;
            }
        }
        CancelIoEx(pipe, nullptr);
        for (int i = 0; i < 4; ++i) {
            DWORD written = 0;
            if (pending[i]) GetOverlappedResult(pipe, &writes[i], &written, TRUE);
            CloseHandle(events[i]);
        }
    });
    await([&] { return sent > 0; }, "the plugin read the client's bytes");
    const auto began = Clock::now();
    std::atomic<long long> took{-1};
    std::thread call([&] { need(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed"); took = since(began); });
    while (took < 0 && since(began) <= kHang) Sleep(1);
    const long long stuck = since(began);
    stop = true;
    if (took < 0) {
        const auto stopped = Clock::now();
        while (took < 0 && since(stopped) <= kHang) Sleep(1);
        die("Disconnect still inside after " + std::to_string(stuck) + " ms while the client wrote " + what + "; " +
            (took < 0 ? "still inside " + std::to_string(kHang) + " ms after the client stopped"
                      : "it returned " + std::to_string(since(stopped)) + " ms after the client stopped"));
    }
    call.join();
    writer.join();
    CloseHandle(pipe);
    need(took <= kFloodBound, "Disconnect took " + std::to_string(took) + " ms while the client wrote " + what);
    std::cout << "PASS Disconnect returned in " << took << " ms while the client wrote " << what << " (" << sent / 1024 << " KiB sent)\n";
}

struct HeldCase { const char* name; void (*body)(Plugin&); bool fenceExpires; };
const HeldCase kHeldCases[] = {
    {"stuck-verb", stuckVerb, true},
    {"disconnect-during-verb", disconnectDuringVerb, true},
    {"fence-waits", fenceWaits, false},
    {"fence-expires", fenceExpires, true},
    {"fence-expired-then-reconnect", fenceExpiredThenReconnect, false},
    {"overlap", overlap, false},
    {"one-verb-in-host", oneVerbInHost, false},
    {"fence-storm", fenceStorm, false},
    {"flood-nl", [](Plugin& p) { flood(p, '\n', "empty lines"); }, false},
    {"flood-x", [](Plugin& p) { flood(p, 'x', "one endless line"); }, false},
};

// The plugin's own import table is patched, so a call counts only when the plugin makes it on a
// thread inside Update: an allocation, a free, a lock, a wait or sleep, or a C++ throw.
thread_local bool inUpdate = false;
std::atomic<long long> allocs{0}, frees{0}, locks{0}, waits{0}, throws{0};
#define COUNTED(counter, ret, name, params, args) \
    ret (*real_##name) params = nullptr; \
    ret hook_##name params { if (inUpdate) ++counter; return real_##name args; }
COUNTED(allocs, void*, malloc, (size_t size), (size))
COUNTED(allocs, void*, calloc, (size_t count, size_t size), (count, size))
COUNTED(locks, int, _Mtx_lock, (void* mutex), (mutex))
COUNTED(locks, void, AcquireSRWLockExclusive, (PSRWLOCK lock), (lock))
COUNTED(locks, void, AcquireSRWLockShared, (PSRWLOCK lock), (lock))
COUNTED(waits, int, __std_atomic_wait_direct, (const void* storage, void* comparand, size_t size, unsigned long ms), (storage, comparand, size, ms))
COUNTED(waits, void, Sleep, (DWORD ms), (ms))
COUNTED(waits, DWORD, WaitForSingleObject, (HANDLE handle, DWORD ms), (handle, ms))
COUNTED(waits, DWORD, WaitForMultipleObjects, (DWORD count, const HANDLE* handles, BOOL all, DWORD ms), (count, handles, all, ms))
COUNTED(waits, BOOL, SleepConditionVariableSRW, (PCONDITION_VARIABLE variable, PSRWLOCK lock, DWORD ms, ULONG flags), (variable, lock, ms, flags))
COUNTED(throws, void, _CxxThrowException, (void* object, void* info), (object, info))
#undef COUNTED
void (*real_free)(void*) = nullptr;
void hook_free(void* block) { if (inUpdate && block) ++frees; real_free(block); }

struct Import { const char* name; void* hook; void** real; bool required; };
#define IMPORT(name, required) {#name, reinterpret_cast<void*>(hook_##name), reinterpret_cast<void**>(&real_##name), required}
const Import kImports[] = {
    IMPORT(malloc, true), IMPORT(calloc, false), IMPORT(free, true), IMPORT(_Mtx_lock, true),
    IMPORT(AcquireSRWLockExclusive, false), IMPORT(AcquireSRWLockShared, false), IMPORT(__std_atomic_wait_direct, false),
    IMPORT(Sleep, false), IMPORT(WaitForSingleObject, false), IMPORT(WaitForMultipleObjects, false),
    IMPORT(SleepConditionVariableSRW, false), IMPORT(_CxxThrowException, false),
};
#undef IMPORT
HMODULE pluginModule = nullptr;
std::vector<std::pair<ULONGLONG*, ULONGLONG>> patched;

void writeSlot(ULONGLONG* slot, ULONGLONG value) {
    DWORD old = 0;
    VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old);
    *slot = value;
    VirtualProtect(slot, sizeof *slot, old, &old);
}
bool hookImport(const Import& import) {
    auto* base = reinterpret_cast<BYTE*>(pluginModule);
    auto* nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    const auto& directory = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    bool found = false;
    for (auto* dll = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base + directory.VirtualAddress); dll->Name; ++dll) {
        auto* names = reinterpret_cast<IMAGE_THUNK_DATA*>(base + dll->OriginalFirstThunk);
        auto* slots = reinterpret_cast<IMAGE_THUNK_DATA*>(base + dll->FirstThunk);
        for (; names->u1.AddressOfData; ++names, ++slots) {
            if (IMAGE_SNAP_BY_ORDINAL(names->u1.Ordinal)) continue;
            if (strcmp(reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base + names->u1.AddressOfData)->Name, import.name) != 0) continue;
            patched.emplace_back(&slots->u1.Function, slots->u1.Function);
            *import.real = reinterpret_cast<void*>(slots->u1.Function);
            writeSlot(&slots->u1.Function, reinterpret_cast<ULONGLONG>(import.hook));
            found = true;
        }
    }
    return found;
}

// Under AddressSanitizer the plugin allocates through the ASan runtime, not its import table, so
// that build counts no allocation or free. The plain build checks both.
#ifdef __SANITIZE_ADDRESS__
constexpr bool kCountsAllocations = false;
#else
constexpr bool kCountsAllocations = true;
#endif

// Four threads call Update without pause on an empty queue while the host thread disconnects
// and reconnects. A positive control proves the hooks count: an Update that runs host.info allocates
// and locks.
void tickPath(Plugin& p) {
    std::string absent;
    for (const auto& import : kImports) {
        const bool found = hookImport(import);
        check(found || !import.required, std::string("the plugin does not import ") + import.name);
        if (!found) absent += std::string(" ") + import.name;
    }
    const auto reset = [] { allocs = frees = locks = waits = throws = 0; };
    reset();
    Client client(R"({"id":"tp","verb":"host.info"})");
    while (!client.done()) { inUpdate = true; p.surface->Update(p.ref); inUpdate = false; Sleep(1); }
    expectOk(client.join(), {}, "host.info");
    const long long controlAllocs = allocs, controlLocks = locks;
    check((controlAllocs > 0 || !kCountsAllocations) && controlLocks > 0, "the hooks counted " + std::to_string(controlAllocs) + " allocations and " +
        std::to_string(controlLocks) + " locks in an Update that ran host.info");
    reset();
    const ADOBESDK_ControlSurfaceRef ref = p.ref;
    std::atomic<bool> go{true};
    std::atomic<long long> updates{0}, served{0};
    std::vector<std::thread> tickers;
    for (int i = 0; i < 4; ++i) tickers.emplace_back([&] {
        while (go) {
            inUpdate = true;
            const SPErr error = p.surface->Update(ref);
            inUpdate = false;
            ++updates;
            if (error == kSPNoError) ++served;
        }
    });
    const auto began = Clock::now();
    int cycles = 0;
    long long worst = 0;
    while (since(began) < 2000) {
        const auto cycle = Clock::now();
        need(p.plugin->Disconnect(p.instance) == kSPNoError, "Disconnect failed");
        worst = std::max(worst, since(cycle));
        ADOBESDK_ControlSurfaceRef again = nullptr;
        need(p.plugin->Connect(p.instance, reinterpret_cast<ADOBESDK_ControlSurfaceHostRef>(&hostSuite), &again) == kSPNoError, "reconnect failed");
        ++cycles;
    }
    go = false;
    for (auto& ticker : tickers) ticker.join();
    for (auto it = patched.rbegin(); it != patched.rend(); ++it) writeSlot(it->first, it->second);
    patched.clear();
    const std::string counts = std::to_string(allocs) + " allocations, " + std::to_string(frees) + " frees, " + std::to_string(locks) +
        " locks, " + std::to_string(waits) + " waits, " + std::to_string(throws) + " throws";
    check(cycles >= 10 && served > 0, std::to_string(cycles) + " Disconnect/Connect cycles, " + std::to_string(served) + " Updates served");
    check(allocs + frees + locks + waits + throws == 0, counts + " inside " + std::to_string(updates) + " empty-queue Updates");
    check(worst < 500, "a Disconnect took " + std::to_string(worst) + " ms while Updates overlapped");
    std::cout << "PASS tick path: " << counts << " in " << updates << " empty-queue Updates on 4 threads across " << cycles
              << " Disconnect/Connect cycles (worst Disconnect " << worst << " ms); the host.info control counted " << controlAllocs
              << " allocations and " << controlLocks << " locks; not imported:" << (absent.empty() ? " none" : absent)
              << (kCountsAllocations ? "" : "; allocations and frees are not counted under AddressSanitizer") << '\n';
}

int perf(const ADOBESDK_ControlSurfacePluginFuncs& funcs, int ticks) {
    scenario = "perf";
    resetMixer();
    resetLumetri();
    resetColorGrade();
    Plugin p;
    p.funcs = funcs;
    p.start();
    check(p.connect() == kSPNoError, "Connect failed");
    timeBeginPeriod(1);
    p.tick();
    LARGE_INTEGER frequency, before, after;
    QueryPerformanceFrequency(&frequency);
    std::vector<double> micros;
    for (int i = 0; i < ticks; ++i) {
        Sleep(10);
        QueryPerformanceCounter(&before);
        const SPErr error = p.surface->Update(p.ref);
        QueryPerformanceCounter(&after);
        check(error == kSPNoError, "Update failed");
        micros.push_back(double(after.QuadPart - before.QuadPart) * 1e6 / double(frequency.QuadPart));
    }
    timeEndPeriod(1);
    p.stop();
    clean();
    std::sort(micros.begin(), micros.end());
    const auto at = [&](double q) { return micros[std::min(micros.size() - 1, size_t(q * double(micros.size())))]; };
    std::cout << "UPDATE_US n " << micros.size() << " p50 " << at(0.50) << " p95 " << at(0.95) << " max " << micros.back() << std::endl;
    return 0;
}

std::atomic<bool> stopServing{false};
BOOL WINAPI onConsoleSignal(DWORD) { stopServing = true; return TRUE; }

int serve(const ADOBESDK_ControlSurfacePluginFuncs& funcs, double seconds) {
    scenario = "serve";
    resetMixer();
    resetLumetri();
    resetColorGrade();
    Plugin p;
    p.funcs = funcs;
    p.start();
    check(p.connect() == kSPNoError, "Connect failed");
    SetConsoleCtrlHandler(onConsoleSignal, TRUE);
    std::thread([] { while (std::cin.get() != EOF) {} stopServing = true; }).detach();
    timeBeginPeriod(1);
    std::cout << "READY" << std::endl;
    const auto began = std::chrono::steady_clock::now();
    const auto deadline = began + std::chrono::milliseconds(int64_t(seconds * 1000));
    uint64_t ticks = 0;
    while (!stopServing && std::chrono::steady_clock::now() < deadline) { p.tick(); ++ticks; Sleep(10); }
    const double elapsed = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - began).count();
    timeEndPeriod(1);
    p.stop();
    clean();
    std::cout << "TICKS " << ticks << " mean_interval_ms " << (ticks ? elapsed / double(ticks) : 0) << "\nCLEAN" << std::endl;
    return 0;
}
}

int wmain(int argc, wchar_t** argv) {
    try {
        const bool serving = argc == 5 && std::wstring(argv[1]) == L"serve";
        const bool timing = argc == 5 && std::wstring(argv[1]) == L"perf";
        check(argc >= 3, "pass <plugin.acsrf> <scratch> [case...], serve <plugin.acsrf> <scratch> <seconds>, or perf <plugin.acsrf> <scratch> <ticks>");
        const wchar_t* pluginPath = argv[serving || timing ? 2 : 1];
        const wchar_t* scratch = argv[serving || timing ? 3 : 2];
        wchar_t name[256]{};
        const DWORD length = GetEnvironmentVariableW(L"CUTDECK_NATIVE_PIPE", name, 256);
        check(length && length < 256 && std::wstring(name) != L"CutDeckNative", "set CUTDECK_NATIVE_PIPE to a test pipe name");
        pipePath = std::wstring(L"\\\\.\\pipe\\") + name;
        check(SetEnvironmentVariableW(L"TMP", scratch) && SetEnvironmentVariableW(L"TEMP", scratch), "could not redirect TMP");
        HMODULE module = LoadLibraryW(pluginPath);
        check(module != nullptr, "Windows loader rejected the plugin");
        pluginModule = module;
        auto entry = reinterpret_cast<ADOBESDK_ControlSurfaceEntryPoint>(GetProcAddress(module, "EntryPoint"));
        check(entry != nullptr, "EntryPoint export missing");
        hostThread = GetCurrentThreadId();
        SPBasicSuite basic{};
        installFakes(basic);
        ADOBESDK_ControlSurfacePluginFuncs funcs{};
        check(entry(nullptr, 1, 0, 1, &funcs) != kSPNoError, "null basic suite accepted");
        check(entry(&basic, 1, 0, kADOBESDK_ControlSurfaceHost_Audition, &funcs) != kSPNoError, "Audition accepted");
        check(entry(&basic, 1, 0, kADOBESDK_ControlSurfaceHost_PremierePro, &funcs) == kSPNoError, "Premiere rejected");
        if (serving || timing) {
            const int result = serving ? serve(funcs, _wtof(argv[4])) : perf(funcs, _wtoi(argv[4]));
            FreeLibrary(module);
            return result;
        }
        held = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        gate = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        // Each held-verb case gets a freshly loaded plugin, because an expired fence stays set in its statics.
        const auto heldCase = [&](const HeldCase& c) {
            FreeLibrary(module);
            module = LoadLibraryW(pluginPath);
            check(module != nullptr, "Windows loader rejected the plugin on reload");
            pluginModule = module;
            entry = reinterpret_cast<ADOBESDK_ControlSurfaceEntryPoint>(GetProcAddress(module, "EntryPoint"));
            check(entry && entry(&basic, 1, 0, kADOBESDK_ControlSurfaceHost_PremierePro, &funcs) == kSPNoError, "reloaded plugin rejected");
            runHeld(funcs, c.name, c.body, c.fenceExpires);
        };
        if (argc > 3) {
            for (int i = 3; i < argc; ++i) {
                const std::wstring wanted = argv[i];
                if (wanted == L"tick-path") { run(funcs, "tick-path", tickPath); continue; }
                const auto found = std::find_if(std::begin(kHeldCases), std::end(kHeldCases),
                    [&](const HeldCase& c) { return wanted == std::wstring(c.name, c.name + strlen(c.name)); });
                check(found != std::end(kHeldCases), "no such case");
                heldCase(*found);
            }
            FreeLibrary(module);
            return 0;
        }
        run(funcs, "startup-failure", nullptr);
        run(funcs, "host-failure", nullptr, kSPCantAcquirePluginError);
        HANDLE squatter = CreateNamedPipeW(pipePath.c_str(), PIPE_ACCESS_DUPLEX, PIPE_TYPE_BYTE, 1, 0, 0, 0, nullptr);
        run(funcs, "pipe-in-use", nullptr, kSPBadParameterError);
        CloseHandle(squatter);
        run(funcs, "verbs", [](Plugin& p) { pluginSuites(p); verbs(p); });
        run(funcs, "errors", errors);
        run(funcs, "timeout", timeout);
        run(funcs, "host-v1", [](Plugin& p) {
            expectOk(p.call(R"({"id":"v1","verb":"host.info"})"), {R"("hostSuiteVersion":1,"appMode":null)", R"("lumetri":false)", R"("colorgrade":false)"}, "host.info on v1");
            expectError(p.call(R"({"id":"v2","verb":"lumetri.list"})"), "unavailable", "lumetri.list on v1");
            expectError(p.call(R"({"id":"v3","verb":"colorgrade.info"})"), "unavailable", "colorgrade.info on v1");
            check(!called("GetLumetriRef") && !called("GetColorGradeRef") && !called("GetAppMode"), "a HostSuite 2/3 member was called on HostSuite 1");
        });
        run(funcs, "partial", [](Plugin& p) {
            expectOk(p.call(R"({"id":"p1","verb":"host.info"})"), {R"("mixer":false)"}, "host.info without mixer");
            expectError(p.call(R"({"id":"p2","verb":"mixer.list"})"), "unavailable", "mixer.list without mixer");
            expectOk(p.call(R"({"id":"p3","verb":"transport.get"})"), {}, "transport.get without mixer");
        });
        run(funcs, "disconnect-idle", disconnectIdle);
        run(funcs, "disconnect-mid-request", [](Plugin& p) { teardownMidRequest(p, "Disconnect"); });
        run(funcs, "delete-mid-request", [](Plugin& p) { teardownMidRequest(p, "DeletePluginInstance"); });
        run(funcs, "shutdown-mid-request", [](Plugin& p) { teardownMidRequest(p, "Shutdown"); });
        run(funcs, "tick-path", tickPath);
        for (const auto& c : kHeldCases) heldCase(c);
        FreeLibrary(module);
        std::cout << "PASS host identity, every verb, refusals, timeout, teardown, suite and string release\n";
        return 0;
    } catch (const std::exception& error) {
        std::cout << "FAIL " << error.what() << std::endl;
        return 1;
    }
}
