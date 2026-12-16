// Linux diagnostic build only. A guest memory fault can interrupt stdio.
#pragma once
#ifdef KZSF_READBACK_SAMPLE
#include <cstdint>
#include <time.h>
#include <unistd.h>

namespace ReadbackSample {
using Word = std::uint64_t;
inline thread_local Word site = ~Word{0};
template<class T> struct Scoped {
    T& slot;
    T previous;
    Scoped(T& ref, T value) : slot(ref), previous(ref) { slot = value; }
    ~Scoped() { slot = previous; }
};
inline Word Now() {
    timespec t{};
    clock_gettime(CLOCK_MONOTONIC, &t);
    return Word(t.tv_sec) * 1000000 + t.tv_nsec / 1000;
}
struct Request {
    Word start = Now(), execute{}, finish_begin{}, finish_end{}, done{}, padded{};
    Word ranges{}, first_address{}, first_bytes{};
    void Report(Word address, bool writing) const {
        const Word end = Now();
        if (end - start < 2000) return;
        char line[320] = "BenchReadbackHex";
        auto* p = line + sizeof("BenchReadbackHex") - 1;
        const Word fields[] = {start, execute, finish_begin, finish_end, done, end,
                               site, address, padded, Word(writing), Word(gettid()),
                               ranges, first_address, first_bytes};
        for (auto v : fields) {
            *p++ = ' ';
            for (int shift = 60; shift >= 0; shift -= 4)
                *p++ = "0123456789abcdef"[(v >> shift) & 15];
        }
        *p++ = '\n';
        const auto written = write(2, line, p - line);
        (void)written;
    }
};
inline thread_local Request* active = nullptr;
}
#endif
