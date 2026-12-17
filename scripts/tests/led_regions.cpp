// SPDX-License-Identifier: CC-BY-NC-SA-4.0
// c++ -std=c++11 scripts/tests/led_regions.cpp -o /tmp/led_regions && /tmp/led_regions
#include "../../src/leds/LedFeedback.h"
#include <cassert>
#include <algorithm>
using namespace LedRegions;
struct Pixel
{
    int rgb, r, g, b;
    Pixel(int r = 1, int g = 2, int b = 3) : rgb((r << 16) | (g << 8) | b), r(r), g(g), b(b) {}
};

int main()
{
    const int colours[] = {0xff2080, 0x00e5c6, 0x8020ff, 0xffab80};
    using LedFeedback::State;
    assert(LedFeedback::welcomeOnRecovery(State::Waiting, State::Idle));
    assert(LedFeedback::welcomeOnRecovery(State::Waiting, State::Printing));
    for (auto next : {State::Paper, State::Fault, State::Waiting})
        assert(!LedFeedback::welcomeOnRecovery(State::Waiting, next));
    assert(!LedFeedback::welcomeOnRecovery(State::Idle, State::Idle));
    assert(!LedFeedback::welcomeOnRecovery(State::Paper, State::Idle));
    Map map;
    assert(map.parse("auto",124));
    Pixel frame[124];
    for (int i=0; i<4; ++i)
    {
        LedFeedback::Animation a;
        const uint32_t start = UINT32_MAX - 200;
        auto draw = [&](uint32_t t, int held, State s) {
            std::fill(frame,frame+124,Pixel());
            a.tick(start+t,held,s);
            a.render(frame,map,start+t);
        };
        draw(0,1<<i,State::Idle);
        const int key = map.get(static_cast<Region>(i)).first;
        assert(frame[key].rgb==colours[i]);
        draw(100,0,State::Idle);
        assert(frame[key].rgb==colours[i] && frame[41].rgb==colours[i] && frame[55].rgb==0x010203);
        draw(740,0,State::Idle);
        assert(frame[41].rgb==0x010203 && frame[55].rgb==colours[i]);
        draw(820,0,State::Idle);
        assert(frame[123].rgb==colours[i]);
        draw(1100,0,State::Idle);
        for(auto p:frame) assert(p.rgb==0x010203);
        draw(1200,15,State::Printing);
        draw(2020,15,State::Printing);
        assert(frame[key].rgb==colours[i] && frame[56].g>0 && !frame[56].r && !frame[56].b);
        draw(2200,0,State::Waiting);
        assert(!frame[56].r && frame[56].b > frame[56].g && frame[0].rgb==0x010203);
        draw(2400,15,State::Paper);
        assert(a.travelling==-1 && frame[56].r>frame[56].g && frame[56].g>0);
        draw(2500,15,State::Fault);
        int initial=frame[0].r;
        draw(3600,15,State::Fault);
        for(auto p:frame) assert(p.r>initial && !p.g && !p.b);
        draw(3700,15,State::Idle);
        assert(a.travelling==-1 && frame[key].rgb==colours[i]);
        draw(3800,0,State::Idle);
        Map draft;
        assert(draft.parse("A2,B3,C4,D5,S6,H124",124));
        a.startPreview(draft,0,State::Idle,start+3900);
        draw(3900,0,State::Idle);
        assert(frame[0].rgb==colours[0]);
        draw(5000,0,State::Idle);
        assert(!a.preview && frame[0].rgb==0x010203);
        a.startPreview(map,-1,State::Printing,start+5100);
        draw(8300,0,State::Idle);
        assert(!a.preview && frame[56].rgb==0x010203);
        a.startPreview(map,-1,State::Paper,start+8400);
        draw(8401,0,State::Fault);
        assert(!a.preview && frame[0].r>0 && !frame[0].g);
    }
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
        assert(scratch[i].rgb == (i < 7 ? colours[0] : (i==8 || i==9) ? colours[2] : 0x010203));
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
