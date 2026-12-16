// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <array>
#include <memory>
#include <vector>

#include "common/types.h"
#include "video_core/buffer_cache/buffer.h"

namespace Vulkan {

class Instance;
class Scheduler;

struct StagingBufferRef {
    VideoCore::Buffer* buffer{};
    u64 offset{};
    u64 size{};
    u8* mapped{};
    VideoCore::MemoryType type{};

    void Flush() const noexcept {
        buffer->Flush(offset, size);
    }

    void Invalidate() const noexcept {
        buffer->Invalidate(offset, size);
    }
};

class StagingBufferPool {
public:
    explicit StagingBufferPool(const Instance& instance, Scheduler& scheduler);
    ~StagingBufferPool();

    StagingBufferPool(const StagingBufferPool&) = delete;
    StagingBufferPool& operator=(const StagingBufferPool&) = delete;

    /// Requests size bytes of memory of the given type.
    [[nodiscard]] StagingBufferRef Request(u64 size, VideoCore::MemoryType type, u64 alignment = 0,
                                           bool deferred = false);

    /// Releases a deferred allocation. It becomes reusable once the current tick completes.
    void FreeDeferred(const StagingBufferRef& ref);

    /// Releases idle memory.
    void TickFrame();

private:
    struct Block {
        std::unique_ptr<VideoCore::StreamBuffer> buffer;
        u64 last_used_frame;
    };

    struct Ring {
        std::vector<Block> blocks;
        size_t current = 0;
        u64 tail_reuses = 0;
        u64 tail_bytes = 0;
    };

    struct LargeBuffer {
        std::unique_ptr<VideoCore::Buffer> buffer;
        u64 tick;
        u64 last_used_frame;
        bool held;
        bool reserved = false;
        u64 warm_remaining = 0;
        u64 first_use_deadline = 0;
        bool quick_retire = false;
        bool train_pair = false;
        bool exchange_spare = false;
    };

    static constexpr size_t NUM_TYPES = 3;

    StagingBufferRef RequestFromRing(Ring& ring, u64 size, u64 alignment,
                                     VideoCore::MemoryType type);
    StagingBufferRef RequestLarge(u64 size, VideoCore::MemoryType type, bool deferred);

    void TrimRing(Ring& ring, u64 keep, u64 idle_frames);
    void TrimLarge(std::vector<LargeBuffer>& cache, u64 idle_frames);

    void PublishStats() const;

    const Instance& instance;
    Scheduler& scheduler;

    unsigned retry_count = 0;
    std::array<Ring, NUM_TYPES> rings;
    u64 keep_blocks = 0; ///< gow3: ring blocks never trimmed
    u64 keep_device_blocks = 0; ///< gow3: same for the device-local ring
    std::array<std::vector<LargeBuffer>, NUM_TYPES> large_caches;
    bool unified_reserve = false;
    unsigned train_pair_step = 0;
    u64 exchange_start = 0;
    u64 frame = 0;
};

} // namespace Vulkan
