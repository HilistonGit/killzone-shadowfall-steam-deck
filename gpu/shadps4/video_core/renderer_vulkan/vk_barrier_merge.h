// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <initializer_list>
#include <limits>
#include <span>

namespace Vulkan {
// VkImageMemoryBarrier2 and its Vulkan-Hpp counterpart have the same fields.
// Merge only disjoint adjacent rectangles with IDENTICAL synchronization scopes.
// No sorting, layout transition removal, or widening to untouched subresources.
template <class Barrier>
bool MergeAdjacentImageBarriers(Barrier& a, const Barrier& b, bool layers) {
    if (a.pNext || b.pNext || a.sType != b.sType || a.image != b.image ||
        a.srcStageMask != b.srcStageMask || a.dstStageMask != b.dstStageMask ||
        a.srcAccessMask != b.srcAccessMask || a.dstAccessMask != b.dstAccessMask ||
        a.oldLayout != b.oldLayout || a.newLayout != b.newLayout ||
        a.srcQueueFamilyIndex != b.srcQueueFamilyIndex ||
        a.dstQueueFamilyIndex != b.dstQueueFamilyIndex ||
        a.subresourceRange.aspectMask != b.subresourceRange.aspectMask) return false;
    auto& x = a.subresourceRange;
    const auto& y = b.subresourceRange;
    constexpr auto remaining = std::numeric_limits<uint32_t>::max();
    if (!x.levelCount || !y.levelCount || !x.layerCount || !y.layerCount ||
        x.levelCount == remaining || y.levelCount == remaining ||
        x.layerCount == remaining || y.layerCount == remaining) return false;
    if (layers) {
        if (x.baseMipLevel != y.baseMipLevel || x.levelCount != y.levelCount ||
            uint64_t(x.baseArrayLayer) + x.layerCount != y.baseArrayLayer ||
            uint64_t(x.layerCount) + y.layerCount >= remaining) return false;
        x.layerCount += y.layerCount;
    } else {
        if (x.baseArrayLayer != y.baseArrayLayer || x.layerCount != y.layerCount ||
            uint64_t(x.baseMipLevel) + x.levelCount != y.baseMipLevel ||
            uint64_t(x.levelCount) + y.levelCount >= remaining) return false;
        x.levelCount += y.levelCount;
    }
    return true;
}

template <class Barrier>
size_t CompactImageBarriers(std::span<Barrier> barriers) {
    size_t count = barriers.size();
    // Image::GetBarriers emits mip-major, layer-minor runs. First join layers,
    // then join their completed mip ranges. The sequence of dependencies stays.
    for (bool layers : {true, false}) {
        size_t output = 0;
        for (size_t i = 0; i < count; ++i) {
            if (output && MergeAdjacentImageBarriers(barriers[output - 1], barriers[i], layers)) continue;
            if (output != i) barriers[output] = barriers[i];
            ++output;
        }
        count = output;
    }
    return count;
}
} // namespace Vulkan
