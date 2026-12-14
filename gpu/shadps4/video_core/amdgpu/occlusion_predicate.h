// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <span>
namespace AmdGpu {
// Southern Islands ZPASS pairs: start/end counters each carry validity in bit 63.
inline bool OcclusionPass(std::span<const std::uint64_t> counters, bool draw_visible) {
    if (counters.empty() || counters.size() % 2) return true;
    bool visible = false;
    constexpr std::uint64_t valid = std::uint64_t{1} << 63;
    for (std::size_t i = 0; i < counters.size(); i += 2) {
        if (!(counters[i] & valid) || !(counters[i+1] & valid)) return true;
        visible |= ((counters[i+1] - counters[i]) & ~valid) != 0;
    }
    return visible == draw_visible;
}
inline bool ContinueOcclusion(bool previous, bool pass, bool active, bool continuation) {
    return continuation && active ? previous || pass : pass;
}
}
