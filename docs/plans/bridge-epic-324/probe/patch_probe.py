"""Turn a copy of CutDeckBridge.cpp (v0.1) into the throwaway probe build for issue 324 probes a, c, d."""
import sys

path = sys.argv[1]
s = open(path, encoding="utf-8").read()


def sub(old, new, count=1):
    global s
    n = s.count(old)
    if n != count:
        raise SystemExit(f"expected {count} of {old[:70]!r}, found {n}")
    s = s.replace(old, new)


# Identity: another ID, name, pipe and trace folder so it can sit beside the installed v0.1.
sub('"CutDeck.Bridge"', '"CutDeck.BridgeProbe"')
sub('"CutDeck Bridge"', '"CutDeck Bridge Probe"')
sub('"0.1.0"', '"0.2.0-probe"')
sub('L"CutDeckBridge"', 'L"CutDeckBridgeProbe"')
sub('GetEnvironmentVariableA("CUTDECK_NATIVE_PIPE"', 'GetEnvironmentVariableA("CUTDECK_PROBE_PIPE"')
sub(': "CutDeckNative");', ': "CutDeckNativeProbe");')

sub('#include <adobesdk/controlsurface/host/ControlSurfaceHostCommandSuite.h>',
    '#include <adobesdk/controlsurface/host/ControlSurfaceHostColorGradeSuite.h>\n'
    '#include <adobesdk/controlsurface/host/ControlSurfaceHostCommandSuite.h>')
sub('#include <adobesdk/controlsurface/plugin/ControlSurfaceCommandSuite.h>',
    '#include <adobesdk/controlsurface/plugin/ControlSurfaceColorGradeSuite.h>\n'
    '#include <adobesdk/controlsurface/plugin/ControlSurfaceCommandSuite.h>')
sub('#include <vector>', '#include <vector>\n#include <map>\n#include <set>\n#include <cstdio>')

# Event recorder + clock, after the trace helper.
sub('template<class T> SPErr acquire(const char* name, int version, T** out) {',
    r'''double nowMs() {
    static const double frequency = [] { LARGE_INTEGER f; QueryPerformanceFrequency(&f); return double(f.QuadPart); }();
    LARGE_INTEGER c; QueryPerformanceCounter(&c);
    return double(c.QuadPart) * 1000.0 / frequency;
}
struct Event { double t; DWORD thread; std::string name, detail; };
std::mutex eventMutex;
std::deque<Event> eventRing;
std::map<std::string, uint64_t> eventCounts;
std::map<std::string, std::set<DWORD>> eventThreads;
uint64_t eventsDropped = 0;
std::atomic<DWORD> updateThread{0};
void record(const char* name, std::string detail = {}) noexcept {
    try {
        const DWORD thread = GetCurrentThreadId();
        std::lock_guard<std::mutex> lock(eventMutex);
        ++eventCounts[name];
        eventThreads[name].insert(thread);
        if (eventRing.size() >= 8192) { eventRing.pop_front(); ++eventsDropped; }
        eventRing.push_back(Event{nowMs(), thread, name, std::move(detail)});
    } catch (...) { }
}

template<class T> SPErr acquire(const char* name, int version, T** out) {''')

# Host: ColorGrade family on HostSuite 3.
sub('''    ADOBESDK_ControlSurfaceHostMarkerRef markerRef = nullptr;
''', '''    ADOBESDK_ControlSurfaceHostMarkerRef markerRef = nullptr;
    ADOBESDK_ControlSurfaceHostColorGradeSuite1* colorgrade = nullptr;
    ADOBESDK_ControlSurfaceHostColorGradeRef colorgradeRef = nullptr;
''')
sub('''        family(kADOBESDK_ControlSurfaceHostMarkerSuite, "marker_ref", marker, markerRef, suite->GetMarkerRef);
''', '''        family(kADOBESDK_ControlSurfaceHostMarkerSuite, "marker_ref", marker, markerRef, suite->GetMarkerRef);
        family(kADOBESDK_ControlSurfaceHostColorGradeSuite, "colorgrade_ref", colorgrade, colorgradeRef, version >= 3 ? suite->GetColorGradeRef : nullptr);
''')
sub('''        if (marker) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMarkerSuite, 1);
''', '''        if (marker) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostMarkerSuite, 1);
        if (colorgrade) basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostColorGradeSuite, 1);
''')
sub('''        .boolean("marker", host.marker != nullptr);''',
    '''        .boolean("marker", host.marker != nullptr).boolean("colorgrade", host.colorgrade != nullptr);''')

