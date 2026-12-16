#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <pthread.h>
#include <time.h>
#include <unistd.h>
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cv = PTHREAD_COND_INITIALIZER;
static int ready;
static void *producer(void *unused) {
    (void)unused;
    pthread_mutex_lock(&lock);
    usleep(10000);
    ready = 1;
    pthread_cond_signal(&cv);
    pthread_mutex_unlock(&lock);
    return NULL;
}
static pthread_rwlock_t rw = PTHREAD_RWLOCK_INITIALIZER;
static pthread_barrier_t sync_point;
static void *hold(void *unused) {
    (void)unused;
    assert(!pthread_rwlock_wrlock(&rw));
    pthread_barrier_wait(&sync_point);
    usleep(30000);
    assert(!pthread_rwlock_unlock(&rw));
    return NULL;
}
int main(void) {
    pthread_t thread;
    pthread_mutex_lock(&lock);
    assert(!pthread_create(&thread, NULL, producer, NULL));
    while (!ready) assert(!pthread_cond_wait(&cv, &lock));
    struct timespec end;
    clock_gettime(CLOCK_REALTIME, &end);
    end.tv_nsec += 10000000;
    end.tv_sec += end.tv_nsec / 1000000000;
    end.tv_nsec %= 1000000000;
    assert(pthread_cond_timedwait(&cv, &lock, &end) == ETIMEDOUT);
    pthread_mutex_unlock(&lock);
    pthread_join(thread, NULL);
    assert(!pthread_barrier_init(&sync_point, NULL, 2));
    for (int i=0; i<2; ++i) {
        assert(!pthread_create(&thread, NULL, hold, NULL));
        pthread_barrier_wait(&sync_point);
        assert(!(i ? pthread_rwlock_wrlock(&rw) : pthread_rwlock_rdlock(&rw)));
        assert(!pthread_rwlock_unlock(&rw));
        pthread_join(thread, NULL);
    }
    pthread_barrier_destroy(&sync_point);
}
