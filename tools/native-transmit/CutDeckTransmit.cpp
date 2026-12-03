// CutDeck Transmit: a Premiere Transmit plugin that copies every frame Premiere pushes into the
// shared memory read by cutdeck/transmit_reader.py. Layout and protocol: cutdeck/transmit_layout.py.
// It runs inside Premiere: no exceptions, no allocation after CreateInstance, no waiting; a frame
// it cannot take is counted in Header::dropped and skipped.
#include <windows.h>
#include <intrin.h>
#include <string.h>

#include "PrSDKTransmit.h"
#include "PrSDKPPixSuite.h"
#include "PrSDKPixelFormat.h"
#include "SPBasic.h"
#include "cutdeck_transmit_layout.h"

#ifndef CUTDECK_TRANSMIT_NAME
#define CUTDECK_TRANSMIT_NAME cutdeck_transmit::kName
#endif

namespace {

using namespace cutdeck_transmit;

constexpr int kMaxInstances = 32;

struct InstanceState {
    csSDK_int32 id;
    bool used;
    bool video;
};

SPBasicSuite* gBasic = nullptr;
PrSDKPPixSuite* gPPix = nullptr;
HANDLE gMapping = nullptr;
unsigned char* gView = nullptr;
LARGE_INTEGER gFrequency;
InstanceState gInstances[kMaxInstances];

Header* header() { return reinterpret_cast<Header*>(gView); }

Slot* slot(uint32_t index) {
    return reinterpret_cast<Slot*>(gView + kSlotsOffset + index * kSlotBytes);
}

void store(volatile uint64_t* target, uint64_t value) {
    _InterlockedExchange64(reinterpret_cast<volatile long long*>(target), static_cast<long long>(value));
}

void store(volatile uint32_t* target, uint32_t value) {
    _InterlockedExchange(reinterpret_cast<volatile long*>(target), static_cast<long>(value));
}

uint64_t now_us() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    const uint64_t ticks = static_cast<uint64_t>(t.QuadPart);
    const uint64_t frequency = static_cast<uint64_t>(gFrequency.QuadPart);
    return ticks / frequency * 1000000ull + ticks % frequency * 1000000ull / frequency;
}

void count_drop() {
    if (gView) _InterlockedIncrement64(reinterpret_cast<volatile long long*>(&header()->dropped));
}

void publish_active_count() {
    if (!gView) return;
    uint32_t active = 0;
    for (const InstanceState& state : gInstances) active += state.used && state.video;
    store(&header()->video_active, active);
}

void open_mapping() {
    if (gView) return;
    gMapping = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
                                  static_cast<DWORD>(kMappingBytes >> 32), static_cast<DWORD>(kMappingBytes),
                                  CUTDECK_TRANSMIT_NAME);
    if (!gMapping) return;
    gView = static_cast<unsigned char*>(MapViewOfFile(gMapping, FILE_MAP_ALL_ACCESS, 0, 0, kMappingBytes));
    if (!gView) {
        CloseHandle(gMapping);
        gMapping = nullptr;
        return;
    }
    Header* h = header();
    store(&h->magic, 0);
    for (uint32_t i = 0; i < kSlotCount; ++i) slot(i)->width = 0;
    h->header_bytes = sizeof(Header);
    h->slot_count = kSlotCount;
    h->slot_bytes = kSlotBytes;
    h->slots_offset = kSlotsOffset;
    h->max_pixels = kMaxPixels;
    h->writer_pid = GetCurrentProcessId();
    h->video_active = 0;
    h->latest_slot = 0;
    h->published = 0;
    h->dropped = 0;
    h->version = kVersion;
    store(&h->magic, kMagic);
}

void close_mapping() {
    if (gView) {
        store(&header()->video_active, 0);
        UnmapViewOfFile(gView);
    }
    if (gMapping) CloseHandle(gMapping);
    gView = nullptr;
    gMapping = nullptr;
}

InstanceState* find(csSDK_int32 id) {
    for (InstanceState& state : gInstances)
        if (state.used && state.id == id) return &state;
    return nullptr;
}

