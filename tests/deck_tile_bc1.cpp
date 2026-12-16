#define KZSF_TILE_PROBE
#include "../gpu/shim/kzsf_tile_probe.h"
#include <cassert>
int main() {
    unsigned char b[8]{0xe0,7,0,0,0xe4};
    assert(TileProbe::GreenBC1(b,0,0)==378 && TileProbe::GreenBC1(b,1,0)==0);
    assert(TileProbe::GreenBC1(b,2,0)==252 && TileProbe::GreenBC1(b,3,0)==126);
    b[0]=b[1]=0; b[2]=0xe0; b[3]=7;
    assert(TileProbe::GreenBC1(b,2,0)==189 && TileProbe::GreenBC1(b,3,0)==0);
    unsigned char tile[512]{};
    std::array<char,257> out{};
    assert(!TileProbe::BC1Signs(0,out));
    // Block (2,1) lies at Morton index 6. Only (8,4) selects bright green.
    tile[6*8+2]=0xe0; tile[6*8+3]=7; tile[6*8+4]=1;
    assert(TileProbe::BC1Signs(reinterpret_cast<std::uintptr_t>(tile),out));
    for(unsigned i=0;i<256;++i) assert(out[i]==(i==34?'8':'0'));
}