# New verbs, declared before the verb table.
sub('''struct Verb {
    const char* name;''', r'''std::string fmtF(double v) { char b[64]; std::snprintf(b, sizeof b, "%.6g", v); return b; }

// colorgrade.info: every ColorGrade read the probe needs, each error reported inline, not thrown.
std::string colorgradeInfo(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    json::Object out;
    uint32_t op = 0;
    SPErr e = suite->GetActiveOperationType(host.colorgradeRef, &op);
    out.integer("opError", e).integer("activeOperation", op);
    for (uint32_t zoneType = 0; zoneType < 2; ++zoneType) {
        uint32_t zone = 0;
        e = suite->GetActiveZone(host.colorgradeRef, zoneType, &zone);
        out.integer(zoneType ? "hueZoneError" : "lumaZoneError", e).integer(zoneType ? "hueZone" : "lumaZone", zone);
    }
    const uint32_t opType = u32(arg<int64_t>(args, "operation").value_or(op), "operation");
    const uint32_t module = u32(arg<int64_t>(args, "module").value_or(0), "module");
    uint32_t count = 0;
    e = suite->GetFloatParameterCount(host.colorgradeRef, opType, module, &count);
    out.integer("countError", e).integer("operation", opType).integer("module", module).integer("count", count);
    std::vector<std::string> rows;
    for (uint32_t i = 0; e == kSPNoError && i < count && i < 200; ++i) {
        HostString id, name, shortName;
        float def = 0, lo = 0, hi = 0, step = 0;
        uint32_t zones = 0, display = 0;
        json::Object row;
        const SPErr pe = suite->GetFloatParameter(host.colorgradeRef, opType, module, i, &id.value, &name.value, &shortName.value,
            &def, &lo, &hi, &zones, &step, &display);
        row.integer("index", i);
        if (pe != kSPNoError) row.integer("sdk", pe);
        else row.str("id", id.utf8()).str("name", name.utf8()).str("short", shortName.utf8()).raw("default", fmtF(def))
            .raw("min", fmtF(lo)).raw("max", fmtF(hi)).integer("zones", zones).raw("step", fmtF(step)).integer("display", display);
        rows.push_back(row.done());
    }
    return out.raw("parameters", json::array(rows)).done();
}
std::string colorgradeAcquire(Host& host, const json::Args&) {
    json::Object out;
    out.integer("hostSuiteVersion", host.version).boolean("alreadyHeld", host.colorgrade != nullptr);
    if (!host.colorgrade && host.version >= 3) {
        SPErr acquireError = ::acquire(kADOBESDK_ControlSurfaceHostColorGradeSuite, 1, &host.colorgrade);
        SPErr refError = -1;
        if (acquireError == kSPNoError) refError = host.suite->GetColorGradeRef(host.ref, &host.colorgradeRef);
        if (acquireError == kSPNoError && refError != kSPNoError) {
            basic->ReleaseSuite(kADOBESDK_ControlSurfaceHostColorGradeSuite, 1);
            host.colorgrade = nullptr;
            host.colorgradeRef = nullptr;
        }
        trace("colorgrade_ref_retry", acquireError ? acquireError : refError);
        out.integer("acquireError", acquireError).integer("refError", refError);
    }
    return out.boolean("held", host.colorgrade != nullptr).done();
}
std::string colorgradeGet(Host& host, const json::Args& args) {
    const auto* suite = need(host.colorgrade, "colorgrade");
    const SdkString id(required<std::string>(args, "parameter"));
    const uint32_t zone = u32(arg<int64_t>(args, "zone").value_or(0), "zone");
    float value = 0;
    must(suite->GetFloatParameterValue(host.colorgradeRef, &id.value, zone, &value), "GetFloatParameterValue");
    return json::Object().raw("value", fmtF(value)).done();
}

std::string eventsDrain(Host&, const json::Args& args) {
    const int64_t limit = arg<int64_t>(args, "limit").value_or(500);
    std::vector<std::string> rows;
    std::lock_guard<std::mutex> lock(eventMutex);
    while (!eventRing.empty() && int64_t(rows.size()) < limit) {
        const Event& ev = eventRing.front();
        rows.push_back(json::Object().raw("t", fmtF(ev.t)).integer("thread", ev.thread).str("name", ev.name).str("detail", ev.detail).done());
        eventRing.pop_front();
    }
    return json::Object().integer("left", int64_t(eventRing.size())).integer("dropped", int64_t(eventsDropped)).raw("events", json::array(rows)).done();
}
std::string eventsStats(Host&, const json::Args&) {
    json::Object counts, threads;
    std::lock_guard<std::mutex> lock(eventMutex);
    for (const auto& c : eventCounts) counts.integer(c.first.c_str(), int64_t(c.second));
    for (const auto& t : eventThreads) {
        std::vector<std::string> ids;
        for (DWORD id : t.second) ids.push_back(std::to_string(id));
        threads.raw(t.first.c_str(), json::array(ids));
    }
    return json::Object().integer("updateThread", updateThread.load()).integer("pipeThreadNote", 0)
        .raw("counts", counts.done()).raw("threads", threads.done()).integer("buffered", int64_t(eventRing.size())).done();
}

// Update() intervals, kept by tick().
std::mutex tickMutex;
std::deque<double> tickGaps;
double lastTick = 0;
uint64_t tickCount = 0;
std::string tickStats(Host&, const json::Args& args) {
    std::vector<double> gaps;
    {
        std::lock_guard<std::mutex> lock(tickMutex);
        gaps.assign(tickGaps.begin(), tickGaps.end());
        if (arg<bool>(args, "reset").value_or(false)) tickGaps.clear();
    }
    std::sort(gaps.begin(), gaps.end());
    const auto q = [&](double p) { return gaps.empty() ? 0.0 : gaps[std::min(gaps.size() - 1, size_t(p * gaps.size()))]; };
    return json::Object().integer("ticks", int64_t(tickCount)).integer("samples", int64_t(gaps.size()))
        .raw("p50_ms", fmtF(q(0.5))).raw("p95_ms", fmtF(q(0.95))).raw("p99_ms", fmtF(q(0.99)))
        .raw("max_ms", fmtF(gaps.empty() ? 0 : gaps.back())).raw("min_ms", fmtF(gaps.empty() ? 0 : gaps.front())).done();
}

std::string batchRun(Host& host, const json::Args& args);

struct Verb {
    const char* name;''')

