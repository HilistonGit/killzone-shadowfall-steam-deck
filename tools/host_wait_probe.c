/* Linux diagnostic executable only. No instrumentation in normal builds.
 * Observe host calls from the executable, not calls internal to shared libraries.
 * A matching signal attempt is evidence of a candidate producer, not ownership. */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>

static _Thread_local int main_thread;
static _Atomic(pthread_cond_t *) awaited;
static _Atomic unsigned emitted;
static int is_main(void) {
    if (!main_thread) main_thread = gettid() == getpid() ? 1 : -1;
    return main_thread == 1;
}
static uint64_t stamp(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}
static void emit(const char *op, const void *site, uint64_t end, uint64_t duration, int rc) {
    int saved = errno;
    if (atomic_fetch_add_explicit(&emitted, 1, memory_order_relaxed) < 20000) {
        char line[180];
        int n = snprintf(line, sizeof(line),
            "HostWait op=%s site=%p end_us=%llu duration_us=%llu tid=%d rc=%d\n",
            op, site, (unsigned long long)end, (unsigned long long)duration, gettid(), rc);
        if (n > 0 && (size_t)n < sizeof(line)) {
            ssize_t written = write(STDERR_FILENO, line, (size_t)n);
            (void)written;
        }
    }
    errno = saved;
}
extern int __real_pthread_mutex_lock(pthread_mutex_t *);
extern int __real_pthread_cond_wait(pthread_cond_t *, pthread_mutex_t *);
extern int __real_pthread_cond_timedwait(pthread_cond_t *, pthread_mutex_t *, const struct timespec *);
extern int __real_pthread_cond_signal(pthread_cond_t *);
extern int __real_pthread_cond_broadcast(pthread_cond_t *);

int __wrap_pthread_mutex_lock(pthread_mutex_t *mutex) {
    if (!is_main()) return __real_pthread_mutex_lock(mutex);
    uint64_t start = stamp();
    int rc = __real_pthread_mutex_lock(mutex);
    uint64_t end = stamp();
    if (end-start >= 3000)
        emit("lock", __builtin_return_address(0), end, end-start, rc);
    return rc;
}
static int observe(pthread_cond_t *cond, pthread_mutex_t *mutex,
                   const struct timespec *deadline, const void *site) {
    int tracing = is_main();
    uint64_t start = 0;
    if (tracing) {
        start = stamp();
        atomic_store(&awaited, cond);
    }
    int rc = deadline ? __real_pthread_cond_timedwait(cond, mutex, deadline)
                      : __real_pthread_cond_wait(cond, mutex);
    if (tracing) {
        atomic_store(&awaited, NULL);
        uint64_t end = stamp();
        if (end-start >= 3000)
            emit(deadline ? "timed" : "wait", site, end, end-start, rc);
    }
    return rc;
}
int __wrap_pthread_cond_wait(pthread_cond_t *c, pthread_mutex_t *m) {
    return observe(c, m, NULL, __builtin_return_address(0));
}
int __wrap_pthread_cond_timedwait(pthread_cond_t *c, pthread_mutex_t *m, const struct timespec *end) {
    return observe(c, m, end, __builtin_return_address(0));
}
int __wrap_pthread_cond_signal(pthread_cond_t *c) {
    uint64_t at = c == atomic_load(&awaited) ? stamp() : 0;
    int rc = __real_pthread_cond_signal(c);
    if (at) emit("signal", __builtin_return_address(0), at, 0, rc);
    return rc;
}
int __wrap_pthread_cond_broadcast(pthread_cond_t *c) {
    uint64_t at = c == atomic_load(&awaited) ? stamp() : 0;
    int rc = __real_pthread_cond_broadcast(c);
    if (at) emit("broadcast", __builtin_return_address(0), at, 0, rc);
    return rc;
}

extern int __real_pthread_rwlock_rdlock(pthread_rwlock_t *);
int __wrap_pthread_rwlock_rdlock(pthread_rwlock_t *lock) {
    if (!is_main()) return __real_pthread_rwlock_rdlock(lock);
    uint64_t start = stamp();
    int rc = __real_pthread_rwlock_rdlock(lock);
    uint64_t end = stamp();
    if (end-start >= 3000)
        emit("rdlock", __builtin_return_address(0), end, end-start, rc);
    return rc;
}

extern int __real_pthread_rwlock_wrlock(pthread_rwlock_t *);
int __wrap_pthread_rwlock_wrlock(pthread_rwlock_t *lock) {
    if (!is_main()) return __real_pthread_rwlock_wrlock(lock);
    uint64_t start = stamp();
    int rc = __real_pthread_rwlock_wrlock(lock);
    uint64_t end = stamp();
    if (end-start >= 3000)
        emit("wrlock", __builtin_return_address(0), end, end-start, rc);
    return rc;
}
