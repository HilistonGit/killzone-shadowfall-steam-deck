// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <charconv>
#include <cstdint>
#include <string_view>
#include <vector>

namespace Gow3Staging {
struct ReserveEntry { unsigned type, mib, count; };
struct ReservePlan {
    bool valid = false;
    unsigned total_mib = 0;
    std::array<unsigned, 3> ring_blocks{};
    std::vector<ReserveEntry> dedicated;
};
// h/d:size-in-MiB:count. 16 MiB entries are rings, larger ones dedicated.
// Parse the entire plan before allocating anything; malformed/over-budget plans
// leave the legacy policy in effect. Arithmetic is bounded before multiplication.
inline ReservePlan ParseReserve(std::string_view layout, unsigned budget_mib) {
    ReservePlan plan;
    if (layout.empty() || budget_mib > 512 || budget_mib < 16) return {};
    while (!layout.empty()) {
        const auto comma = layout.find(',');
        auto entry = layout.substr(0, comma);
        if (entry.size() < 6 || entry[1] != ':' || (entry[0] != 'h' && entry[0] != 'd')) return {};
        const unsigned type = entry[0] == 'h' ? 1 : 0;
        entry.remove_prefix(2);
        const auto colon = entry.find(':');
        if (colon == entry.npos) return {};
        unsigned mib = 0, count = 0;
        auto number = [](std::string_view text, unsigned& out) {
            auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), out);
            return error == std::errc{} && end == text.data() + text.size();
        };
        if (!number(entry.substr(0, colon), mib) || !number(entry.substr(colon + 1), count) ||
            mib < 16 || mib > 256 || mib % 8 || !count || count > 32 ||
            count > (budget_mib - plan.total_mib) / mib) return {};
        plan.total_mib += mib * count;
        if (mib == 16) plan.ring_blocks[type] += count;
        else plan.dedicated.push_back({type, mib, count});
        if (comma == layout.npos) break;
        layout.remove_prefix(comma + 1);
        if (layout.empty()) return {};
    }
    plan.valid = true;
    return plan;
}
} // namespace Gow3Staging
