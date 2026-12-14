// SPDX-License-Identifier: GPL-2.0-or-later
// gow3: small read-only guest buffers (constants) copied by the GPU command thread (stage A of
// the draw pipeline, vk_draw_pipe.h) into this ring, so the draw recording thread only binds
// them. Positions are monotonic byte counts; a region is reused once the submission that
// recorded its last draw has completed on the GPU. Stage B stamps each packet it records with
// the submission tick (Stamp), stage A retires stamps whose tick the GPU has passed.

#pragma once

#include <array>
#include <atomic>
#include <cstdio>
#include <cstdlib>

#include "common/assert.h"
#include "common/types.h"
#include "video_core/buffer_cache/buffer.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"

namespace Vulkan {

class ConstantRing {
public:
    static constexpr u64 Capacity = 32ull << 20;

    ConstantRing(const Instance& instance, Scheduler& scheduler_)
        : scheduler{scheduler_},
          buffer{instance, 0, Capacity, VideoCore::MemoryType::Stream, "gow3 constant ring"} {
        ASSERT(!buffer.mapped_data.empty());
    }

    [[nodiscard]] vk::Buffer Handle() const noexcept {
        return buffer.Handle();
    }

    /// Stage A: `size` bytes at `alignment`; returns the ring offset, or nullopt when the ring is
    /// still in use by the GPU (the caller leaves the binding to stage B).
    std::optional<u64> Allocate(u64 size, u64 alignment) {
        u64 at = (position + alignment - 1) & ~(alignment - 1);
        if (at % Capacity + size > Capacity) {
            at += Capacity - at % Capacity; // wrap to the ring start
        }
        const auto in_use = [&] { return at + size > Capacity && at + size - Capacity > retired; };
        if (in_use()) {
            Retire();
            if (in_use()) {
                return std::nullopt;
            }
        }
        position = at + size;
        return at % Capacity;
    }

    [[nodiscard]] u8* Data(u64 offset) noexcept {
        return buffer.mapped_data.data() + offset;
    }

    /// Stage A, after writing: makes the bytes visible to the GPU.
    void Flush(u64 offset, u64 size) {
        buffer.Flush(offset, size);
    }

    /// Stage A: the position the next packet's allocations end at.
    [[nodiscard]] u64 Position() const noexcept {
        return position;
    }

    /// Stage B, after recording a packet whose allocations end at `end`. Stamps of one
    /// submission tick are merged: only the last end per tick is published.
    void Stamp(u64 end) {
        if (end == pending_end) {
            return;
        }
        const u64 tick = scheduler.CurrentTick();
        if (tick != pending_tick && pending_end != last_published) {
            Publish(pending_end, pending_tick);
        }
        pending_end = end;
        pending_tick = tick;
    }

    // Called by stage A alongside draw-pipe statistics; never by the recorder.
    void ReportPollStats() {
        std::printf("Constant ring polls: requests %llu, driver queries %llu, empty skips %llu, unsubmitted skips %llu\n",
            (unsigned long long)retire_requests, (unsigned long long)driver_queries,
            (unsigned long long)empty_skips, (unsigned long long)unsubmitted_skips);
        retire_requests = driver_queries = empty_skips = unsubmitted_skips = 0;
    }

private:
    void Publish(u64 end, u64 tick) {
        const u64 at = stamps_head.load(std::memory_order_relaxed);
        if (at - stamps_tail.load(std::memory_order_acquire) >= stamps.size()) {
            return; // full: this region retires with a later stamp
        }
        stamps[at % stamps.size()] = {end, tick};
        stamps_head.store(at + 1, std::memory_order_release);
        last_published = end;
    }

    void Retire() {
        auto* semaphore = scheduler.GetWorkSemaphore();
        ++retire_requests;
        u64 at = stamps_tail.load(std::memory_order_relaxed);
        u64 head = stamps_head.load(std::memory_order_acquire);
        static const bool demand_poll = [] {
            const char* value = std::getenv("GOW3_CONSTANT_RING_DEMAND_POLL");
            return value == nullptr || value[0] == '1';
        }();
        if (demand_poll) {
            // Without a published stamp, no bytes can be retired even if the
            // GPU has advanced. Stage B will publish on the next submission.
            if (at == head) {
                ++empty_skips;
                return;
            }
            const u64 tick = stamps[at % stamps.size()].tick;
            if (!semaphore->IsFree(tick)) {
                // A current/future tick cannot have been signalled yet.
                if (tick >= semaphore->CurrentTick()) {
                    ++unsubmitted_skips;
                    return;
                }
                semaphore->Refresh();
                ++driver_queries;
            }
        } else {
            semaphore->Refresh();
            ++driver_queries;
            // Preserve the original baseline's publication snapshot after polling.
            at = stamps_tail.load(std::memory_order_relaxed);
            head = stamps_head.load(std::memory_order_acquire);
        }
        while (at < head && semaphore->IsFree(stamps[at % stamps.size()].tick)) {
            retired = stamps[at % stamps.size()].end;
            ++at;
        }
        stamps_tail.store(at, std::memory_order_release);
    }

    struct StampEntry {
        u64 end;
        u64 tick;
    };
    Scheduler& scheduler;
    VideoCore::Buffer buffer;
    u64 retire_requests = 0, driver_queries = 0, empty_skips = 0, unsubmitted_skips = 0; ///< stage A
    u64 position = 0;     ///< stage A
    u64 retired = 0;      ///< stage A: the GPU is done with everything before this
    u64 pending_end = 0, pending_tick = 0, last_published = 0; ///< stage B
    std::array<StampEntry, 1024> stamps{};
    alignas(64) std::atomic<u64> stamps_head{0}; ///< stage B writes
    alignas(64) std::atomic<u64> stamps_tail{0}; ///< stage A reads
};

} // namespace Vulkan
