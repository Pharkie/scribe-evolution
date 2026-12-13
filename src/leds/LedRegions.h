// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <stdint.h>

namespace LedRegions
{
enum class Region : uint8_t { Button1, Button2, Button3, Button4, Stem, Head, Buttons, All };

struct Range
{
    int first;
    int count;
};

// Provisional physical order from the USB-C end. The base has 41 pixels
// partitioned at the key seams, then 15 on the stem and ~68 around the head.
// Change these lengths after counting the assembled strip.
struct Section { Region region; int pixels; };
constexpr Section layout[] = {
    {Region::Button2, 8}, {Region::Button1, 11}, {Region::Button4, 12},
    {Region::Button3, 10}, {Region::Stem, 15}, {Region::Head, 68}
};

inline Range range(Region region, int count)
{
    if (count <= 0) return {0, 0};
    if (region == Region::All) return {0, count};
    int total = 0;
    for (const auto &section : layout) total += section.pixels;
    int offset = 0, first = 0, index = 0;
    for (const auto &section : layout)
    {
        offset += section.pixels;
        ++index;
        int end = (offset * count + total / 2) / total;
        // Give each region a pixel where possible. On very short strips
        // prioritise the buttons in wire order.
        const int remaining = int(sizeof(layout) / sizeof(layout[0])) - index;
        if (count < 6) end = index < count ? index : count;
        else if (end <= first) end = first + 1;
        else if (end > count - remaining) end = count - remaining;
        if (region == section.region) return {first, end - first};
        if (region == Region::Buttons && index == 4) return {0, end};
        first = end;
    }
    return {0, 0};
}

// Effects receive the same pointer and length as a whole-strip animation.
// Empty regions on short strips do not call the animation.
template<class Pixel, class Draw>
void draw(Pixel *pixels, int count, Region region, Draw render)
{
    const Range span = range(region, count);
    if (pixels && span.count) render(pixels + span.first, span.count);
}

template<class Pixel>
void overlay(Pixel *pixels, int count, uint8_t held)
{
    const Pixel colours[] = {Pixel(255,0,0), Pixel(255,255,0), Pixel(0,255,0), Pixel(0,0,255)};
    for (int i = 0; i < 4; ++i)
    {
        if (!(held & (1u << i))) continue;
        draw(pixels, count, static_cast<Region>(i), [&](Pixel *start, int size) {
            for (int k = 0; k < size; ++k) start[k] = colours[i];
        });
    }
}
}

