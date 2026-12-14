#pragma once
#include <chrono>
#include <cstdlib>
#include <cstdint>
namespace Gow3Latency {
inline bool Enabled() {
    static const bool enabled = [] { const char* v = std::getenv("GOW3_INPUT_LATENCY_TRACE"); return v && v[0] == '1'; }();
    return enabled;
}
// Linux steady_clock uses CLOCK_MONOTONIC, also used by runtime_pad.c.
inline uint64_t NowUs() {
    return std::chrono::duration_cast<std::chrono::microseconds>(std::chrono::steady_clock::now().time_since_epoch()).count();
}
}
