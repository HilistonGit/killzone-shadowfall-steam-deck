// Linux only. Compile with -ffunction-sections -fdata-sections -Wl,--gc-sections.
#define main unused_probe_main
#include "../src/probe.c"
#undef main
#include <assert.h>

int main(void) {
    unsigned char base[8] = {0}, controller[0xb0] = {0};
    uintptr_t table[48] = {0}, entity[300] = {0}, hit[8] = {0};
    image = base;
    table[0x140 / 8] = (uintptr_t)base + 0xa7ab20;
    table[0x138 / 8] = (uintptr_t)base + 0xb67220;
    entity[0] = (uintptr_t)table;
    entity[0x948 / 8] = (uintptr_t)controller;
    hit[7] = (uintptr_t)entity;
    for (unsigned i = 0; i < 4; ++i) {
        uintptr_t stack[3] = {0, 0x1234, 0};
        greg_t g[NGREG] = {0};
        g[REG_RDI] = i == 3 ? 0 : (uintptr_t)hit;
        g[REG_RIP] = 0x5678;
        g[REG_RBP] = 0x9999;
        g[REG_RSP] = (uintptr_t)&stack[1];
        controller[0xa0] = i != 1;
        controller[0xa1] = i == 2;
        errno = EAGAIN;
        bench_hit(g);
        assert(errno == EAGAIN);
        assert(g[REG_RIP] == (i ? 0x5678 : 0x1234));
        assert((uintptr_t)g[REG_RSP] == (uintptr_t)&stack[i ? 0 : 2]);
        assert(stack[0] == (i ? 0x9999 : 0));
    }
    assert(bench_player_hits == 1 && bench_other_hits == 3);
    puts("Local protection and AI, remote, invalid object forwarding passed");
}
