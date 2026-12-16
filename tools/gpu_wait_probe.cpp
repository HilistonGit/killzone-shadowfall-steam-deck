// Linux/libstdc++ diagnostic only. Sites are relative to the GPU shared object.
// Only wrap references from this object. Calls inside drivers remain invisible.
#include <cerrno>
#include <cstdio>
#include <condition_variable>
#include <dlfcn.h>
#include <pthread.h>
#include <unistd.h>
#include <time.h>

namespace {
unsigned long long now_us() {
    timespec t{};
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000ULL + t.tv_nsec / 1000;
}
struct Timer {
    const char* op;
    void* site;
    unsigned long long start;
    Timer(const char* label, void* caller) : op(label), site(caller) {
        static thread_local const bool main = gettid() == getpid();
        start = main ? now_us() : 0;
    }
    void finish(int rc) const {
        if (!start) return;
        auto end = now_us();
        if (end-start < 3000) return;
        int saved = errno;
        static unsigned emitted;
        Dl_info info{};
        if (emitted < 20000 && dladdr(site, &info) && info.dli_fbase) {
            ++emitted;
            auto off = reinterpret_cast<uintptr_t>(site) - reinterpret_cast<uintptr_t>(info.dli_fbase);
            char line[196];
            int n = snprintf(line, sizeof line,
                "GpuHostWait op=%s site=0x%zx end_us=%llu duration_us=%llu tid=%d rc=%d\n",
                op, size_t(off), end, end-start, gettid(), rc);
            if (n > 0 && size_t(n) < sizeof line) {
                auto bytes = write(STDERR_FILENO, line, n);
                (void)bytes;
            }
        }
        errno = saved;
    }
};
}
#define TRACE_CALL(name, label, params, args) \
    extern "C" int __real_##name params; \
    extern "C" int __wrap_##name params { \
        Timer t(label, __builtin_return_address(0)); \
        int rc = __real_##name args; \
        t.finish(rc); \
        return rc; \
    }
TRACE_CALL(pthread_mutex_lock, "lock", (pthread_mutex_t* m), (m))
TRACE_CALL(pthread_cond_wait, "wait", (pthread_cond_t* c, pthread_mutex_t* m), (c,m))
TRACE_CALL(pthread_cond_clockwait, "clock", (pthread_cond_t* c, pthread_mutex_t* m,
           clockid_t id, const timespec* limit), (c,m,id,limit))

using Lock = std::unique_lock<std::mutex>;
extern "C" void __real__ZNSt18condition_variable4waitERSt11unique_lockISt5mutexE(
    std::condition_variable*, Lock&);
extern "C" void __wrap__ZNSt18condition_variable4waitERSt11unique_lockISt5mutexE(
    std::condition_variable* cv, Lock& lock) {
    Timer t("cpp", __builtin_return_address(0));
    __real__ZNSt18condition_variable4waitERSt11unique_lockISt5mutexE(cv, lock);
    t.finish(0);
}

