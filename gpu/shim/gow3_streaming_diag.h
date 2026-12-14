#pragma once
#include <array>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
namespace StreamingDiag {
enum Stage { SparseBind, QueueSubmit, CounterQuery, ImageAlloc, BufferAlloc, MemoryBudget, DrawDrain, GuestCopy, MappedFlush, ImageVkCreate, ImageVkRequirements, ImageVkAllocate, ImageVkBind, ImageAccounting, ImageFormatQuery, Count };
inline bool Enabled() { static const bool v=[] { const char* e=std::getenv("GOW3_STREAMING_DIAG"); return e && e[0]=='1'; }(); return v; }
inline std::array<std::atomic<unsigned long long>, Count> ns{}, calls{};
struct Scope {
    Stage stage;
    bool active=Enabled();
    std::chrono::steady_clock::time_point start;
    explicit Scope(Stage s, bool enabled=true):stage(s),active(enabled && Enabled()) { if(active) start=std::chrono::steady_clock::now(); }
    ~Scope() { if(active) { ns[stage].fetch_add(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count(),std::memory_order_relaxed); calls[stage].fetch_add(1,std::memory_order_relaxed); } }
};
inline thread_local bool in_image_creation=false;
struct ImageContext { bool previous=in_image_creation; ImageContext(){in_image_creation=true;} ~ImageContext(){in_image_creation=previous;} };
void CopyReport(bool report);
inline void Frame(bool report) {
    if(!Enabled()) return;
    CopyReport(report);
    constexpr const char* names[]={"sparse bind","queue submit","counter query","image alloc","buffer alloc","memory budget","draw drain","guest copy","mapped flush","image vkCreateImage","image memory requirements","image vkAllocateMemory","image vkBindMemory","image accounting","image format query"};
    for(unsigned i=0;i<Count;++i) {
        const auto time=ns[i].exchange(0,std::memory_order_relaxed), count=calls[i].exchange(0,std::memory_order_relaxed);
        if(report && count) std::printf("       streaming API: %s %llu calls %.3f ms (inclusive process wall)\n",names[i],count,time/1e6);
    }
}
}
