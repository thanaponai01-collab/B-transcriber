// Drives CutDeckTransmit.cpp outside Premiere with fake SDK suites, for
// tests/test_transmit_plugin.py. Usage: harness <mapping name>. It pushes the frames the test
// expects, prints one line of counts, and exits when stdin closes.
#include <stdio.h>
#include <wchar.h>

static wchar_t gHarnessName[256];
#define CUTDECK_TRANSMIT_NAME gHarnessName
#include "CutDeckTransmit.cpp"

namespace harness {

constexpr int kWidth = 48;
constexpr int kHeight = 27;
constexpr int kRowBytes = kWidth * 4 + 64;

struct FakePPix {
    PrPixelFormat format;
    char pixels[kRowBytes * kHeight];
};

int gDisposed = 0;

prSuiteError Dispose(PPixHand) { ++gDisposed; return suiteError_NoError; }
prSuiteError GetPixels(PPixHand h, PrPPixBufferAccess, char** out) {
    *out = reinterpret_cast<FakePPix*>(h)->pixels;
    return suiteError_NoError;
}
prSuiteError GetBounds(PPixHand, prRect* r) {
    r->left = 0; r->top = 0; r->right = kWidth; r->bottom = kHeight;
    return suiteError_NoError;
}
prSuiteError GetRowBytes(PPixHand, csSDK_int32* out) { *out = kRowBytes; return suiteError_NoError; }
prSuiteError GetPixelFormat(PPixHand h, PrPixelFormat* out) {
    *out = reinterpret_cast<FakePPix*>(h)->format;
    return suiteError_NoError;
}

PrSDKPPixSuite gSuite;
SPErr Acquire(const char*, int, const void** suite) { *suite = &gSuite; return kSPNoError; }
SPErr Release(const char*, int) { return kSPNoError; }
SPBasicSuite gBasicSuite;
SPBasicSuite* GetBasic() { return &gBasicSuite; }

// Premiere's buffer is bottom-up: memory row r holds image row kHeight-1-r.
void paint(FakePPix* frame, PrPixelFormat format, int seed) {
    frame->format = format;
    memset(frame->pixels, 0xEE, sizeof(frame->pixels));
    for (int y = 0; y < kHeight; ++y)
        for (int x = 0; x < kWidth; ++x)
            for (int c = 0; c < 4; ++c)
                frame->pixels[(kHeight - 1 - y) * kRowBytes + x * 4 + c] =
                    static_cast<char>((x * 7 + y * 13 + c * 31 + seed) & 255);
}

tmResult push(tmModule& module, tmStdParms& parms, tmInstance& instance, FakePPix* frame, PrTime ticks) {
    tmLabeledFrame labeled = {reinterpret_cast<PPixHand>(frame), 0};
    tmPushVideo video = {};
    video.inTime = ticks;
    video.inPlayMode = playmode_Stopped;
    video.inQuality = kPrRenderQuality_High;
    video.inFrames = &labeled;
    video.inFrameCount = 1;
    return module.PushVideo(&parms, &instance, &video);
}

}  // namespace harness

int wmain(int argc, wchar_t** argv) {
    using namespace harness;
    if (argc != 2) return 2;
    wcsncpy_s(gHarnessName, argv[1], _TRUNCATE);
    gSuite.Dispose = Dispose;
    gSuite.GetPixels = GetPixels;
    gSuite.GetBounds = GetBounds;
    gSuite.GetRowBytes = GetRowBytes;
    gSuite.GetPixelFormat = GetPixelFormat;
    gBasicSuite.AcquireSuite = Acquire;
    gBasicSuite.ReleaseSuite = Release;
    PlugUtilFuncs utils = {};
    utils.getSPBasicSuite = GetBasic;
    piSuites suites = {};
    suites.utilFuncs = &utils;

    tmModule module = {};
    xTransmitEntry(0, kPrTrue, &suites, &module);
    tmStdParms parms = {};
    parms.piSuites = &suites;
    tmPluginInfo info = {};
    if (module.Startup(&parms, &info) != tmResult_Success) return 3;

    tmInstance instance = {};
    instance.inInstanceID = 1;
    instance.inTimelineID = 42;
    instance.inVideoWidth = kWidth;
    instance.inVideoHeight = kHeight;
    module.CreateInstance(&parms, &instance);
    module.ActivateDeactivate(&parms, &instance, PrActivationEvent_PlayerActivated, kPrTrue, kPrTrue);

    static FakePPix good, wrong_format;
    paint(&good, static_cast<PrPixelFormat>(kPixelFormatBgra8), 5);
    paint(&wrong_format, PrPixelFormat_BGRA_4444_32f, 9);
    push(module, parms, instance, &good, 254016000000);
    push(module, parms, instance, &wrong_format, 508032000000);
    printf("disposed=%d width=%d height=%d row_bytes=%d\n", gDisposed, kWidth, kHeight, kRowBytes);
    fflush(stdout);

    getchar();
    module.Shutdown(&parms);
    return 0;
}
