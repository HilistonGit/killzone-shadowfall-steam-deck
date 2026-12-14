// SPDX-License-Identifier: GPL-2.0-or-later

#include <algorithm>
#include <cstdlib>

#include "video_core/renderer_vulkan/vk_gpu_profiler.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"

namespace Vulkan {

void GpuProfiler::Init(const Instance& instance, Scheduler& scheduler) {
    const char* env = std::getenv("GOW3_GPU_PROFILE");
    if (!env || env[0] != '1' || instance_ptr) {
        return;
    }
    instance_ptr = new GpuProfiler(instance, scheduler);
}

GpuProfiler::GpuProfiler(const Instance& instance, Scheduler& scheduler_)
    : device{instance.GetDevice()}, scheduler{scheduler_} {
    const char* frame_log = std::getenv("GOW3_GPU_PROFILE_FRAMES");
    const char* frame_pass_log = std::getenv("GOW3_GPU_PROFILE_FRAME_PASSES");
    log_frame_passes = frame_pass_log && frame_pass_log[0] == '1';
    log_frames = log_frame_passes || (frame_log && frame_log[0] == '1');
    const vk::QueryPoolCreateInfo info = {
        .queryType = vk::QueryType::eTimestamp,
        .queryCount = NumSlices * SliceQueries,
    };
    pool = Check<"create timestamp query pool">(device.createQueryPoolUnique(info));
    device.resetQueryPool(*pool, 0, NumSlices * SliceQueries);
    period_ns = instance.GetPhysicalDevice().getProperties().limits.timestampPeriod;
    for (auto& k : keys) {
        k.reserve(SliceQueries);
    }
    std::printf("GPU profile: on (timestamp period %.2f ns)\n", period_ns);
}

void GpuProfiler::WriteTimestamp(u64 key) {
    if (used[slice] + 1 >= SliceQueries) {
        return; // the frame's slice is full: the rest of the frame goes to the last label
    }
    // Outside render passes: radv_CmdWriteTimestamp2 crashed inside some. Marks sit where a
    // pass, dispatch or submission ends anyway.
    scheduler.EndRendering();
    const u32 query = slice * SliceQueries + used[slice]++;
    keys[slice].push_back(key);
    current = key;
    scheduler.Record([pool = *pool, query](vk::CommandBuffer cmdbuf) {
        cmdbuf.writeTimestamp2(vk::PipelineStageFlagBits2::eAllCommands, pool, query);
    });
}

void GpuProfiler::EndIdleDispatch(u64 id, u64 start_key) {
    if (keys[slice].empty() || keys[slice].back() != start_key || used[slice] + 1 >= SliceQueries) {
        return;
    }
    const u32 start = used[slice] - 1;
    Mark(0x4b5a49444c45454eULL, [] { return "after idle timer dispatch"; });
    idle_ids[slice].emplace(start, id);
}

void GpuProfiler::BeginFrame() {
    if (log_frames) {
        display_ids[slice] = ++display_sequence;
        display_us[slice] = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
    }
    // Close the frame: one more timestamp without a label.
    if (used[slice] > 0 && used[slice] < SliceQueries) {
        scheduler.EndRendering();
        const u32 query = slice * SliceQueries + used[slice]++;
        scheduler.Record([pool = *pool, query](vk::CommandBuffer cmdbuf) {
            cmdbuf.writeTimestamp2(vk::PipelineStageFlagBits2::eAllCommands, pool, query);
        });
        pending[slice] = true;
    }
    slice = (slice + 1) % NumSlices;
    // The oldest slice: its frame was submitted four frames ago.
    if (pending[slice]) {
        Collect(slice);
    }
    if (used[slice]) {
        device.resetQueryPool(*pool, slice * SliceQueries, used[slice]);
    }
    used[slice] = 0;
    keys[slice].clear();
    idle_ids[slice].clear();
    pending[slice] = false;
    Print();
}

void GpuProfiler::Collect(u32 which) {
    const u32 count = used[which];
    std::vector<u64> stamps(count);
    // Four frames on this is complete unless the GPU lags that far: then wait for it.
    const auto result = device.getQueryPoolResults(
        *pool, which * SliceQueries, count, count * sizeof(u64), stamps.data(), sizeof(u64),
        vk::QueryResultFlagBits::e64 | vk::QueryResultFlagBits::eWait);
    if (result != vk::Result::eSuccess) {
        return;
    }
    const double span_ms = count >= 2 ? double(stamps.back() - stamps.front()) * period_ns / 1e6 : 0.0;
    const bool report_passes = log_frame_passes && span_ms >= 1000.0 / 30.0;
    std::unordered_map<u64, Total> frame_totals;
    for (u32 i = 0; i + 1 < count; ++i) {
        const double ms = double(stamps[i + 1] - stamps[i]) * period_ns / 1e6;
        if (const auto it = idle_ids[which].find(i); it != idle_ids[which].end()) {
            std::printf("Idle GPU id=%llu duration_ms=%.6f\n", (unsigned long long)it->second, ms);
        }
        const u64 key = keys[which][i];
        auto& total = totals[key];
        total.ms += ms;
        ++total.segments;
        if (report_passes) {
            auto& frame_total = frame_totals[key];
            frame_total.ms += ms;
            ++frame_total.segments;
        }
    }
    if (log_frames && count >= 2) {
        std::printf("GPU frame seq=%llu display_cpu_us=%lld marked_span_ms=%.4f segments=%u query_slice_full=%u\n",
                    (unsigned long long)display_ids[which], display_us[which], span_ms,
                    count - 1, unsigned(count == SliceQueries));
    }
    if (report_passes) {
        std::vector<std::pair<u64, Total>> sorted(frame_totals.begin(), frame_totals.end());
        const size_t count = std::min<size_t>(8, sorted.size());
        std::partial_sort(sorted.begin(), sorted.begin() + count, sorted.end(),
                          [](const auto& a, const auto& b) { return a.second.ms > b.second.ms; });
        for (size_t i = 0; i < count; ++i) {
            const auto& [key, total] = sorted[i];
            const auto description = described.find(key);
            std::printf("GPU frame pass seq=%llu key=%016llx marked_ms=%.4f segments=%llu label=%s\n",
                        (unsigned long long)display_ids[which], (unsigned long long)key, total.ms,
                        (unsigned long long)total.segments,
                        description != described.end() ? description->second.c_str() : "(unknown)");
        }
    }
    ++frames;
}

void GpuProfiler::Print() {
    const auto now = std::chrono::steady_clock::now();
    if (now - window < std::chrono::seconds(5) || frames == 0) {
        return;
    }
    window = now;
    std::vector<std::pair<u64, Total>> sorted(totals.begin(), totals.end());
    std::ranges::sort(sorted, [](const auto& a, const auto& b) { return a.second.ms > b.second.ms; });
    double sum = 0;
    for (const auto& [key, total] : sorted) {
        sum += total.ms;
    }
    std::printf("GPU profile: %.2f ms/frame over %llu frames, %zu labels\n", sum / frames,
                static_cast<unsigned long long>(frames), sorted.size());
    const char* all_labels = std::getenv("GOW3_GPU_PROFILE_ALL");
    const size_t limit = all_labels && all_labels[0] == '1' ? sorted.size() : 30;
    for (size_t i = 0; i < std::min(sorted.size(), limit); ++i) {
        const auto& [key, total] = sorted[i];
        std::printf("  %6.3f ms/frame %5.1f/frame  %s\n", total.ms / frames,
                    double(total.segments) / frames, described[key].c_str());
    }
    totals.clear();
    frames = 0;
}

} // namespace Vulkan
