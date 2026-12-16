// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(KZSF_GRAIN_PROBE) && defined(__linux__)
#include <array>
#include <cstdio>
#include <cstdint>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>

namespace GrainProbe {
inline unsigned long long Now() {
    timespec t{};
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000ULL + t.tv_nsec / 1000;
}
// Compare the same raw prefix, even for tiled images. This is a guest snapshot,
// not proof of the contents in GPU memory. Never fault in protected guest data.
inline void Prefix(const char* event, std::uintptr_t address, const void* source,
                   unsigned tile, unsigned pitch) {
    std::array<unsigned char, 512> bytes{};
    iovec local{bytes.data(), bytes.size()};
    iovec remote{const_cast<void*>(source), bytes.size()};
    const auto n = process_vm_readv(getpid(), &local, 1, &remote, 1, 0);
    unsigned long long h = 14695981039346656037ULL;
    if (n == 512) {
        for (auto v : bytes) h = (h ^ v) * 1099511628211ULL;
    } else {
        h = 0;
    }
    std::fprintf(stderr, "GrainLut %llu %s %llx %zd %016llx %u %u %d\n",
                 Now(), event, (unsigned long long)address, n, h, tile, pitch, gettid());
}
}
#endif

