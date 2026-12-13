// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// c++ -std=c++11 scripts/tests/led_regions.cpp -o /tmp/led_regions && /tmp/led_regions
#include "../../src/leds/LedRegions.h"
#include <cassert>
#include <algorithm>
using namespace LedRegions;
struct Pixel
{
    int rgb;
    Pixel(int r = 1, int g = 2, int b = 3) : rgb((r << 16) | (g << 8) | b) {}
};

int main()
{
    const int colours[] = {0xff0000, 0xffff00, 0x00ff00, 0x0000ff};
    const Region order[] = {Region::Button2, Region::Button1, Region::Button4,
                            Region::Button3, Region::Stem, Region::Head};
    const int starts[] = {0, 8, 19, 31, 41, 56};
    for (int i = 0; i < 6; ++i) assert(range(order[i],124).first == starts[i]);
    for (int n = 0; n <= 300; ++n)
    {
        int next = 0;
        for (auto region : order)
        {
            Range r = range(region,n);
            assert(r.first == next && r.count >= 0 && (n < 6 || r.count));
            next += r.count;
        }
        assert(next == n && range(Region::All,n).count == n);
        assert(range(Region::Buttons,n).count == range(Region::Stem,n).first);
        Pixel buf[302];
        for (int held = 15; held >= 0; --held)
        {
            std::fill(buf,buf+n+2,Pixel());
            overlay(buf+1,n,held);
            assert(buf[0].rgb == 0x010203 && buf[n+1].rgb == 0x010203);
            for (auto region : order)
            {
                int key = int(region);
                int expected = key < 4 && (held & (1 << key)) ? colours[key] : 0x010203;
                draw(buf+1,n,region,[&](Pixel *p,int size){
                    for (int i=0;i<size;++i) assert(p[i].rgb == expected);
                });
            }
        }
    }
    Map calibrated;
    assert(calibrated.parse("B10,A25,D40,C53,S72,H160",160));
    assert(calibrated.get(Region::Buttons).count == 53);
    assert(calibrated.get(Region::Head).first == 72);
    assert(calibrated.parse("A7,B8,C10,D11,S14,H20",20));
    Pixel scratch[20];
    overlay(scratch,20,5,&calibrated);
    for (int i=0;i<20;++i)
        assert(scratch[i].rgb == (i < 7 ? 0xff0000 : (i==8 || i==9) ? 0x00ff00 : 0x010203));
    for (auto invalid : {"","wrong","A1,B2,C3,D4,S5,H19","A1,B1,C3,D4,S5,H20",
                         "A1,A2,C3,D4,S5,H20","A1,B2,C3,D4,H5,S20","A1,B2,C3,D4,S5,H21",
                         "A1,B2,C3,D4,S5,H20,","A1,B2,C3,D4,S5","A1,B2,C3,D4,S5,H9999999999"})
        assert(!calibrated.parse(invalid,20));
    assert(calibrated.get(Region::Button1).count == 7);
    assert(!calibrated.parse(nullptr,20));
    for (int n=1;n<=300;++n)
    {
        assert(calibrated.parse("auto",n));
        for (int i=0;i<8;++i)
        {
            const auto a = calibrated.get(static_cast<Region>(i));
            const auto b = range(static_cast<Region>(i),n);
            assert(a.first == b.first && a.count == b.count);
        }
    }
}
