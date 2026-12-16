#pragma once
#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <cstring>

namespace KzsfLevelProfile {
inline std::atomic<bool> maintenance_borrow{false};

inline bool MaintenanceFit(std::uint64_t request, std::uint64_t capacity,
                           bool deferred, bool reserved) {
    return request == 22374400 && capacity == (32ull << 20) && !deferred && !reserved &&
           maintenance_borrow.load(std::memory_order_relaxed);
}

inline std::atomic<bool> prepare_train_pair{false};
inline std::atomic<bool> retain_platform_section{false};
inline std::atomic<bool> retain_train_stream{false};
inline std::atomic<bool> retain_exchange_ring{false};
inline std::atomic<bool> prepare_exchange_pair{false};

// The first 21.34 MiB upload precedes two concurrent ones by 850-1450 pool ticks.
// Only provision a second buffer when an exact size class is already in use.
inline bool ExchangeSpareDue(std::uint64_t elapsed, bool host, unsigned count) {
    return elapsed == (host ? 60u : 90u) && count == 1;
}

// Per-trim budget, only for previously allocated device blocks. No new reservation.
struct PlatformRetention {
    unsigned kept24 = 0, kept32 = 0;
    bool Keep(std::uint64_t bytes, std::uint64_t age) {
        if (age >= 480) return false;
        if (bytes == (24ull << 20) && kept24 < 4) {
            ++kept24;
            return true;
        }
        if (bytes == (32ull << 20) && kept32 == 0) {
            ++kept32;
            return true;
        }
        return false;
    }
};

inline std::atomic<bool> retain_triplet_section{false};
inline std::atomic<bool> retain_episode_ring{false};
inline std::atomic<bool> retain_compact_section{false};
// Wall reuses existing device buffers near tick 8350 after the entry burst at ~5600.
// This experiment only extends lifetime. It never raises the retained block count.
inline std::atomic<std::uint64_t> compact_idle_ticks{1300};
inline std::atomic<bool> retain_descent_section{false};
inline std::atomic<bool> retain_device64_section{false};
inline std::atomic<bool> retry_ring_section{false};
inline std::atomic<bool> trim_host_section{false};
inline std::atomic<bool> guarded_copy_section{false};
inline std::atomic<bool> stream_backing_section{false};
inline std::atomic<bool> direct_copy_section{false};
inline std::atomic<bool> small_upload_batch_section{false};
inline std::atomic<bool> constant_writer_only{false};
inline std::atomic<bool> level_timer_labels{false};
static_assert(std::atomic<bool>::is_always_lock_free);

inline bool MatchesSection(const char* sections, const char* active) {
    if (!sections || !active || !*active) return false;
    const auto active_size = std::strlen(active);
    while (*sections) {
        const auto size = std::strcspn(sections, ",");
        if (size == active_size && std::memcmp(sections, active, size) == 0) return true;
        sections += size;
        if (*sections) ++sections;
    }
    return false;
}
// Called by GPU startup and the section observer, outside the fault handler.
inline void Enter(const char* section, bool epilogue = false) {
    maintenance_borrow.store(
        section && std::strcmp(section, "Section_Maintenance") == 0 &&
        MatchesSection(std::getenv("GOW3_BORROW32_LEVEL"), section),
        std::memory_order_relaxed);
    prepare_train_pair.store(
        section && std::strcmp(section, "Trains") == 0 &&
        MatchesSection(std::getenv("GOW3_PREPARE_PAIR_LEVEL"), section),
        std::memory_order_relaxed);
    prepare_exchange_pair.store(
        !epilogue && section && !std::strcmp(section, "Section_Exchange") &&
        MatchesSection(std::getenv("GOW3_EXCHANGE_PAIR_LEVEL"), section),
        std::memory_order_relaxed);
    retain_exchange_ring.store(
        !epilogue && section && !std::strcmp(section, "Section_Exchange") &&
        MatchesSection(std::getenv("GOW3_RETAIN_EXCHANGE_RING"), section),
        std::memory_order_relaxed);
    retain_train_stream.store(
        !epilogue && section && !std::strcmp(section, "Trains") &&
        MatchesSection(std::getenv("GOW3_RETAIN_TRAIN_STREAM"), section),
        std::memory_order_relaxed);
    retain_platform_section.store(
        section && std::strcmp(section, "Trains") == 0 &&
        MatchesSection(std::getenv("GOW3_RETAIN_PLATFORM_LEVEL"), section),
        std::memory_order_relaxed);
    retain_triplet_section.store(
        MatchesSection(std::getenv("GOW3_RETAIN_TRIPLET_LEVEL"), section),
        std::memory_order_relaxed);
    // Explicit benchmark selector only. Section_01 is shared with the epilogue.
    const bool wall_reuse = !epilogue && section && !std::strcmp(section, "Section_Wall") &&
        MatchesSection(std::getenv("GOW3_RETAIN_COMPACT_LEVEL"), section) &&
        MatchesSection(std::getenv("GOW3_WALL_REUSE_LEVEL"), section);
    compact_idle_ticks.store(wall_reuse ? 2900 : 1300, std::memory_order_relaxed);
    retain_compact_section.store(
        !epilogue && MatchesSection("Section_01,Section_Growth_Chamber,Section_Wall", section) &&
        MatchesSection(std::getenv("GOW3_RETAIN_COMPACT_LEVEL"), section),
        std::memory_order_relaxed);
    stream_backing_section.store(
        !epilogue && MatchesSection("Courtyard,Section_SpaceWeld", section) &&
        MatchesSection(std::getenv("GOW3_STREAM_BACKING_LEVEL"), section),
        std::memory_order_relaxed);
    retain_descent_section.store(
        MatchesSection(std::getenv("GOW3_RETAIN_DESCENT_LEVEL"), section),
        std::memory_order_relaxed);
    retain_device64_section.store(
        MatchesSection(std::getenv("GOW3_RETAIN_DEVICE64_LEVEL"), section),
        std::memory_order_relaxed);
    retry_ring_section.store(
        MatchesSection(std::getenv("GOW3_RETRY_RING_LEVEL"), section),
        std::memory_order_relaxed);
    trim_host_section.store(
        MatchesSection(std::getenv("GOW3_TRIM_HOST_LEVEL"), section),
        std::memory_order_relaxed);
    small_upload_batch_section.store(
        MatchesSection(std::getenv("GOW3_SMALL_UPLOAD_BATCH_LEVEL"), section),
        std::memory_order_relaxed);
    const char* forced = std::getenv("GOW3_DISJOINT_TIMER_LABEL_WRITE");
    const char* selected = std::getenv("KZSF_TIMER_LABEL_LEVEL");
    const char* restrict_writer = std::getenv("GOW3_CONSTANT_LABEL_WRITER_ONLY");
    const bool scoped = epilogue && section && !std::strcmp(section, "Section_01");
    const char* episode_ring = std::getenv("GOW3_EPILOGUE_RING");
    retain_episode_ring.store(scoped && !forced && episode_ring && !std::strcmp(episode_ring, "1"),
                              std::memory_order_relaxed);
    const bool guarded = !forced && (scoped || MatchesSection(std::getenv("GOW3_GUARDED_COPY_LEVEL"), section));
    guarded_copy_section.store(guarded, std::memory_order_relaxed);
    direct_copy_section.store(guarded && (scoped || MatchesSection(std::getenv("GOW3_DIRECT_COPY_LEVEL"), section)),
                              std::memory_order_relaxed);
    constant_writer_only.store(guarded || (restrict_writer && std::strcmp(restrict_writer, "1") == 0),
                               std::memory_order_relaxed);
    const bool enabled = forced ? std::strcmp(forced, "1") == 0 :
                         (guarded || MatchesSection(selected, section));
    level_timer_labels.store(enabled, std::memory_order_relaxed);
}

inline std::uint64_t TextureUploadBatchBytes(std::uint64_t default_bytes) {
    constexpr std::uint64_t small_batch_bytes = 64ull * 1024 * 1024;
    return default_bytes > small_batch_bytes &&
                   small_upload_batch_section.load(std::memory_order_relaxed)
               ? small_batch_bytes
               : default_bytes;
}

inline bool TimerLabelsEnabled() {
    return level_timer_labels.load(std::memory_order_relaxed);
}
}
