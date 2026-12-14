// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#if defined(__x86_64__) || defined(_M_X64)
#include <emmintrin.h>
#endif
namespace Gow3Copy {
// Experimental bulk upload copy. The destination is CPU-mapped staging, not guest
// memory; stream stores avoid displacing game data from cache. Exact byte copy,
// including unaligned prefix/tail. SFENCE completes stores before task completion.
inline void CopyBytes(void* destination, const void* source, std::size_t size, bool streaming) {
#if defined(__x86_64__) || defined(_M_X64)
    if(streaming && size>=65536) {
        auto* dst=static_cast<unsigned char*>(destination);
        auto* src=static_cast<const unsigned char*>(source);
        const auto prefix=(-reinterpret_cast<std::uintptr_t>(dst))&15u;
        std::memcpy(dst,src,prefix); dst+=prefix; src+=prefix; size-=prefix;
        while(size>=64) {
            const auto a=_mm_loadu_si128(reinterpret_cast<const __m128i*>(src));
            const auto b=_mm_loadu_si128(reinterpret_cast<const __m128i*>(src+16));
            const auto c=_mm_loadu_si128(reinterpret_cast<const __m128i*>(src+32));
            const auto d=_mm_loadu_si128(reinterpret_cast<const __m128i*>(src+48));
            _mm_stream_si128(reinterpret_cast<__m128i*>(dst),a);
            _mm_stream_si128(reinterpret_cast<__m128i*>(dst+16),b);
            _mm_stream_si128(reinterpret_cast<__m128i*>(dst+32),c);
            _mm_stream_si128(reinterpret_cast<__m128i*>(dst+48),d);
            src+=64; dst+=64; size-=64;
        }
        _mm_sfence();
        std::memcpy(dst,src,size);
        return;
    }
#else
    (void)streaming;
#endif
    std::memcpy(destination,source,size);
}
}
