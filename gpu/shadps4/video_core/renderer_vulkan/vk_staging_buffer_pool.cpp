// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#include "gow3_streaming_diag.h"
#include "kzsf_level_profile.h"
#include "gow3_toggles.h"
#include "gow3_staging_reserve.h"
#include <algorithm>
#include <atomic>
#include <cstdlib>

static std::atomic<bool> courtyard_pending{false};
extern "C" void gow3gpu_hint_courtyard() {
    static const bool enabled = [] {
        const auto* v = std::getenv("GOW3_COURTYARD_WARM");
        return v && v[0] == '1' && !v[1];
    }();
    if (enabled) courtyard_pending.store(true, std::memory_order_relaxed);
}
#include <bit>
#include <cstdio>
#include <cstring>

#include "common/alignment.h"
#include "common/assert.h"
#include "common/debug.h"
#include "common/types.h"
#include "core/devtools/widget/gpu_memory.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_staging_buffer_pool.h"

namespace Vulkan {

using VideoCore::MemoryType;

namespace {

// gow3: staging memory is populated (allocated and cleared) by the kernel on first CPU access,
// ~2 ms per 16 MiB block. Streaming bursts a few seconds apart re-created the blocks trimmed
// in between and copies into them ran at 0.3 GB/s (stutter). Blocks live 3000 ticks idle by default; the
// upload ring keeps GOW3_STAGING_KEEP_MB (512) and is populated at startup.
constexpr u64 RING_IDLE_FRAMES = 3000;
constexpr u64 PREWARM_BLOCKS = 8;
constexpr u64 LARGE_MIN_GRANULARITY = 64_KB;
constexpr u64 BLOCK_SIZE = 16_MB;
// gow3: device-local staging (detiling, copies) has no first-touch cost, but the ring kept every
// block it ever grew to: Killzone held 1.7 GiB of VRAM there (109 blocks), never trimmed because
// the ring rotation kept them all recently used. That ring is now first-fit (the tail goes idle)
// and keeps GOW3_STAGING_DEVICE_KEEP_MB (64) beyond 5 s idle; large device buffers also go at 5 s.
constexpr u64 DEVICE_IDLE_FRAMES = 300;

bool TraceStagingMisses() {
    static const bool enabled = [] {
        const char* value = std::getenv("GOW3_TRACE_STAGING_MISSES");
        return value && std::strcmp(value, "1") == 0;
    }();
    return enabled;
}

u64 RoundAllocationSize(u64 size) {
    const u64 step = std::max(std::bit_floor(size) / 4, LARGE_MIN_GRANULARITY);
    return Common::AlignUp(size, step);
}

} // Anonymous namespace

StagingBufferPool::StagingBufferPool(const Instance& instance_, Scheduler& scheduler_)
    : instance{instance_}, scheduler{scheduler_} {
    const char* env = std::getenv("GOW3_STAGING_KEEP_MB");
    keep_blocks = (env ? std::strtoull(env, nullptr, 10) : 512) * 1_MB / BLOCK_SIZE;
    const char* device_env = std::getenv("GOW3_STAGING_DEVICE_KEEP_MB");
    keep_device_blocks = (device_env ? std::strtoull(device_env, nullptr, 10) : 64) * 1_MB / BLOCK_SIZE;
    // Opt-in unified reserve: host rings, device rings and dedicated size classes
    // share a single <=512 MiB startup budget. Required live allocations may exceed
    // it; they retain the existing GPU completion checks and idle reclamation.
    if (const char* layout = std::getenv("GOW3_STAGING_RESERVE_LAYOUT")) {
        const auto plan = Gow3Staging::ParseReserve(layout, 512);
        if (plan.valid) {
            unified_reserve = true;
            keep_blocks = plan.ring_blocks[u32(MemoryType::HostUncached)];
            keep_device_blocks = plan.ring_blocks[u32(MemoryType::DeviceLocal)];
            for (u32 type = 0; type < NUM_TYPES; ++type) {
                for (unsigned i = 0; i < plan.ring_blocks[type]; ++i) {
                    auto& block = rings[type].blocks.emplace_back(Block{
                        .buffer = std::make_unique<VideoCore::StreamBuffer>(
                            instance, scheduler, MemoryType(type), BLOCK_SIZE),
                        .last_used_frame = frame,
                    });
                    if (!block.buffer->mapped_data.empty()) {
                        std::memset(block.buffer->mapped_data.data(), 0, block.buffer->mapped_data.size());
                    }
                }
            }
            for (const auto& entry : plan.dedicated) {
                for (unsigned i = 0; i < entry.count; ++i) {
                    auto& buffer = large_caches[entry.type].emplace_back(LargeBuffer{
                        .buffer = std::make_unique<VideoCore::Buffer>(instance, 0,
                            entry.mib * 1_MB, MemoryType(entry.type), "StagingBufferPool:Reserve"),
                        .tick = 0, .last_used_frame = frame, .held = false, .reserved = true,
                    });
                    if (!buffer.buffer->mapped_data.empty()) {
                        std::memset(buffer.buffer->mapped_data.data(), 0, buffer.buffer->mapped_data.size());
                    }
                }
            }
            std::printf("GPU: unified staging reserve %u MiB; layout %s (live demand may exceed reserve)\n",
                        plan.total_mib, layout);
            return;
        }
        std::fprintf(stderr, "GPU: invalid staging reserve layout; using legacy policy\n");
    }
    // Populate only the retained host reserve, before gameplay. GPU ownership and
    // reuse rules remain unchanged; default preserves the prior 128 MiB behavior.
    const char* prewarm_env = std::getenv("GOW3_STAGING_PREWARM_MB");
    const u64 requested_blocks = prewarm_env
        ? std::min<u64>(std::strtoull(prewarm_env, nullptr, 10), 512) * 1_MB / BLOCK_SIZE
        : PREWARM_BLOCKS;
    const u64 prewarm_blocks = std::min(requested_blocks, keep_blocks);
    std::printf("GPU: host staging prewarm %llu MiB, retained reserve %llu MiB\n",
                static_cast<unsigned long long>(prewarm_blocks * BLOCK_SIZE / 1_MB),
                static_cast<unsigned long long>(keep_blocks * BLOCK_SIZE / 1_MB));
    Ring& ring = rings[u32(MemoryType::HostUncached)];
    for (u64 i = 0; i < prewarm_blocks; ++i) {
        auto& block = ring.blocks.emplace_back(Block{
            .buffer = std::make_unique<VideoCore::StreamBuffer>(
                instance, scheduler, MemoryType::HostUncached, BLOCK_SIZE),
            .last_used_frame = frame,
        });
        if (!block.buffer->mapped_data.empty()) {
            std::memset(block.buffer->mapped_data.data(), 0, block.buffer->mapped_data.size());
        }
    }
}

StagingBufferPool::~StagingBufferPool() = default;

StagingBufferRef StagingBufferPool::Request(u64 size, MemoryType type, u64 alignment,
                                            bool deferred) {
    Ring& ring = rings[u32(type)];
    if (deferred || size > BLOCK_SIZE) {
        return RequestLarge(size, type, deferred);
    }
    return RequestFromRing(ring, size, alignment, type);
}

StagingBufferRef StagingBufferPool::RequestFromRing(Ring& ring, u64 size, u64 alignment,
                                                    MemoryType type) {
    Block* best{};
    u64 best_offset{};
    // Compact host uploads too: rotating through surplus blocks renews every
    // block's age and prevents TrimRing from releasing a streaming high-water mark.
    // Reserve(false) still rejects GPU-owned ranges; no lifetime checks change.
    static const bool compact_host = [] {
        const char* v = std::getenv("GOW3_STAGING_HOST_COMPACT");
        return v && v[0] == '1';
    }();
    const size_t start = (type == MemoryType::DeviceLocal ||
                         (compact_host && type == MemoryType::HostUncached)) ? 0 : ring.current;
    for (size_t i = 0; i < ring.blocks.size(); ++i) {
        const size_t index = (start + i) % ring.blocks.size();
        Block* block = &ring.blocks[index];
        const bool had_busy_prefix = block->buffer->HasRejectedWrap();
        if (const auto offset = block->buffer->Reserve(size, alignment, false)) {
            if (had_busy_prefix && *offset != 0 && TraceStagingMisses()) {
                ++ring.tail_reuses;
                ring.tail_bytes += size;
            }
            ring.current = index;
            best = block;
            best_offset = *offset;
            break;
        }
    }

    // On large streaming bursts a previous batch can retire during the scan.
    // Never flush here or wait for our own recording tick. An older tick may
    // still be queued on the submit worker, so use one bounded timeline wait.
    if (!best && ring.blocks.size() >= 4 && retry_count < 4 &&
        KzsfLevelProfile::retry_ring_section.load(std::memory_order_relaxed)) {
        const u64 current = scheduler.CurrentTick();
        u64 oldest = current;
        for (const auto& block : ring.blocks) {
            if (const auto tick = block.buffer->PendingRangeTick(); tick && *tick < oldest)
                oldest = *tick;
        }
        if (oldest < current) {
            ++retry_count;
            auto* work = scheduler.GetWorkSemaphore();
            const auto handle = work->Handle();
            const vk::SemaphoreWaitInfo info{
                .semaphoreCount = 1, .pSemaphores = &handle, .pValues = &oldest,
            };
            const bool ready = work->IsFree(oldest) ||
                instance.GetDevice().waitSemaphores(&info, 250000) == vk::Result::eSuccess;
            if (ready) {
                work->Refresh();
                for (size_t i = 0; i < ring.blocks.size(); ++i) {
                    const auto index = (start + i) % ring.blocks.size();
                    auto& block = ring.blocks[index];
                    const auto tick = block.buffer->PendingRangeTick();
                    if (!tick || !work->IsFree(*tick)) continue;
                    // Revalidate the entire range. Retiring a prefix is insufficient.
                    if (auto offset = block.buffer->Reserve(size, alignment, false)) {
                        ring.current = index;
                        best = &block;
                        best_offset = *offset;
                        break;
                    }
                }
            }
            if (TraceStagingMisses())
                std::printf("Staging retry: frame=%llu type=%u ready=%d reused=%d\n",
                            (unsigned long long)frame, unsigned(type), int(ready), int(best != nullptr));
        }
    }

    if (!best) {
        if (TraceStagingMisses()) {
            const auto current = scheduler.CurrentTick();
            const auto completed = scheduler.GetWorkSemaphore()->KnownGpuTick();
            unsigned recording = 0, submitted = 0, retired = 0, unknown = 0;
            for (const auto& block : ring.blocks) {
                const auto tick = block.buffer->PendingRangeTick();
                if (!tick) ++unknown;
                else if (*tick == current) ++recording;
                else if (*tick > completed) ++submitted;
                else ++retired;
            }
            std::printf("Staging ring miss: frame=%llu type=%u request=%llu recording=%u "
                        "submitted=%u retired=%u unknown=%u\n",
                        (unsigned long long)frame, unsigned(type), (unsigned long long)size,
                        recording, submitted, retired, unknown);
        }
        Gow3Stats::Timer allocation_timer{Gow3Stats::t_staging_alloc};
        if (Gow3Stats::enabled) {
            (type == MemoryType::DeviceLocal ? Gow3Stats::staging_new_device_bytes
                                             : Gow3Stats::staging_new_host_bytes)
                .fetch_add(BLOCK_SIZE, std::memory_order_relaxed);
        }
        ZoneScopedN("StagingRingAllocate");
        best = &ring.blocks.emplace_back(Block{
            .buffer =
                std::make_unique<VideoCore::StreamBuffer>(instance, scheduler, type, BLOCK_SIZE),
            .last_used_frame = frame,
        });
        ring.current = ring.blocks.size() - 1;
        best_offset = *best->buffer->Reserve(size, alignment, false);
    }

    auto& buffer = *best->buffer;
    best->last_used_frame = frame;

    StagingBufferRef ref{
        .buffer = &buffer,
        .offset = best_offset,
        .size = size,
        .type = type,
    };
    if (!buffer.mapped_data.empty()) {
        ref.mapped = buffer.mapped_data.data() + best_offset;
    }
    return ref;
}

StagingBufferRef StagingBufferPool::RequestLarge(u64 size, MemoryType type, bool deferred) {
    auto& cache = large_caches[u32(type)];
    const u64 max_size = std::max(size + size / 4, RoundAllocationSize(size));

    static const bool borrow_device_reserve = [] {
        const char* value = std::getenv("GOW3_STAGING_BORROW_DEVICE_RESERVE");
        return value && value[0] == '1' && value[1] == 0;
    }();
    static const bool borrow_host_reserve = [] {
        const char* value = std::getenv("GOW3_STAGING_BORROW_HOST_RESERVE");
        return value && value[0] == '1' && value[1] == 0;
    }();
    const bool borrow_reserve = (borrow_device_reserve && type == MemoryType::DeviceLocal) ||
                                (borrow_host_reserve && type == MemoryType::HostUncached);
    const auto fits = [&](const LargeBuffer& entry) {
        const u64 bytes = entry.buffer->SizeBytes();
        // Maintenance may reuse an idle 32 MiB dynamic block for its third
        // simultaneous 21.34 MiB upload. Keep the requested view size.
        // The smallest free fit still wins and scheduler ticks still guard reuse.
        const bool can_borrow = (borrow_reserve && entry.reserved && !deferred) ||
            ((type == MemoryType::HostUncached || type == MemoryType::DeviceLocal) &&
             KzsfLevelProfile::MaintenanceFit(size, bytes, deferred, entry.reserved));
        return bytes >= size && (bytes <= max_size || can_borrow);
    };

    LargeBuffer* best{};
    for (LargeBuffer& entry : cache) {
        const u64 entry_size = entry.buffer->SizeBytes();
        if (entry.held || !fits(entry) ||
            !scheduler.IsFree(entry.tick)) {
            continue;
        }
        if (!best || entry_size < best->buffer->SizeBytes()) {
            best = &entry;
        }
    }

    if (!best) {
        if (TraceStagingMisses()) {
            const auto current = scheduler.CurrentTick();
            const auto completed = scheduler.GetWorkSemaphore()->KnownGpuTick();
            unsigned held = 0, recording = 0, submitted = 0, retired = 0, wrong_size = 0;
            for (const auto& entry : cache) {
                if (!fits(entry)) ++wrong_size;
                else if (entry.held) ++held;
                else if (entry.tick == current) ++recording;
                else if (entry.tick > completed) ++submitted;
                else ++retired;
            }
            std::printf("Staging dedicated miss: frame=%llu type=%u request=%llu held=%u "
                        "recording=%u submitted=%u retired=%u wrong_size=%u\n",
                        (unsigned long long)frame, unsigned(type), (unsigned long long)size,
                        held, recording, submitted, retired, wrong_size);
        }
        if (StreamingDiag::Enabled()) {
            static unsigned reports=0;
            if (reports++<64) std::printf("Streaming large staging: type %u request %llu allocate %llu bytes deferred %u\n",
                unsigned(type),(unsigned long long)size,(unsigned long long)RoundAllocationSize(size),unsigned(deferred));
        }
        Gow3Stats::Timer allocation_timer{Gow3Stats::t_staging_alloc};
        if (Gow3Stats::enabled) {
            (type == MemoryType::DeviceLocal ? Gow3Stats::staging_new_device_bytes
                                             : Gow3Stats::staging_new_host_bytes)
                .fetch_add(RoundAllocationSize(size), std::memory_order_relaxed);
        }
        ZoneScopedN("StagingDedicatedAllocate");
        best = &cache.emplace_back(LargeBuffer{
            .buffer = std::make_unique<VideoCore::Buffer>(instance, 0, RoundAllocationSize(size),
                                                          type, "StagingBufferPool:Dedicated"),
            .tick = 0,
            .last_used_frame = frame,
            .held = false,
        });
    }

    if (size == 22374400 && best->buffer->SizeBytes() == 32 * 1_MB &&
        !best->reserved && TraceStagingMisses()) {
        std::printf("Maintenance borrow: frame=%llu type=%u size=22374400 capacity=33554432\n",
                    (unsigned long long)frame, unsigned(type));
    }
    // No further CPU writes once the first consumer claims the buffer.
    if (best->exchange_spare) {
        if (TraceStagingMisses())
            std::printf("Exchange spare: claim type=%u frame=%llu size=%llu remaining=%llu\n",
                        unsigned(type), (unsigned long long)frame, (unsigned long long)size,
                        (unsigned long long)best->warm_remaining);
        best->exchange_spare = false;
        best->warm_remaining = 0;
    }
    if (!exchange_start && frame && !unified_reserve && type == MemoryType::DeviceLocal &&
        size == 22374400 && KzsfLevelProfile::prepare_exchange_pair.load(std::memory_order_relaxed)) {
        exchange_start = frame;
    }
    if (best->train_pair) {
        std::printf("Trains pair: claim type=%u frame=%llu size=%llu remaining=%llu\n",
                    unsigned(type), (unsigned long long)frame, (unsigned long long)size,
                    (unsigned long long)best->warm_remaining);
        best->train_pair = false;
        best->first_use_deadline = best->warm_remaining = 0;
    }
    if (best->first_use_deadline) {
        std::printf("Courtyard warm: claim frame=%llu size=%llu\n",
                    (unsigned long long)frame, (unsigned long long)size);
        best->first_use_deadline = 0;
        const char* retire = std::getenv("GOW3_COURTYARD_RETIRE");
        best->quick_retire = retire && std::strcmp(retire, "1") == 0;
    }
    if (best->warm_remaining) {
        std::printf("Courtyard warm: early claim at %llu MiB remaining\n",
                    (unsigned long long)(best->warm_remaining / 1_MB));
        best->warm_remaining = 0;
    }
    best->tick = scheduler.CurrentTick();
    best->last_used_frame = frame;
    best->held = deferred;

    VideoCore::Buffer& buffer = *best->buffer;
    StagingBufferRef ref{
        .buffer = &buffer,
        .offset = 0,
        .size = size,
        .type = type,
    };
    if (!buffer.mapped_data.empty()) {
        ref.mapped = buffer.mapped_data.data();
    }
    return ref;
}

void StagingBufferPool::FreeDeferred(const StagingBufferRef& ref) {
    auto& cache = large_caches[u32(ref.type)];
    const auto it = std::ranges::find_if(
        cache, [&](const LargeBuffer& entry) { return entry.buffer.get() == ref.buffer; });
    ASSERT_MSG(it != cache.end() && it->held, "FreeDeferred on an allocation that is not held");
    it->held = false;
    it->tick = scheduler.CurrentTick();
    it->last_used_frame = frame;
}

void StagingBufferPool::TickFrame() {
    retry_count = 0;
    ++frame;
    // Only the pool owner mutates cache entries. Normal trimming and GPU ticks apply.
    auto& host = large_caches[u32(MemoryType::HostUncached)];
    if (exchange_start) {
        const auto elapsed = frame - exchange_start;
        const bool active = KzsfLevelProfile::prepare_exchange_pair.load(std::memory_order_relaxed);
        if (!active || elapsed <= 91) {
            for (auto type : {MemoryType::HostUncached, MemoryType::DeviceLocal}) {
                auto& cache = large_caches[u32(type)];
                constexpr u64 bytes = 24 * 1_MB;
                const bool mapped = type == MemoryType::HostUncached;
                if (active && (elapsed == 60 || elapsed == 90)) {
                    const auto count = std::count_if(cache.begin(), cache.end(), [](const auto& b) {
                        return b.buffer->SizeBytes() == 24 * 1_MB;
                    });
                    if (KzsfLevelProfile::ExchangeSpareDue(elapsed, mapped, count)) {
                        cache.emplace_back(LargeBuffer{
                            .buffer = std::make_unique<VideoCore::Buffer>(
                                instance, 0, bytes, type, "StagingBufferPool:Exchange"),
                            .tick = 0, .last_used_frame = frame, .held = false,
                            .warm_remaining = mapped ? bytes : 0, .exchange_spare = true});
                        if (TraceStagingMisses())
                            std::printf("Exchange spare: start type=%u frame=%llu\n",
                                        unsigned(type), (unsigned long long)frame);
                    }
                }
                for (auto& b : cache) {
                    if (!b.exchange_spare) continue;
                    if (!active) {
                        b.exchange_spare = false;
                        b.warm_remaining = 0;
                    } else if (b.warm_remaining && b.buffer->mapped_data.size() >= bytes) {
                        constexpr u64 chunk = 1_MB;
                        std::memset(b.buffer->mapped_data.data() + bytes - b.warm_remaining, 0, chunk);
                        b.warm_remaining -= chunk;
                    }
                }
            }
        }
        if (!active) exchange_start = 0;
    }
    // 04-02 requests both buffers on the same frame ~17 s after section entry.
    // Allocate on separate ticks and touch only the unclaimed mapped upload.
    const bool trains = !unified_reserve &&
        KzsfLevelProfile::prepare_train_pair.load(std::memory_order_relaxed);
    if (trains || train_pair_step) {
        constexpr u64 bytes = 64 * 1_MB;
        for (auto type : {MemoryType::HostUncached, MemoryType::DeviceLocal}) {
            auto& cache = large_caches[u32(type)];
            const unsigned step = type == MemoryType::HostUncached ? 0 : 1;
            if (trains && train_pair_step == step &&
                std::none_of(cache.begin(), cache.end(), [](const auto& b) {
                    return b.buffer->SizeBytes() == 64 * 1_MB;
                })) {
                cache.emplace_back(LargeBuffer{
                    .buffer = std::make_unique<VideoCore::Buffer>(
                        instance, 0, bytes, type, "StagingBufferPool:Trains"),
                    .tick = 0, .last_used_frame = frame, .held = false,
                    .warm_remaining = step == 0 ? bytes : 0,
                    .first_use_deadline = frame + 1200, .train_pair = true});
                std::printf("Trains pair: start type=%u frame=%llu\n",
                            unsigned(type), (unsigned long long)frame);
            }
            for (auto& b : cache) {
                if (!b.train_pair) continue;
                if (!trains || frame >= b.first_use_deadline) {
                    b.train_pair = false;
                    b.first_use_deadline = b.warm_remaining = 0;
                } else if (b.warm_remaining && b.buffer->mapped_data.size() >= bytes) {
                    constexpr u64 chunk = 1_MB;
                    std::memset(b.buffer->mapped_data.data() + (bytes - b.warm_remaining), 0, chunk);
                    b.warm_remaining -= chunk;
                }
            }
        }
        train_pair_step = trains ? (train_pair_step == 0 ? 1 : 2) : 0;
    }
    constexpr u64 target = 176 * 1_MB;
    if (courtyard_pending.load(std::memory_order_relaxed) &&
        courtyard_pending.exchange(false, std::memory_order_relaxed) && !unified_reserve &&
        std::none_of(host.begin(), host.end(), [](const auto& b) {
            return b.buffer->SizeBytes() >= 170 * 1_MB;
        })) {
        host.emplace_back(LargeBuffer{
            .buffer = std::make_unique<VideoCore::Buffer>(instance, 0, target,
                MemoryType::HostUncached, "StagingBufferPool:Courtyard"),
            .tick = 0, .last_used_frame = frame, .held = false, .warm_remaining = target,
            .first_use_deadline = frame + 5400});
        std::printf("Courtyard warm: start frame=%llu\n", (unsigned long long)frame);
    }
    for (auto& b : host) {
        if (!b.warm_remaining || b.buffer->mapped_data.size() < target) continue;
        constexpr u64 chunk = 4 * 1_MB;
        std::memset(b.buffer->mapped_data.data() + (target - b.warm_remaining), 0, chunk);
        b.warm_remaining -= chunk;
        if (!b.warm_remaining)
            std::printf("Courtyard warm: ready frame=%llu\n", (unsigned long long)frame);
    }
    static const u64 host_idle_frames = [] {
        const char* v = std::getenv("GOW3_STAGING_HOST_IDLE_FRAMES");
        return v ? std::clamp<u64>(std::strtoull(v, nullptr, 10), 1, 30000) : RING_IDLE_FRAMES;
    }();
    static const u64 device_ring_idle_frames = [] {
        const char* v = std::getenv("GOW3_STAGING_DEVICE_RING_IDLE_FRAMES");
        return v ? std::clamp<u64>(std::strtoull(v, nullptr, 10), 1, 30000) : DEVICE_IDLE_FRAMES;
    }();
    for (size_t i = 0; i < NUM_TYPES; ++i) {
        const bool device = i == u32(MemoryType::DeviceLocal);
        const u64 idle = i == u32(MemoryType::HostUncached) ? host_idle_frames : RING_IDLE_FRAMES;
        const u64 keep = unified_reserve && i == u32(MemoryType::HostCached) ? 0 : keep_blocks;
        if (rings[i].tail_reuses) {
            std::printf("Staging tail reuse: frame=%llu type=%u requests=%llu bytes=%llu\n",
                        (unsigned long long)frame, unsigned(i),
                        (unsigned long long)rings[i].tail_reuses,
                        (unsigned long long)rings[i].tail_bytes);
            rings[i].tail_reuses = rings[i].tail_bytes = 0;
        }
        // A streaming spike can leave hundreds of MiB pinned through the next
        // scene. Decay the host ring gradually, never a caller's fixed reserve.
        // TrimRing still checks both age and GPU completion before removal.
        if (!unified_reserve && i == u32(MemoryType::HostUncached) &&
            KzsfLevelProfile::trim_host_section.load(std::memory_order_relaxed) &&
            frame % 30 == 0 && rings[i].blocks.size() > 128 * 1_MB / BLOCK_SIZE) {
            const u64 before = rings[i].blocks.size();
            TrimRing(rings[i], before - 1, std::min<u64>(idle, 300));
            if (before != rings[i].blocks.size() && TraceStagingMisses()) {
                std::printf("Staging host trim: frame=%llu blocks=%llu\n",
                            (unsigned long long)frame, (unsigned long long)(before - 1));
            }
        }
        // Industrial traverses a shaft ~1250 frames after the initial burst.
        // Trim excess at the normal age, then keep at most eight existing blocks longer.
        const bool compact = device && KzsfLevelProfile::retain_compact_section.load(std::memory_order_relaxed);
        if (device && KzsfLevelProfile::retain_exchange_ring.load(std::memory_order_relaxed)) {
            // Exchange: four additional blocks recur 2623-2631 ticks after the cinematic burst.
            TrimRing(rings[i], std::max<u64>(8, keep_device_blocks), device_ring_idle_frames);
            TrimRing(rings[i], keep_device_blocks, std::max<u64>(2800, device_ring_idle_frames));
            if (TraceStagingMisses() && frame % 150 == 0)
                std::printf("Staging exchange: frame=%llu ring=%zu\n",
                            (unsigned long long)frame, rings[i].blocks.size());
        } else if (device && KzsfLevelProfile::retain_train_stream.load(std::memory_order_relaxed)) {
            // Trains reuses 4-6 ring blocks about 600 ticks after the initial burst.
            TrimRing(rings[i], std::max<u64>(6, keep_device_blocks), device_ring_idle_frames);
            TrimRing(rings[i], keep_device_blocks, std::max<u64>(720, device_ring_idle_frames));
            if (TraceStagingMisses() && frame % 150 == 0)
                std::printf("Staging train stream: frame=%llu ring=%zu\n",
                            (unsigned long long)frame, rings[i].blocks.size());
        } else if (device && KzsfLevelProfile::retain_episode_ring.load(std::memory_order_relaxed)) {
            // Epilogue reuses up to six additional blocks after 697-713 ticks.
            // Retain existing blocks only, with no change to GPU retirement checks.
            TrimRing(rings[i], std::max<u64>(10, keep_device_blocks), device_ring_idle_frames);
            TrimRing(rings[i], keep_device_blocks, std::max<u64>(800, device_ring_idle_frames));
            if (TraceStagingMisses() && frame % 150 == 0)
                std::printf("Staging epilogue: frame=%llu ring=%zu\n",
                            (unsigned long long)frame, rings[i].blocks.size());
        } else if (compact || (device && KzsfLevelProfile::retain_descent_section.load(std::memory_order_relaxed))) {
            TrimRing(rings[i], std::max<u64>(8, keep_device_blocks), device_ring_idle_frames);
            const u64 age = compact ? KzsfLevelProfile::compact_idle_ticks.load(std::memory_order_relaxed) : 1600;
            TrimRing(rings[i], keep_device_blocks, std::max<u64>(age, device_ring_idle_frames));
        } else {
            TrimRing(rings[i], device ? keep_device_blocks : keep,
                     device ? device_ring_idle_frames : idle);
        }
        TrimLarge(large_caches[i], device ? DEVICE_IDLE_FRAMES : idle);
    }
    PublishStats();
}

void StagingBufferPool::TrimRing(Ring& ring, u64 keep, u64 idle_frames) {
    auto& blocks = ring.blocks;
    for (size_t i = blocks.size(); i-- > 0;) {
        const Block& block = blocks[i];
        if (blocks.size() <= keep || frame - block.last_used_frame < idle_frames ||
            !scheduler.IsFree(block.buffer->LastTick())) {
            continue;
        }
        blocks.erase(blocks.begin() + i);
        if (i < ring.current) {
            --ring.current;
        } else if (i == ring.current) {
            ring.current = 0;
        }
    }
    if (ring.current >= blocks.size()) {
        ring.current = 0;
    }
}

void StagingBufferPool::TrimLarge(std::vector<LargeBuffer>& cache, u64 idle_frames) {
    // Base reloads a 64 MiB image shortly after the usual 300-frame expiry.
    // Extend only one existing device buffer, never a fixed or warming reserve.
    const VideoCore::Buffer* retained = nullptr;
    if (&cache == &large_caches[u32(MemoryType::DeviceLocal)] &&
        KzsfLevelProfile::retain_device64_section.load(std::memory_order_relaxed)) {
        u64 latest = 0;
        for (const auto& entry : cache) {
            if (!entry.reserved && !entry.held && !entry.quick_retire &&
                !entry.first_use_deadline && entry.buffer->SizeBytes() == 64 * 1_MB &&
                entry.last_used_frame >= latest) {
                retained = entry.buffer.get();
                latest = entry.last_used_frame;
            }
        }
        if (retained && frame - latest == idle_frames && TraceStagingMisses())
            std::printf("Staging retain64: frame=%llu idle=%llu\n",
                        (unsigned long long)frame, (unsigned long long)idle_frames);
    }
    // Retention does not change size, reservation or GPU completion checks in RequestLarge.
    const VideoCore::Buffer* descent32 = nullptr;
    const VideoCore::Buffer* descent64 = nullptr;
    // Forest reuses the 32 MiB block and ring, with no second 64 MiB request.
    const bool train = KzsfLevelProfile::retain_train_stream.load(std::memory_order_relaxed);
    const bool compact = train || KzsfLevelProfile::retain_compact_section.load(std::memory_order_relaxed);
    if (&cache == &large_caches[u32(MemoryType::DeviceLocal)] &&
        (compact || KzsfLevelProfile::retain_descent_section.load(std::memory_order_relaxed))) {
        const u64 age = train ? 480 : compact ?
            KzsfLevelProfile::compact_idle_ticks.load(std::memory_order_relaxed) : 1600;
        for (const auto& entry : cache) {
            if (entry.reserved || entry.held || entry.quick_retire ||
                entry.first_use_deadline || frame - entry.last_used_frame >= age) continue;
            const auto bytes = entry.buffer->SizeBytes();
            if (bytes == 32 * 1_MB && !descent32) descent32 = entry.buffer.get();
            if (!compact && bytes == 64 * 1_MB && !descent64) descent64 = entry.buffer.get();
        }
        if (TraceStagingMisses() && frame % 300 == 0)
            std::printf("Staging descent: frame=%llu size32=%d size64=%d ring=%zu age=%llu\n",
                        (unsigned long long)frame, int(descent32 != nullptr), int(descent64 != nullptr),
                        rings[u32(MemoryType::DeviceLocal)].blocks.size(), (unsigned long long)age);
    }
    // Rooftops_2 repeats three 22,374,400-byte uploads ~580 ticks after entry.
    // Extend only their existing rounded device blocks; leave allocation and reuse gates alone.
    const bool triplet = &cache == &large_caches[u32(MemoryType::DeviceLocal)] &&
                         KzsfLevelProfile::retain_triplet_section.load(std::memory_order_relaxed);
    // Trains re-requests 32 and 24 MiB after 325 and 380 ticks respectively.
    const bool platform = &cache == &large_caches[u32(MemoryType::DeviceLocal)] &&
                          KzsfLevelProfile::retain_platform_section.load(std::memory_order_relaxed);
    KzsfLevelProfile::PlatformRetention platform_budget;
    unsigned exchange_kept = 0;
    const bool exchange = exchange_start && frame - exchange_start < 1650 &&
        (&cache == &large_caches[u32(MemoryType::DeviceLocal)] ||
         &cache == &large_caches[u32(MemoryType::HostUncached)]);
    unsigned kept24 = 0;
    std::erase_if(cache, [this, idle_frames, retained, descent32, descent64, triplet, &kept24,
                          platform, &platform_budget, exchange, &exchange_kept](const LargeBuffer& entry) {
        if (exchange && exchange_kept < 2 && !entry.reserved && !entry.quick_retire &&
            !entry.first_use_deadline && entry.buffer->SizeBytes() == 24 * 1_MB) {
            ++exchange_kept;
            return false;
        }
        if (platform && !entry.reserved && !entry.held && !entry.quick_retire &&
            !entry.first_use_deadline &&
            platform_budget.Keep(entry.buffer->SizeBytes(), frame - entry.last_used_frame)) {
            if (frame - entry.last_used_frame == idle_frames && TraceStagingMisses())
                std::printf("Staging platform: frame=%llu size=%llu\n",
                            (unsigned long long)frame, (unsigned long long)entry.buffer->SizeBytes());
            return false;
        }
        if (triplet && kept24 < 3 && !entry.reserved && !entry.held && !entry.quick_retire &&
            !entry.first_use_deadline && entry.buffer->SizeBytes() == 24 * 1_MB &&
            frame - entry.last_used_frame < 900) {
            ++kept24;
            if (frame - entry.last_used_frame == idle_frames && TraceStagingMisses())
                std::printf("Staging retain24: frame=%llu index=%u\n", (unsigned long long)frame, kept24);
            return false;
        }
        if (entry.buffer.get() == descent32 || entry.buffer.get() == descent64) return false;
        if (entry.buffer.get() == retained && frame - entry.last_used_frame < 600)
            return false;
        // The intro lasts ~4000 ticks. Only the unused scene hint gets extra time.
        const u64 keep = entry.quick_retire ? std::min<u64>(90, idle_frames) : idle_frames;
        if (entry.reserved || entry.held || frame < entry.first_use_deadline ||
            frame - entry.last_used_frame < keep || !scheduler.IsFree(entry.tick)) {
            return false;
        }
        if (entry.quick_retire) {
            std::printf("Courtyard warm: retire frame=%llu idle=%llu\n",
                        (unsigned long long)frame, (unsigned long long)(frame - entry.last_used_frame));
        }
        return true;
    });
}

void StagingBufferPool::PublishStats() const {
    using namespace Core::Devtools::Widget;
    if (!GpuMemoryViewer::IsEnabled()) {
        return;
    }
    static constexpr std::array<const char*, NUM_TYPES> names = {"DeviceLocal", "HostUncached",
                                                                 "HostCached"};
    GpuMemoryGroup group{.name = "Staging"};
    for (size_t i = 0; i < NUM_TYPES; ++i) {
        u64 bytes = 0;
        for (const Block& block : rings[i].blocks) {
            bytes += block.buffer->SizeBytes();
        }
        for (const LargeBuffer& entry : large_caches[i]) {
            bytes += entry.buffer->SizeBytes();
        }
        if (bytes != 0) {
            group.rows.push_back({.name = names[i], .bytes = bytes});
        }
    }
    GpuMemoryViewer::Publish(std::move(group));
}

} // namespace Vulkan
