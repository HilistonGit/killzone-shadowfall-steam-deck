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
} // namespace TileProbe
#endif
