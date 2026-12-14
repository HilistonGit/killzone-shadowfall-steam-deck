#include "../gpu/shim/kzsf_level_profile.h"
#include <cassert>
#include <cstdlib>

int main() {
    using namespace KzsfLevelProfile;
    unsetenv("GOW3_DISJOINT_TIMER_LABEL_WRITE");
    unsetenv("KZSF_TIMER_LABEL_LEVEL");
    unsetenv("GOW3_SMALL_UPLOAD_BATCH_LEVEL");
    constexpr auto mib = 1024ull * 1024;
    Enter("Section_Rooftops_1");
    assert(TextureUploadBatchBytes(128 * mib) == 128 * mib);
    setenv("GOW3_SMALL_UPLOAD_BATCH_LEVEL", "Section_Rooftops_1", 1);
    Enter("Section_Rooftops_1");
    assert(TextureUploadBatchBytes(128 * mib) == 64 * mib);
    assert(TextureUploadBatchBytes(32 * mib) == 32 * mib);
    assert(TextureUploadBatchBytes(0) == 0);
    Enter("Section_Rooftops_2");
    assert(TextureUploadBatchBytes(128 * mib) == 128 * mib);
    Enter(nullptr);
    assert(TextureUploadBatchBytes(128 * mib) == 128 * mib);
    Enter("Section_Urban");
    assert(!TimerLabelsEnabled());
    setenv("KZSF_TIMER_LABEL_LEVEL", "Section_Urban", 1);
    Enter(nullptr);
    assert(!TimerLabelsEnabled());
    Enter("Section_Urban");
    assert(TimerLabelsEnabled());
    Enter("");
    assert(!TimerLabelsEnabled());
    Enter("Section_Wall");
    assert(!TimerLabelsEnabled());
    setenv("KZSF_TIMER_LABEL_LEVEL", "Section_Urban,Trains", 1);
    Enter("Section_Urban");
    assert(TimerLabelsEnabled());
    Enter("Trains");
    assert(TimerLabelsEnabled());
    Enter("Train");
    assert(!TimerLabelsEnabled());
    Enter("Section_Wall");
    assert(!TimerLabelsEnabled());
    Enter(nullptr);
    assert(!TimerLabelsEnabled());
    setenv("GOW3_DISJOINT_TIMER_LABEL_WRITE", "0", 1);
    Enter("Section_Urban");
    assert(!TimerLabelsEnabled());
    setenv("GOW3_DISJOINT_TIMER_LABEL_WRITE", "1", 1);
    Enter(nullptr);
    assert(TimerLabelsEnabled());
}
