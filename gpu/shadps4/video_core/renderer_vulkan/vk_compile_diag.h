#pragma once
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
namespace Vulkan {
// Opt-in per-job stages, written only for work above 1 ms.
struct CompileDiag {
    using Clock = std::chrono::steady_clock;
    static bool Enabled() {
        static const bool on = [] { const char* v = std::getenv("GOW3_COMPILE_DIAG"); return v && *v == '1'; }();
        return on;
    }
    const char* kind;
    uint64_t key;
    Clock::time_point last;
    explicit CompileDiag(const char* k, uint64_t h) : kind(k), key(h) {
        if (Enabled()) last = Clock::now();
    }
    static void Log(const char* kind, uint64_t key, const char* stage, double ms,
                    Clock::time_point end) {
        if (ms < 1.) return;
        const auto end_us =
            std::chrono::duration_cast<std::chrono::microseconds>(end.time_since_epoch()).count();
        std::fprintf(stderr, "[compile-stage] kind=%s key=%016llx stage=%s ms=%.3f end_us=%lld\n",
                     kind, static_cast<unsigned long long>(key), stage, ms,
                     static_cast<long long>(end_us));
    }
    void Mark(const char* stage) {
        if (!Enabled()) return;
        const auto now = Clock::now();
        Log(kind, key, stage, std::chrono::duration<double, std::milli>(now - last).count(), now);
        last = Clock::now();
    }
};
}