void take(const tmInstance* instance, const tmPushVideo* push, PPixHand frame) {
    if (!gView) return;
    PrPixelFormat format = PrPixelFormat_Invalid;
    prRect bounds = {};
    csSDK_int32 row_bytes = 0;
    char* pixels = nullptr;
    if (gPPix->GetPixelFormat(frame, &format) || gPPix->GetBounds(frame, &bounds) ||
        gPPix->GetRowBytes(frame, &row_bytes) || gPPix->GetPixels(frame, PrPPixBufferAccess_ReadOnly, &pixels)) {
        count_drop();
        return;
    }
    const int64_t width = bounds.right - bounds.left;
    const int64_t height = bounds.bottom - bounds.top;
    const int64_t row = width * kBytesPerPixel;
    if (static_cast<uint32_t>(format) != kPixelFormatBgra8 || !pixels || width <= 0 || height <= 0 ||
        width * height > kMaxPixels || row_bytes < row) {
        count_drop();
        return;
    }
    Header* h = header();
    const uint32_t index = 1 - h->latest_slot;
    Slot* s = slot(index);
    const uint64_t seq = s->seq;
    store(&s->seq, seq + 1);
    unsigned char* out = reinterpret_cast<unsigned char*>(s + 1);
    for (int64_t y = 0; y < height; ++y)
        memcpy(out + y * row, pixels + (height - 1 - y) * static_cast<int64_t>(row_bytes), static_cast<size_t>(row));
    const uint64_t frame_no = h->published + 1;
    s->frame_no = frame_no;
    s->ticks = push->inTime;
    s->width = static_cast<uint32_t>(width);
    s->height = static_cast<uint32_t>(height);
    s->pixel_format = kPixelFormatBgra8;
    s->play_mode = static_cast<uint32_t>(push->inPlayMode);
    s->quality = static_cast<uint32_t>(push->inQuality);
    s->timeline_width = static_cast<uint32_t>(instance->inVideoWidth);
    s->timeline_height = static_cast<uint32_t>(instance->inVideoHeight);
    s->timeline_id = instance->inTimelineID;
    s->written_us = now_us();
    store(&s->seq, seq + 2);
    store(&h->latest_slot, index);
    store(&h->published, frame_no);
}

tmResult Startup(tmStdParms* parms, tmPluginInfo* info) {
    QueryPerformanceFrequency(&gFrequency);
    gBasic = parms->piSuites->utilFuncs->getSPBasicSuite();
    const void* suite = nullptr;
    if (!gBasic || gBasic->AcquireSuite(kPrSDKPPixSuite, kPrSDKPPixSuiteVersion, &suite) || !suite)
        return tmResult_ErrorUnsupported;
    gPPix = static_cast<PrSDKPPixSuite*>(const_cast<void*>(suite));
    strcpy_s(info->outIdentifier.mGUID, "3a6f1d52-8c47-4b0e-9e21-6f0c7d4b5a18");
    info->outInterfaceVersion = tmInterfaceVersion;
    info->outPriority = 0;
    info->outAudioAvailable = kPrFalse;
    info->outAudioDefaultEnabled = kPrFalse;
    info->outClockAvailable = kPrFalse;
    info->outVideoAvailable = kPrTrue;
    info->outVideoDefaultEnabled = kPrFalse;
    info->outHideInUI = kPrFalse;
    info->outHasSetup = kPrFalse;
    const wchar_t name[] = L"CutDeck Frame";
    for (size_t i = 0; i < sizeof(name) / sizeof(name[0]); ++i) info->outDisplayName[i] = static_cast<prUTF16Char>(name[i]);
    return tmResult_Success;
}

tmResult Shutdown(tmStdParms*) {
    close_mapping();
    if (gBasic && gPPix) gBasic->ReleaseSuite(kPrSDKPPixSuite, kPrSDKPPixSuiteVersion);
    gPPix = nullptr;
    return tmResult_Success;
}

tmResult NeedsReset(const tmStdParms*, prBool* reset) {
    *reset = kPrFalse;
    return tmResult_Success;
}

tmResult CreateInstance(const tmStdParms*, tmInstance* instance) {
    open_mapping();
    for (InstanceState& state : gInstances) {
        if (!state.used) {
            state = {instance->inInstanceID, true, false};
            return tmResult_Success;
        }
    }
    return tmResult_Success;
}

tmResult DisposeInstance(const tmStdParms*, tmInstance* instance) {
    if (InstanceState* state = find(instance->inInstanceID)) state->used = false;
    publish_active_count();
    return tmResult_Success;
}

tmResult QueryVideoMode(const tmStdParms*, const tmInstance*, csSDK_int32, tmVideoMode* mode) {
    mode->outWidth = 0;
    mode->outHeight = 0;
    mode->outPARNum = 0;
    mode->outPARDen = 0;
    mode->outFieldType = prFieldsNone;
    mode->outPixelFormat = static_cast<PrPixelFormat>(kPixelFormatBgra8);
    mode->outLatency = 0;
    return tmResult_Success;
}

tmResult ActivateDeactivate(const tmStdParms*, const tmInstance* instance, PrActivationEvent, prBool, prBool video) {
    if (InstanceState* state = find(instance->inInstanceID)) state->video = video != kPrFalse;
    publish_active_count();
    return tmResult_Success;
}

tmResult PushVideo(const tmStdParms*, const tmInstance* instance, const tmPushVideo* push) {
    if (push->inFrameCount > 0) take(instance, push, push->inFrames[0].inFrame);
    for (csSDK_size_t i = 0; i < push->inFrameCount; ++i) gPPix->Dispose(push->inFrames[i].inFrame);
    return tmResult_Success;
}

}  // namespace

extern "C" __declspec(dllexport) tmResult xTransmitEntry(csSDK_int32, prBool load, piSuitesPtr, tmModule* module) {
    if (load) {
        module->Startup = Startup;
        module->Shutdown = Shutdown;
        module->NeedsReset = NeedsReset;
        module->CreateInstance = CreateInstance;
        module->DisposeInstance = DisposeInstance;
        module->QueryVideoMode = QueryVideoMode;
        module->ActivateDeactivate = ActivateDeactivate;
        module->PushVideo = PushVideo;
    }
    return tmResult_Success;
}