sub('''    {"marker.goto", markerGoto, "index"},
''', '''    {"marker.goto", markerGoto, "index"},
    {"colorgrade.info", colorgradeInfo, "operation module"},
    {"colorgrade.get", colorgradeGet, "parameter zone"},
    {"colorgrade.acquire", colorgradeAcquire, ""},
    {"events.drain", eventsDrain, "limit"},
    {"events.stats", eventsStats, ""},
    {"tick.stats", tickStats, "reset"},
    {"batch", batchRun, "ops stop_on_error"},
''')

# batch: runs newline-separated request lines in this one Update() call, timing each.
sub('''std::string reply(const std::string& id, const std::string& result) {''',
    r'''std::string reply(const std::string& id, const std::string& result);
std::string reply(const std::string& id, const struct Failure& failure);
bool accepts(const Verb& verb, const std::string& name);

std::string batchRun(Host& host, const json::Args& args) {
    const std::string ops = required<std::string>(args, "ops");
    const bool stopOnError = arg<bool>(args, "stop_on_error").value_or(false);
    std::vector<std::string> rows;
    const double start = nowMs();
    int ran = 0, failed = 0;
    int64_t stoppedAt = -1;
    size_t from = 0;
    for (int64_t index = 0; from <= ops.size(); ++index) {
        size_t end = ops.find('\n', from);
        if (end == std::string::npos) end = ops.size();
        const std::string line = ops.substr(from, end - from);
        from = end + 1;
        if (line.empty()) { if (end == ops.size()) break; continue; }
        json::Request request;
        json::Parser parser(line);
        const double t0 = nowMs();
        std::string text;
        bool ok = false;
        if (!parser.request(request)) text = reply("", Failure{"bad_request", parser.message(), std::nullopt});
        else {
            const auto verb = std::find_if(std::begin(kVerbs), std::end(kVerbs), [&](const Verb& v) { return request.verb == v.name; });
            if (verb == std::end(kVerbs) || std::string(verb->name) == "batch") text = reply(request.id, Failure{"unknown_verb", "no verb " + request.verb + " in a batch", std::nullopt});
            else {
                std::string bad;
                for (const auto& entry : request.args) if (!accepts(*verb, entry.first)) bad = entry.first;
                if (!bad.empty()) text = reply(request.id, Failure{"bad_request", "takes no argument " + bad, std::nullopt});
                else {
                    try { text = reply(request.id, verb->run(host, request.args)); ok = true; }
                    catch (const Failure& failure) { text = reply(request.id, failure); }
                    catch (const std::exception& error) { text = reply(request.id, Failure{"internal", error.what(), std::nullopt}); }
                }
            }
        }
        ++ran;
        if (!ok) ++failed;
        rows.push_back(json::Object().integer("index", index).raw("ms", fmtF(nowMs() - t0)).raw("reply", text).done());
        if (!ok && stopOnError) { stoppedAt = index; break; }
        if (end == ops.size()) break;
    }
    return json::Object().integer("ran", ran).integer("failed", failed).integer("stoppedAt", stoppedAt)
        .raw("tickMs", fmtF(nowMs() - start)).raw("results", json::array(rows)).done();
}

std::string reply(const std::string& id, const std::string& result) {''')

