// Optional project-local RenderDoc. No global layer registration or keyboard automation.
#include "video_core/renderdoc.h"
#include "../third_party/renderdoc/renderdoc_app.h"
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#ifndef _WIN32
#include <dlfcn.h>
#endif

namespace VideoCore {
namespace { RENDERDOC_API_1_6_0* api = nullptr; }
void LoadRenderDoc() {
#ifndef _WIN32
    const char* library = std::getenv("KZSF_RENDERDOC_LIBRARY");
    if (!library || !*library) return;
    void* handle = dlopen(library, RTLD_NOW | RTLD_GLOBAL);
    auto get_api = handle ? reinterpret_cast<pRENDERDOC_GetAPI>(dlsym(handle, "RENDERDOC_GetAPI")) : nullptr;
    if (!get_api || get_api(eRENDERDOC_API_Version_1_6_0, reinterpret_cast<void**>(&api)) != 1) {
        std::fprintf(stderr, "KZSF RenderDoc: API load failed\n");
        return;
    }
    api->SetCaptureOptionU32(eRENDERDOC_Option_APIValidation, 0);
    api->SetCaptureOptionU32(eRENDERDOC_Option_CaptureCallstacks, 0);
    api->MaskOverlayBits(0, 0);
    if (const char* output = std::getenv("KZSF_RENDERDOC_OUTPUT")) api->SetCaptureFilePathTemplate(output);
    std::printf("KZSF RenderDoc: API ready\n");
#endif
}
bool IsRenderDocLoaded() { return api != nullptr; }
// The presenter calls these every frame. Automatic TriggerCapture owns the interval;
// forwarding these unconditional hooks would record every presented frame.
void StartCapture() {}
void EndCapture() {}
void TriggerCapture() { if (api) api->TriggerCapture(); }
void SetOutputDir(const std::filesystem::path& path, const std::string& prefix) {
    if (api) api->SetCaptureFilePathTemplate((path / prefix).string().c_str());
}
void PollCaptureRequest() {
    static const char* trigger = std::getenv("KZSF_RENDERDOC_TRIGGER");
    static uint32_t previous_captures = 0;
    static bool requested = false;
    if (!api || !trigger) return;
    if (requested && api->GetNumCaptures() > previous_captures) {
        std::ofstream(std::string(trigger) + ".done") << "complete\n";
        requested = false;
    }
    std::error_code error;
    if (std::filesystem::remove(trigger, error)) {
        previous_captures = api->GetNumCaptures();
        requested = true;
        api->TriggerCapture();
        std::printf("KZSF RenderDoc: capture requested\n");
    }
}
}
