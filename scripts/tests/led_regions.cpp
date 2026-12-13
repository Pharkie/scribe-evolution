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
}