# tick(): record the Update thread and interval.
sub('''        if (!updated) { updated = true; trace("first_update"); }''',
    '''        if (!updated) { updated = true; trace("first_update"); }
        updateThread = GetCurrentThreadId();
        {
            const double t = nowMs();
            std::lock_guard<std::mutex> lock(tickMutex);
            if (lastTick > 0) { if (tickGaps.size() >= 20000) tickGaps.pop_front(); tickGaps.push_back(t - lastTick); }
            lastTick = t;
            ++tickCount;
        }''')

# Callbacks: record each instead of ignoring it.
sub('''template<class... Ignored> SPErr ignore(Ignored...) { return kSPNoError; }''',
    r'''template<class... Ignored> SPErr ignore(Ignored...) { return kSPNoError; }

std::string callbackText(const ADOBESDK_String* value) {
    if (!value) return "null";
    try {
        uint32_t size = 256;
        std::vector<ADOBESDK_UTF8Char> buffer(size);
        SPErr error = strings->CopyToUTF8String(value, buffer.data(), &size);
        if (error == kADOBESDK_Error_StringBufferTooSmall) { buffer.resize(size); error = strings->CopyToUTF8String(value, buffer.data(), &size); }
        return error == kSPNoError ? std::string(reinterpret_cast<const char*>(buffer.data())) : "err" + std::to_string(error);
    } catch (...) { return "exc"; }
}
inline void fmtArg(std::string& out, const ADOBESDK_String* v) { out += " '" + callbackText(v) + "'"; }
inline void fmtArg(std::string& out, ADOBESDK_Boolean* ) { out += " out"; }
inline void fmtArg(std::string& out, float v) { out += " " + fmtF(v); }
template<class T> void fmtArg(std::string& out, T v) {
    if constexpr (std::is_pointer_v<T>) out += " ptr";
    else out += " " + std::to_string((long long)v);
}
template<const char* Name, class Ref, class... A> SPErr rec(Ref, A... a) {
    static std::atomic<bool> seen{false};
    if (!seen.exchange(true)) trace(Name, long(GetCurrentThreadId()));
    std::string detail;
    (fmtArg(detail, a), ...);
    record(Name, std::move(detail));
    return kSPNoError;
}
#define CB(n) constexpr char n[] = #n;
CB(transport_SetStopState) CB(transport_SetPlayState) CB(transport_SetRecordState) CB(transport_SetRewindState)
CB(transport_SetForwardState) CB(transport_SetCycleState) CB(transport_SetPauseState) CB(transport_SetTimeDisplay)
CB(mixer_ChannelConfigChanged) CB(mixer_SelectionChanged) CB(mixer_SetChannelState) CB(mixer_SetAutomationMode)
CB(mixer_SetChannelOffset) CB(mixer_SetChannelCount) CB(mixer_SetRudeSoloState) CB(mixer_SetComponentBypass)
CB(mixer_SetComponentParameter) CB(marker_MarkerChanged) CB(marker_RebuildMarkers)
CB(lumetri_ModeChanged) CB(lumetri_ParameterValueChanged) CB(lumetri_MenuValueChanged) CB(lumetri_AllChanged)
CB(colorgrade_FloatParameterValueChanged) CB(colorgrade_ParameterBypassChanged) CB(colorgrade_ActiveZoneChanged)
CB(colorgrade_ActiveOperationTypeChanged) CB(colorgrade_ActiveClipChanged)
CB(plugin_Suspend) CB(plugin_Resume) CB(plugin_AppModeChanged)
CB(surface_GetTransportRef) CB(surface_GetMixerRef) CB(surface_GetMarkerRef) CB(surface_GetCommandRef)
CB(surface_GetLumetriRef) CB(surface_GetColorGradeRef)
#undef CB
template<const char* Name, class Ref> SPErr surfaceRefRec(ADOBESDK_ControlSurfaceRef ref, Ref* out) {
    record(Name);
    if (!ref || !out) return kSPBadParameterError;
    *out = reinterpret_cast<Ref>(ref);
    return kSPNoError;
}''')

