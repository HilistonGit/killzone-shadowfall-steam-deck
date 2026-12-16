#include "../src/runtime_memory.c"
#include <assert.h>
int main(void) {
    unsigned char pool[128]={0}, out[16]={0};
    Vma regions[]={{.start=0x1000,.end=0x1020,.kind=KIND_DIRECT,.phys=16},
                   {.start=0x2000,.end=0x2010,.kind=KIND_DIRECT,.phys=64}};
    backing_base=pool; vmas=regions; vma_count=2;
    for (int i=0;i<128;i++) pool[i]=i;
    assert(runtime_memory_read_unique_backing(0x1008,out,16));
    assert(out[0]==24 && out[15]==39);
    memset(out,0xAB,sizeof out);
    regions[1].phys=39;
    assert(!runtime_memory_read_unique_backing(0x1008,out,16));
    regions[1].phys=40;
    assert(runtime_memory_read_unique_backing(0x1008,out,16));
    memset(out,0xAB,sizeof out);
    assert(!runtime_memory_read_unique_backing(0x101f,out,2));
    assert(!runtime_memory_read_unique_backing(UINTPTR_MAX-3,out,8));
    assert(!runtime_memory_read_unique_backing(0x1100,out,1));
    regions[1].phys=64;
    assert(runtime_memory_move_unique_backing(0x2000,0x1000,16,0));
    assert(pool[64]==64);
    assert(runtime_memory_move_unique_backing(0x2000,0x1000,16,1));
    assert(pool[64]==16 && pool[79]==31);
    assert(runtime_memory_move_unique_backing(0x1004,0x1000,16,1));
    assert(pool[20]==16 && pool[35]==31);
    unsigned char saved[128];
    memcpy(saved,pool,sizeof pool);
    regions[1].phys=18;
    assert(!runtime_memory_move_unique_backing(0x2000,0x1000,16,1));
    assert(!runtime_memory_move_unique_backing(0x200f,0x1000,2,1));
    assert(memcmp(saved,pool,sizeof pool)==0);
    regions[0].prot=3;
    regions[1].prot=3;
    assert(!runtime_memory_move_cpu_backing(0x2000,0x1000,16));
    regions[1].phys=64;
    assert(!runtime_memory_move_cpu_backing(0x200f,0x1000,2));
    assert(!runtime_memory_move_cpu_backing(0x2000,UINTPTR_MAX-3,8));
    regions[1].prot=1;
    assert(!runtime_memory_move_cpu_backing(0x2000,0x1000,16));
    regions[1].prot=3;
    regions[0].prot=0x10;
    assert(!runtime_memory_move_cpu_backing(0x2000,0x1000,16));
    assert(memcmp(saved,pool,sizeof pool)==0);
    regions[0].prot=3;
    assert(runtime_memory_move_cpu_backing(0x2000,0x1000,16));
    assert(!memcmp(pool+64,saved+16,16));
    assert(runtime_memory_move_cpu_backing(0x1004,0x1000,16));
    assert(!memcmp(pool+20,saved+16,16));
    regions[0].kind=KIND_RESERVED;
    assert(!runtime_memory_read_unique_backing(0x1008,out,1));
    for (int i=0;i<16;i++) assert(out[i]==0xAB);
}