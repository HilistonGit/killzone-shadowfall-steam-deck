// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(KZSF_TILE_PROBE) && defined(__linux__)
#include <array>
#include <cstdint>
#include <cstdio>
#include <sys/uio.h>
#include <unistd.h>

namespace TileProbe {
// Thin 1D RGBA8, 128-pixel pitch. Only fetch four 8x8 tiles from each of
// the first four tile rows. A failed or partial read is never a signature.
inline bool Fingerprint(std::uintptr_t address, std::array<char, 1025>& out) {
    std::array<unsigned char, 4096> data{};
    iovec local{data.data(), data.size()};
    iovec remote[4]{};
    for (unsigned i = 0; i < 4; ++i)
        remote[i] = {reinterpret_cast<void*>(address + 4096 * i), 1024};
    if (process_vm_readv(getpid(), &local, 1, remote, 4, 0) != 4096)
        return false;
    auto spread = [](unsigned v) { return (v & 1) | ((v & 2) << 1) | ((v & 4) << 2); };
    auto pixel = [&](unsigned x, unsigned y, unsigned ch) -> int {
        x &= 31;
        y &= 31;
        const unsigned tile = (y / 8) * 4 + x / 8;
        return data[tile * 256 + 4 * (spread(x) + 2 * spread(y)) + ch];
    };
    for (unsigned ch = 0; ch < 4; ++ch) {
        unsigned bits = 0;
        for (unsigned i = 0; i < 1024; ++i) {
            unsigned x = i % 32, y = i / 32;
            int edge = 4 * pixel(x,y,ch) - pixel(x-1,y,ch) - pixel(x+1,y,ch)
                     - pixel(x,y-1,ch) - pixel(x,y+1,ch);
            bits = ((bits << 1) | unsigned(edge > 0)) & 15;
            if (i % 4 == 3)
                out[ch * 256 + i / 4] = "0123456789abcdef"[bits];
        }
    }
    out.back() = 0;
    return true;
}
// First Thin1D microtile of BC1 = 8x8 blocks, or 32x32 texels.
// f6e9c7fe uses only green. Scale all values by six to keep interpolants exact.
inline int GreenBC1(const unsigned char* block, unsigned x, unsigned y) {
    const unsigned a = block[0] | (unsigned(block[1]) << 8);
    const unsigned b = block[2] | (unsigned(block[3]) << 8);
    const int g0 = (a >> 5) & 63, g1 = (b >> 5) & 63;
    switch ((block[4 + (y & 3)] >> (2 * (x & 3))) & 3) {
    case 0: return 6 * g0;
    case 1: return 6 * g1;
    case 2: return a > b ? 4 * g0 + 2 * g1 : 3 * (g0 + g1);
    default: return a > b ? 2 * g0 + 4 * g1 : 0;
    }
}

inline bool BC1Signs(std::uintptr_t address, std::array<char, 257>& out) {
    std::array<unsigned char, 512> data{};
    iovec local{data.data(), data.size()};
    iovec remote{reinterpret_cast<void*>(address), data.size()};
    if (process_vm_readv(getpid(), &local, 1, &remote, 1, 0) != 512)
        return false;
    auto pixel = [&](unsigned x, unsigned y) {
        auto spread = [](unsigned v) { return (v & 1) | ((v & 2) << 1) | ((v & 4) << 2); };
        const unsigned block = spread(x >> 2) + 2 * spread(y >> 2);
        return GreenBC1(data.data() + block * 8, x, y);
    };
    unsigned bits = 0;
    for (unsigned i = 0; i < 1024; ++i) {
        unsigned x = i % 32, y = i / 32;
        int edge = 4 * pixel(x,y) - pixel(x-1,y) - pixel(x+1,y) - pixel(x,y-1) - pixel(x,y+1);
        bits = ((bits << 1) | unsigned(edge > 0)) & 15;
        if (i % 4 == 3)
            out[i / 4] = "0123456789abcdef"[bits];
    }
    out.back() = 0;
    return true;
}
} // namespace TileProbe
#endif
