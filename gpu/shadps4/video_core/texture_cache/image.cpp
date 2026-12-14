// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include <string_view>
#include "gow3_streaming_diag.h"
#include "gow3_toggles.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <deque>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <mutex>
#include <ranges>
#include "common/assert.h"
#include "video_core/renderer_vulkan/liverpool_to_vk.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_runtime.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/texture_cache/blit_helper.h"
#include "video_core/texture_cache/image.h"

#include <vk_mem_alloc.h>

namespace VideoCore {

using namespace Vulkan;

Common::IncrementalIdProvider<u64> Image::global_image_uid{};

static vk::ImageUsageFlags ImageUsageFlags(const Vulkan::Instance& instance,
                                           const ImageInfo& info) {
    vk::ImageUsageFlags usage = vk::ImageUsageFlagBits::eTransferSrc |
                                vk::ImageUsageFlagBits::eTransferDst |
                                vk::ImageUsageFlagBits::eSampled;
    if (!info.props.is_block) {
        if (info.props.is_depth) {
            usage |= vk::ImageUsageFlagBits::eDepthStencilAttachment;
        } else {
            usage |= vk::ImageUsageFlagBits::eColorAttachment;
            if (instance.IsAttachmentFeedbackLoopLayoutSupported()) {
                usage |= vk::ImageUsageFlagBits::eAttachmentFeedbackLoopEXT;
            }
            // Always create images with storage flag to avoid needing re-creation in case of e.g
            // compute clears This sacrifices a bit of performance but is less work. ExtendedUsage
            // flag is also used.
            usage |= vk::ImageUsageFlagBits::eStorage;
        }
    } else {
        // Similarly to above, we specify storage usage. This is typically not supported by
        // compressed formats, but may be used for uncompressed views. In order to satisfy this,
        // we will also specify the extended usage bit.
        usage |= vk::ImageUsageFlagBits::eStorage;
    }

    return usage;
}

static vk::ImageType ConvertImageType(AmdGpu::ImageType type) noexcept {
    switch (type) {
    case AmdGpu::ImageType::Color1D:
    case AmdGpu::ImageType::Color1DArray:
        return vk::ImageType::e1D;
    case AmdGpu::ImageType::Color2D:
    case AmdGpu::ImageType::Color2DMsaa:
    case AmdGpu::ImageType::Color2DArray:
        return vk::ImageType::e2D;
    case AmdGpu::ImageType::Color3D:
        return vk::ImageType::e3D;
    default:
        UNREACHABLE();
    }
}

static vk::FormatFeatureFlags2 FormatFeatureFlags(const vk::ImageUsageFlags usage_flags) {
    vk::FormatFeatureFlags2 feature_flags{};
    if (usage_flags & vk::ImageUsageFlagBits::eTransferSrc) {
        feature_flags |= vk::FormatFeatureFlagBits2::eTransferSrc;
    }
    if (usage_flags & vk::ImageUsageFlagBits::eTransferDst) {
        feature_flags |= vk::FormatFeatureFlagBits2::eTransferDst;
    }
    if (usage_flags & vk::ImageUsageFlagBits::eSampled) {
        feature_flags |= vk::FormatFeatureFlagBits2::eSampledImage;
    }
    if (usage_flags & vk::ImageUsageFlagBits::eColorAttachment) {
        feature_flags |= vk::FormatFeatureFlagBits2::eColorAttachment;
    }
    if (usage_flags & vk::ImageUsageFlagBits::eDepthStencilAttachment) {
        feature_flags |= vk::FormatFeatureFlagBits2::eDepthStencilAttachment;
    }
    // Note: StorageImage is intentionally ignored for now since it is always set, and can mess up
    // compatibility checks.
    return feature_flags;
}

namespace {
// gow3: host images alive by format (VRAM report).
struct ImageMemory {
    std::mutex mutex;
    std::map<u32, std::pair<u64, u64>> by_format; ///< format -> (count, bytes)
    u64 count = 0, bytes = 0;
};
ImageMemory& LiveImages() {
    static ImageMemory memory;
    return memory;
}
void NoteImage(VmaAllocator allocator, VmaAllocation allocation, const vk::ImageCreateInfo& ci, bool created) {
    StreamingDiag::Scope timing{StreamingDiag::ImageAccounting};
    VmaAllocationInfo info{};
    vmaGetAllocationInfo(allocator, allocation, &info);
    auto& m = LiveImages();
    std::scoped_lock lock{m.mutex};
    static const bool trace_target = [] {
        const char* value = std::getenv("GOW3_TRACE_IMAGE_LIFETIME");
        return value && std::string_view(value) == "1";
    }();
    if (trace_target && info.size == 11206656) {
        const auto us = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        std::printf("Image lifetime: %s ts_us=%lld allocation=%p format=%u extent=%ux%ux%u "
                    "mips=%u layers=%u samples=%u usage=%x flags=%x tiling=%u type=%u memory_type=%u\n",
                    created ? "create" : "release", static_cast<long long>(us),
                    static_cast<void*>(allocation), u32(ci.format), ci.extent.width, ci.extent.height,
                    ci.extent.depth, ci.mipLevels, ci.arrayLayers, u32(ci.samples), u32(ci.usage),
                    u32(ci.flags), u32(ci.tiling), u32(ci.imageType), info.memoryType);
    }
    auto& entry = m.by_format[u32(ci.format)];
    if (created) {
        ++entry.first, entry.second += info.size, ++m.count, m.bytes += info.size;
    } else {
        --entry.first, entry.second -= info.size, --m.count, m.bytes -= info.size;
    }
}
} // namespace

namespace {
struct ImageReserve { VmaPool pool{}; VmaPool overflow{}; u32 memory_type{}; };
std::mutex reserve_mutex;
std::map<VmaAllocator, ImageReserve> image_reserves;
using ReuseClock = std::chrono::steady_clock;
struct RetiredImage {
    vk::ImageCreateInfo ci;
    vk::Image image;
    VmaAllocation allocation;
    ReuseClock::time_point retired;
};
std::map<VmaAllocator, std::deque<RetiredImage>> retired_images;
constexpr VkDeviceSize reuse_bytes = 11206656;

bool ReuseCandidate(const vk::ImageCreateInfo& ci) {
    static const bool enabled = [] {
        const char* value = std::getenv("GOW3_REUSE_STREAM_IMAGES");
        return value && std::string_view(value) == "1";
    }();
    return enabled && !ci.pNext && !ci.pQueueFamilyIndices && ci.queueFamilyIndexCount == 0 &&
           ci.sharingMode == vk::SharingMode::eExclusive && ci.initialLayout == vk::ImageLayout::eUndefined &&
           ci.imageType == vk::ImageType::e2D && ci.extent.height == 4096 && ci.extent.depth == 1 &&
           (ci.extent.width == 4096 || ci.extent.width == 2048) && ci.mipLevels == 13 &&
           ci.arrayLayers == 1 && ci.samples == vk::SampleCountFlagBits::e1;
}

void DropOldest(VmaAllocator allocator, std::deque<RetiredImage>& entries) {
    const auto& entry = entries.front();
    vmaDestroyImage(allocator, entry.image, entry.allocation);
    entries.pop_front();
}

ImageReserve GetImageReserve(VmaAllocator allocator) {
    static const bool enabled = [] {
        const char* value = std::getenv("GOW3_IMAGE_RESERVE_MB");
        return value && *value && *value != '0';
    }();
    if (!enabled) return {};
    std::scoped_lock lock{reserve_mutex};
    auto it = image_reserves.find(allocator);
    return it == image_reserves.end() ? ImageReserve{} : it->second;
}
}

// Query the actual resource, including dedicated-allocation requirements.
// VMA rejects mandatory dedicated allocations in a fixed-block pool (and asserts
// in debug builds), so they must bypass it before calling vmaCreateImage.
static bool CanUseImageReserve(VmaAllocator allocator, const VkImageCreateInfo& info,
                               u32 memory_type, VkDeviceSize* required_bytes = nullptr) {
    VmaAllocatorInfo owner{};
    vmaGetAllocatorInfo(allocator, &owner);
    const auto& api = VULKAN_HPP_DEFAULT_DISPATCHER;
    VkImage probe{};
    if (api.vkCreateImage(owner.device, &info, nullptr, &probe) != VK_SUCCESS) return false;
    VkMemoryDedicatedRequirements dedicated{VK_STRUCTURE_TYPE_MEMORY_DEDICATED_REQUIREMENTS};
    VkMemoryRequirements2 requirements{VK_STRUCTURE_TYPE_MEMORY_REQUIREMENTS_2, &dedicated};
    const VkImageMemoryRequirementsInfo2 query{VK_STRUCTURE_TYPE_IMAGE_MEMORY_REQUIREMENTS_INFO_2,
                                              nullptr, probe};
    api.vkGetImageMemoryRequirements2(owner.device, &query, &requirements);
    if (required_bytes) *required_bytes = requirements.memoryRequirements.size;
    api.vkDestroyImage(owner.device, probe, nullptr);
    return !dedicated.requiresDedicatedAllocation &&
           (requirements.memoryRequirements.memoryTypeBits & (1u << memory_type));
}

void InitializeImageReserve(VmaAllocator allocator) {
    const char* value = std::getenv("GOW3_IMAGE_RESERVE_MB");
    if (!value || !*value) return;
    char* end{};
    const unsigned long mib = std::strtoul(value, &end, 10);
    if (*end || !mib || mib > 4096 || mib % 64) return;
    const VkImageCreateInfo probe{
        .sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
        .imageType = VK_IMAGE_TYPE_2D, .format = VK_FORMAT_R8G8B8A8_UNORM,
        .extent = {1024, 1024, 1}, .mipLevels = 1, .arrayLayers = 1,
        .samples = VK_SAMPLE_COUNT_1_BIT, .tiling = VK_IMAGE_TILING_OPTIMAL,
        .usage = VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
        .initialLayout = VK_IMAGE_LAYOUT_UNDEFINED,
    };
    const VmaAllocationCreateInfo allocation{
        .flags = VMA_ALLOCATION_CREATE_WITHIN_BUDGET_BIT,
        .usage = VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE,
    };
    ImageReserve reserve;
    if (vmaFindMemoryTypeIndexForImageInfo(allocator, &probe, &allocation,
                                         &reserve.memory_type) != VK_SUCCESS) return;
    VmaBudget budgets[VK_MAX_MEMORY_HEAPS]{};
    vmaGetHeapBudgets(allocator, budgets);
    const VkPhysicalDeviceMemoryProperties* properties{};
    vmaGetMemoryProperties(allocator, &properties);
    const auto& budget = budgets[properties->memoryTypes[reserve.memory_type].heapIndex];
    const VkDeviceSize bytes = VkDeviceSize(mib) << 20;
    if (budget.usage >= budget.budget || bytes > budget.budget - budget.usage) return;
    // Large opt-in reserves are committed before level loading in bounded
    // blocks. Runtime allocation never grows this pool; incompatible images
    // and exhaustion retain the normal VMA path below.
    VkDeviceSize block_bytes = mib <= 512 ? bytes : VkDeviceSize(256) << 20;
    if (const char* block_env = std::getenv("GOW3_IMAGE_RESERVE_BLOCK_MB")) {
        char* block_end{};
        const auto block_mib = std::strtoul(block_env, &block_end, 10);
        if (block_end != block_env && !*block_end && block_mib >= 64 && block_mib <= 1024 &&
            (block_mib & (block_mib - 1)) == 0 && mib % block_mib == 0) {
            block_bytes = VkDeviceSize(block_mib) << 20;
        }
    }
    std::printf("GPU: image reserve block size %llu MiB, total %lu MiB\n",
                (unsigned long long)(block_bytes >> 20), mib);
    const size_t block_count = size_t(bytes / block_bytes);
    if (bytes % block_bytes) return;
    const char* overflow_env = std::getenv("GOW3_IMAGE_RESERVE_LARGE_OVERFLOW");
    const bool split = block_count >= 2 && overflow_env && std::string_view(overflow_env) == "1";
    const size_t general_blocks = block_count - size_t(split);
    VmaPoolCreateInfo pool{
        .memoryTypeIndex = reserve.memory_type,
        .blockSize = block_bytes, .minBlockCount = general_blocks, .maxBlockCount = general_blocks,
    };
    const VkResult result = vmaCreatePool(allocator, &pool, &reserve.pool);
    if (result != VK_SUCCESS) {
        std::printf("GPU: image reserve unavailable (%d); normal allocation retained\n", result);
        return;
    }
    if (split) {
        pool.minBlockCount = pool.maxBlockCount = 1;
        if (vmaCreatePool(allocator, &pool, &reserve.overflow) != VK_SUCCESS) {
            vmaDestroyPool(allocator, reserve.pool);
            std::printf("GPU: split image reserve unavailable; normal allocation retained\n");
            return;
        }
    }
    std::scoped_lock lock{reserve_mutex};
    image_reserves.emplace(allocator, reserve);
    std::printf("GPU: image reserve %lu MiB, memory type %u; bounded pool with normal fallback\n",
                mib, reserve.memory_type);
}

void DestroyImageReserve(VmaAllocator allocator) {
    std::scoped_lock lock{reserve_mutex};
    if (auto cached = retired_images.find(allocator); cached != retired_images.end()) {
        while (!cached->second.empty()) DropOldest(allocator, cached->second);
        retired_images.erase(cached);
    }
    auto it = image_reserves.find(allocator);
    if (it != image_reserves.end()) {
        if (it->second.overflow) vmaDestroyPool(allocator, it->second.overflow);
        vmaDestroyPool(allocator, it->second.pool);
        image_reserves.erase(it);
    }
}

static VmaStatistics ImagePoolUsage(VmaAllocator allocator, const ImageReserve& reserve) {
    VmaStatistics total{};
    vmaGetPoolStatistics(allocator, reserve.pool, &total);
    if (reserve.overflow) {
        VmaStatistics extra{};
        vmaGetPoolStatistics(allocator, reserve.overflow, &extra);
        total.blockBytes += extra.blockBytes;
        total.allocationBytes += extra.allocationBytes;
        total.allocationCount += extra.allocationCount;
        total.blockCount += extra.blockCount;
    }
    return total;
}

u64 ReusableImageReserveBytes(VmaAllocator allocator) {
    const auto reserve = GetImageReserve(allocator);
    if (!reserve.pool) return 0;
    const auto stats = ImagePoolUsage(allocator, reserve);
    return stats.blockBytes - stats.allocationBytes;
}

void ReportImageMemory() {
    {
        std::scoped_lock lock{reserve_mutex};
        for (const auto& [allocator, reserve] : image_reserves) {
            const auto stats = ImagePoolUsage(allocator, reserve);
            std::printf("VRAM: image reserve %u allocations, %llu MiB used / %llu MiB reserved\n",
                        stats.allocationCount, (unsigned long long)(stats.allocationBytes >> 20),
                        (unsigned long long)(stats.blockBytes >> 20));
        }
    }
    auto& m = LiveImages();
    std::vector<std::pair<u64, std::pair<u32, u64>>> formats;
    {
        std::scoped_lock lock{m.mutex};
        std::printf("VRAM:   host images alive %llu, %llu MiB; largest formats:", m.count,
                    (unsigned long long)(m.bytes >> 20));
        for (const auto& [format, entry] : m.by_format) {
            formats.push_back({entry.second, {format, u32(entry.first)}});
        }
    }
    std::sort(formats.rbegin(), formats.rend());
    for (size_t i = 0; i < formats.size() && i < 8; ++i) {
        std::printf(" %s x%u %llu MiB", vk::to_string(vk::Format(formats[i].second.first)).c_str(),
                    formats[i].second.second, (unsigned long long)(formats[i].first >> 20));
    }
    std::printf("\n");
}

UniqueImage::~UniqueImage() {
    if (image) {
        NoteImage(allocator, allocation, image_ci, false);
        vmaDestroyImage(allocator, image, allocation);
    }
}

void UniqueImage::Destroy() {
    if (image) {
        NoteImage(allocator, allocation, image_ci, false);
        vmaDestroyImage(allocator, image, allocation);
        image = vk::Image{};
        allocation = {};
    }
}

void UniqueImage::RetireCompleted() {
    if (!image || size_bytes != reuse_bytes || !ReuseCandidate(image_ci)) return;
    std::scoped_lock lock{reserve_mutex};
    if (!image_reserves.contains(allocator)) return;
    auto& entries = retired_images[allocator];
    if (entries.size() == 2) DropOldest(allocator, entries);
    entries.push_back({image_ci, image, allocation, ReuseClock::now()});
    NoteImage(allocator, allocation, image_ci, false);
    image = vk::Image{};
    allocation = {};
    size_bytes = 0;
}

void UniqueImage::Create(const vk::ImageCreateInfo& image_ci) {
    StreamingDiag::ImageContext image_context;
    StreamingDiag::Scope timing{StreamingDiag::ImageAlloc};
    this->image_ci = image_ci;
    ASSERT(!image);
    if (ReuseCandidate(image_ci)) {
        std::scoped_lock lock{reserve_mutex};
        const auto cached = retired_images.find(allocator);
        if (cached != retired_images.end()) {
            auto& entries = cached->second;
            const auto cutoff = ReuseClock::now() - std::chrono::seconds(2);
            while (!entries.empty() && entries.front().retired < cutoff) DropOldest(allocator, entries);
            const auto it = std::ranges::find(entries, image_ci, &RetiredImage::ci);
            if (it != entries.end()) {
                image = it->image;
                allocation = it->allocation;
                size_bytes = reuse_bytes;
                entries.erase(it);
                NoteImage(allocator, allocation, image_ci, true);
                if (StreamingDiag::Enabled()) std::printf("Image reuse: completed backing adopted\n");
                return;
            }
        }
    }
    const VmaAllocationCreateInfo alloc_ci = {
        .flags = VMA_ALLOCATION_CREATE_WITHIN_BUDGET_BIT,
        .usage = VMA_MEMORY_USAGE_AUTO_PREFER_DEVICE,
        .requiredFlags = 0,
        .preferredFlags = 0,
        .pool = VK_NULL_HANDLE,
        .pUserData = nullptr,
    };

    const VkImageCreateInfo image_ci_unsafe = static_cast<VkImageCreateInfo>(image_ci);
    VkImage unsafe_image{};
    VmaAllocationInfo alloc_info{};
    VkResult result = VK_ERROR_OUT_OF_DEVICE_MEMORY;
    // Select with the exact image description. Formats, usage, tiling and extension
    // chains may require a different memory type than the startup probe.
    const auto reserve = GetImageReserve(allocator);
    VkDeviceSize reserve_request_bytes{};
    if (reserve.pool && CanUseImageReserve(allocator, image_ci_unsafe, reserve.memory_type,
                                          &reserve_request_bytes)) {
        auto pooled = alloc_ci;
        pooled.pool = reserve.pool;
        pooled.flags |= VMA_ALLOCATION_CREATE_NEVER_ALLOCATE_BIT;
        result = vmaCreateImage(allocator, &image_ci_unsafe, &pooled, &unsafe_image,
                                &allocation, &alloc_info);
        // Preserve one block for large images that cannot fit the remaining general ranges.
        if (result == VK_ERROR_OUT_OF_DEVICE_MEMORY && reserve.overflow &&
            reserve_request_bytes >= (VkDeviceSize(5) << 20)) {
            pooled.pool = reserve.overflow;
            result = vmaCreateImage(allocator, &image_ci_unsafe, &pooled, &unsafe_image,
                                    &allocation, &alloc_info);
        }
        if (result != VK_SUCCESS && StreamingDiag::Enabled()) {
            static std::atomic<unsigned> misses{0};
            if (misses.fetch_add(1, std::memory_order_relaxed) < 128) {
                VmaDetailedStatistics stats{};
                vmaCalculatePoolStatistics(allocator, reserve.pool, &stats);
                std::printf("Image reserve miss: request=%llu free=%llu largest=%llu allocations=%u result=%d\n",
                    (unsigned long long)reserve_request_bytes,
                    (unsigned long long)(stats.statistics.blockBytes - stats.statistics.allocationBytes),
                    (unsigned long long)stats.unusedRangeSizeMax, stats.statistics.allocationCount,
                    int(result));
            }
        }
    }
    // Pool exhaustion, an incompatible memory type or mandatory dedicated
    // allocation uses the existing path; no resource is omitted or substituted.
    if (result != VK_SUCCESS)
        result = vmaCreateImage(allocator, &image_ci_unsafe, &alloc_ci, &unsafe_image,
                                &allocation, &alloc_info);
    // Over Windows' VRAM budget (it moves with the other programs open): let the driver page to
    // system memory instead of closing the game.
    if (result == VK_ERROR_OUT_OF_DEVICE_MEMORY) {
        VmaAllocationCreateInfo retry_ci = alloc_ci;
        retry_ci.flags &= ~VMA_ALLOCATION_CREATE_WITHIN_BUDGET_BIT;
        result = vmaCreateImage(allocator, &image_ci_unsafe, &retry_ci, &unsafe_image, &allocation,
                                &alloc_info);
        static std::atomic<u32> reports{0};
        if (reports.fetch_add(1, std::memory_order_relaxed) < 20) {
            std::printf("VRAM: image %ux%u refused by the budget; over it %s\n",
                        image_ci.extent.width, image_ci.extent.height,
                        result == VK_SUCCESS ? "instead" : "failed too");
        }
    }
    ASSERT_MSG(result == VK_SUCCESS, "Failed allocating image with error {}",
               vk::to_string(vk::Result{result}));
    image = vk::Image{unsafe_image};
    size_bytes = alloc_info.size;
    NoteImage(allocator, allocation, image_ci, true);
}

Image::Image(const Vulkan::Instance& instance, Vulkan::Runtime& runtime_,
             Common::SlotVector<ImageView>& slot_image_views_, const ImageInfo& info_)
    : guest_begin{info_.guest_address}, guest_end{info_.guest_address + info_.guest_size},
      info{info_}, runtime{&runtime_}, slot_image_views{&slot_image_views_} {
    Gow3Stats::Timer timer{Gow3Stats::t_image_create};
    if (info.pixel_format == vk::Format::eUndefined) {
        return;
    }

    image_uid = global_image_uid.Next();
    mip_hashes.resize(info.resources.levels);
    vk::ImageCreateFlags flags{vk::ImageCreateFlagBits::eMutableFormat |
                               vk::ImageCreateFlagBits::eExtendedUsage};
    if (info.props.is_volume) {
        flags |= vk::ImageCreateFlagBits::e2DArrayCompatible;
        if (instance.Is2dViewOf3dSupported()) {
            flags |= vk::ImageCreateFlagBits::e2DViewCompatibleEXT;
        }
    }
    if (info.props.is_block && instance.IsBlockTexelViewSupported()) {
        flags |= vk::ImageCreateFlagBits::eBlockTexelViewCompatible;
    }

    usage_flags = ImageUsageFlags(instance, info);
    format_features = FormatFeatureFlags(usage_flags);
    if (info.props.is_depth) {
        aspect_mask = vk::ImageAspectFlagBits::eDepth;
        if (info.props.has_stencil) {
            aspect_mask |= vk::ImageAspectFlagBits::eStencil;
        }
    }

    constexpr auto tiling = vk::ImageTiling::eOptimal;
    const auto supported_format = instance.GetSupportedFormat(info.pixel_format, format_features);
    vk::PhysicalDeviceImageFormatInfo2 format_info{
        .format = supported_format,
        .type = ConvertImageType(info.type),
        .tiling = tiling,
        .usage = usage_flags,
        .flags = flags,
    };
    const auto query_format=[&] {
        StreamingDiag::Scope timing{StreamingDiag::ImageFormatQuery};
        return instance.GetPhysicalDevice().getImageFormatProperties2(format_info);
    };
    auto image_format_properties=query_format();
    // gow3: storage usage is speculative (see ImageUsageFlags). Drivers that refuse it for a
    // format (AMD's Windows driver for BC6H) get the image without it: creating the unsupported
    // combination anyway loses the device a few frames later.
    if (image_format_properties.result == vk::Result::eErrorFormatNotSupported &&
        (usage_flags & vk::ImageUsageFlagBits::eStorage)) {
        format_info.usage = usage_flags & ~vk::ImageUsageFlagBits::eStorage;
        image_format_properties = query_format();
        if (image_format_properties.result == vk::Result::eSuccess) {
            usage_flags = format_info.usage;
            format_features = FormatFeatureFlags(usage_flags);
        } else {
            format_info.usage = usage_flags;
        }
    }
    if (image_format_properties.result == vk::Result::eErrorFormatNotSupported) {
        LOG_ERROR(Render_Vulkan, "image format {} type {} is not supported (flags {}, usage {})",
                  vk::to_string(supported_format), vk::to_string(format_info.type),
                  vk::to_string(format_info.flags), vk::to_string(format_info.usage));
    }
    supported_samples = image_format_properties.result == vk::Result::eSuccess
                            ? image_format_properties.value.imageFormatProperties.sampleCounts
                            : vk::SampleCountFlagBits::e1;

    const vk::ImageCreateInfo image_ci = {
        .flags = flags,
        .imageType = ConvertImageType(info.type),
        .format = supported_format,
        .extent{
            .width = info.size.width,
            .height = info.size.height,
            .depth = info.size.depth,
        },
        .mipLevels = static_cast<u32>(info.resources.levels),
        .arrayLayers = static_cast<u32>(info.resources.layers),
        .samples = LiverpoolToVK::NumSamples(info.num_samples, supported_samples),
        .tiling = tiling,
        .usage = usage_flags,
        .initialLayout = vk::ImageLayout::eUndefined,
    };

    backing = &backing_images.emplace_back();
    backing->num_samples = info.num_samples;
    backing->image = UniqueImage{instance.GetDevice(), instance.GetAllocator()};
    backing->image.Create(image_ci);

    Vulkan::SetObjectName(instance.GetDevice(), GetImage(),
                          "Image {}x{}x{} {} {} {:#x}:{:#x} L:{} M:{} S:{}", info.size.width,
                          info.size.height, info.size.depth, AmdGpu::NameOf(info.tile_mode),
                          vk::to_string(info.pixel_format), info.guest_address, info.guest_size,
                          info.resources.layers, info.resources.levels, info.num_samples);
}

Image::~Image() = default;

ImageView& Image::FindView(const ImageViewInfo& view_info, bool ensure_guest_samples) {
    if (ensure_guest_samples && backing->num_samples > 1 != info.num_samples > 1) {
        runtime->SetBackingSamples(this, info.num_samples);
    }
    const auto& view_infos = backing->image_view_infos;
    if (backing->last_view < view_infos.size() && view_infos[backing->last_view] == view_info) {
        return (*slot_image_views)[backing->image_view_ids[backing->last_view]];
    }
    const auto it = std::ranges::find(view_infos, view_info);
    if (it != view_infos.end()) {
        backing->last_view = static_cast<u32>(std::distance(view_infos.begin(), it));
        const auto view_id = backing->image_view_ids[backing->last_view];
        return (*slot_image_views)[view_id];
    }
    const auto view_id = slot_image_views->insert(runtime->GetInstance(), view_info, *this);
    backing->image_view_infos.emplace_back(view_info);
    backing->image_view_ids.emplace_back(view_id);
    return (*slot_image_views)[view_id];
}

void Image::GetBarriers(Barriers& barriers, vk::ImageLayout dst_layout, vk::AccessFlags2 dst_mask,
                        vk::PipelineStageFlags2 dst_stage,
                        std::optional<SubresourceRange> subres_range) {
    auto& last_state = backing->state;
    auto& subresource_states = backing->subresource_states;

    const bool needs_partial_transition =
        subres_range &&
        (subres_range->base != SubresourceBase{} || subres_range->extent != info.resources);
    const bool partially_transited = !subresource_states.empty();

    if (needs_partial_transition || partially_transited) {
        if (!partially_transited) {
            subresource_states.resize(info.resources.levels * info.resources.layers);
            std::fill(subresource_states.begin(), subresource_states.end(), last_state);
        }

        // In case of partial transition, we need to change the specified subresources only.
        // Otherwise all subresources need to be set to the same state so we can use a full
        // resource transition for the next time.
        const auto mips =
            needs_partial_transition
                ? std::ranges::views::iota(subres_range->base.level,
                                           subres_range->base.level + subres_range->extent.levels)
                : std::views::iota(0u, info.resources.levels);
        const auto layers =
            needs_partial_transition
                ? std::ranges::views::iota(subres_range->base.layer,
                                           subres_range->base.layer + subres_range->extent.layers)
                : std::views::iota(0u, info.resources.layers);

        for (u32 mip : mips) {
            for (u32 layer : layers) {
                // NOTE: these loops may produce a lot of small barriers.
                // If this becomes a problem, we can optimize it by merging adjacent barriers.
                const auto subres_idx = mip * info.resources.layers + layer;
                ASSERT(subres_idx < subresource_states.size());
                auto& state = subresource_states[subres_idx];

                constexpr auto write_flags = vk::AccessFlagBits2::eTransferWrite |
                                             vk::AccessFlagBits2::eShaderWrite |
                                             vk::AccessFlagBits2::eMemoryWrite;
                const bool is_write = static_cast<bool>(state.access_mask & write_flags);
                if (state.layout != dst_layout || state.access_mask != dst_mask || is_write) {
                    barriers.emplace_back(vk::ImageMemoryBarrier2{
                        .srcStageMask = state.pl_stage,
                        .srcAccessMask = state.access_mask,
                        .dstStageMask = dst_stage,
                        .dstAccessMask = dst_mask,
                        .oldLayout = state.layout,
                        .newLayout = dst_layout,
                        .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                        .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                        .image = GetImage(),
                        .subresourceRange{
                            .aspectMask = aspect_mask,
                            .baseMipLevel = mip,
                            .levelCount = 1,
                            .baseArrayLayer = layer,
                            .layerCount = 1,
                        },
                    });
                    state.layout = dst_layout;
                    state.access_mask = dst_mask;
                    state.pl_stage = dst_stage;
                }
            }
        }

        if (!needs_partial_transition) {
            subresource_states.clear();
        }
    } else { // Full resource transition
        constexpr auto write_flags = vk::AccessFlagBits2::eTransferWrite |
                                     vk::AccessFlagBits2::eShaderWrite |
                                     vk::AccessFlagBits2::eMemoryWrite;
        const bool is_write = static_cast<bool>(last_state.access_mask & write_flags);
        if (last_state.layout == dst_layout && last_state.access_mask == dst_mask && !is_write) {
            return;
        }

        barriers.emplace_back(vk::ImageMemoryBarrier2{
            .srcStageMask = last_state.pl_stage,
            .srcAccessMask = last_state.access_mask,
            .dstStageMask = dst_stage,
            .dstAccessMask = dst_mask,
            .oldLayout = last_state.layout,
            .newLayout = dst_layout,
            .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
            .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
            .image = GetImage(),
            .subresourceRange{
                .aspectMask = aspect_mask,
                .baseMipLevel = 0,
                .levelCount = VK_REMAINING_MIP_LEVELS,
                .baseArrayLayer = 0,
                .layerCount = VK_REMAINING_ARRAY_LAYERS,
            },
        });
    }

    last_state.layout = dst_layout;
    last_state.access_mask = dst_mask;
    last_state.pl_stage = dst_stage;
}

} // namespace VideoCore