sub('''ADOBESDK_ControlSurfaceTransportSuite1 transportSuite = {ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore};
ADOBESDK_ControlSurfaceMixerSuite2 mixerSuite = {
    maxChannelStrips, ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore, ignore, masterAsRegular};
ADOBESDK_ControlSurfaceMarkerSuite1 markerSuite = {ignore, ignore};
ADOBESDK_ControlSurfaceLumetriSuite1 lumetriSuite = {ignore, ignore, ignore, ignore};
ADOBESDK_ControlSurfaceSuite2 surfaceSuite = {
    configID, flags, surfaceRef<ADOBESDK_ControlSurfaceTransportRef>, surfaceRef<ADOBESDK_ControlSurfaceMixerRef>,
    surfaceRef<ADOBESDK_ControlSurfaceMarkerRef>, surfaceRef<ADOBESDK_ControlSurfaceCommandRef>, update,
    surfaceRef<ADOBESDK_ControlSurfaceLumetriRef>, noInterface<ADOBESDK_ControlSurfaceColorGradeRef>};
ADOBESDK_ControlSurfacePluginSuite1 pluginSuite = {
    connect, disconnect, pluginID, displayName, getSettings, setSettings, hasDialog, dialog, focus, focus};''',
'''ADOBESDK_ControlSurfaceTransportSuite1 transportSuite = {rec<transport_SetStopState>, rec<transport_SetPlayState>,
    rec<transport_SetRecordState>, rec<transport_SetRewindState>, rec<transport_SetForwardState>, rec<transport_SetCycleState>,
    rec<transport_SetPauseState>, rec<transport_SetTimeDisplay>};
ADOBESDK_ControlSurfaceMixerSuite2 mixerSuite = {
    maxChannelStrips, rec<mixer_ChannelConfigChanged>, rec<mixer_SelectionChanged>, rec<mixer_SetChannelState>,
    rec<mixer_SetAutomationMode>, rec<mixer_SetChannelOffset>, rec<mixer_SetChannelCount>, rec<mixer_SetRudeSoloState>,
    rec<mixer_SetComponentBypass>, rec<mixer_SetComponentParameter>, masterAsRegular};
ADOBESDK_ControlSurfaceMarkerSuite1 markerSuite = {rec<marker_MarkerChanged>, rec<marker_RebuildMarkers>};
ADOBESDK_ControlSurfaceLumetriSuite1 lumetriSuite = {rec<lumetri_ModeChanged>, rec<lumetri_ParameterValueChanged>,
    rec<lumetri_MenuValueChanged>, rec<lumetri_AllChanged>};
ADOBESDK_ControlSurfaceColorGradeSuite1 colorGradeSuite = {rec<colorgrade_FloatParameterValueChanged>,
    rec<colorgrade_ParameterBypassChanged>, rec<colorgrade_ActiveZoneChanged>, rec<colorgrade_ActiveOperationTypeChanged>,
    rec<colorgrade_ActiveClipChanged>};
ADOBESDK_ControlSurfaceSuite3 surfaceSuite = {
    configID, flags, surfaceRefRec<surface_GetTransportRef, ADOBESDK_ControlSurfaceTransportRef>,
    surfaceRefRec<surface_GetMixerRef, ADOBESDK_ControlSurfaceMixerRef>,
    surfaceRefRec<surface_GetMarkerRef, ADOBESDK_ControlSurfaceMarkerRef>,
    surfaceRefRec<surface_GetCommandRef, ADOBESDK_ControlSurfaceCommandRef>, update,
    surfaceRefRec<surface_GetLumetriRef, ADOBESDK_ControlSurfaceLumetriRef>,
    surfaceRefRec<surface_GetColorGradeRef, ADOBESDK_ControlSurfaceColorGradeRef>};
ADOBESDK_ControlSurfacePluginSuite2 pluginSuite = {
    connect, disconnect, pluginID, displayName, getSettings, setSettings, hasDialog, dialog,
    rec<plugin_Suspend>, rec<plugin_Resume>, rec<plugin_AppModeChanged>};''')

sub('''        {kADOBESDK_ControlSurfacePluginSuite, 1, &pluginSuite},''',
    '''        {kADOBESDK_ControlSurfacePluginSuite, 2, &pluginSuite},
        {kADOBESDK_ControlSurfacePluginSuite, 1, &pluginSuite},
        {kADOBESDK_ControlSurfaceColorGradeSuite, 1, &colorGradeSuite},''')
sub('''        {kADOBESDK_ControlSurfaceSuite, 2, &surfaceSuite},''',
    '''        {kADOBESDK_ControlSurfaceSuite, 3, &surfaceSuite},
        {kADOBESDK_ControlSurfaceSuite, 2, &surfaceSuite},''')

s = s.replace("// CutDeck Bridge: a Premiere Control Surface plugin",
              "// THROWAWAY PROBE for issue 324 (probes a, c, d). Not production code.\n// CutDeck Bridge: a Premiere Control Surface plugin", 1)
open(path, "w", encoding="utf-8").write(s)
print("patched")
