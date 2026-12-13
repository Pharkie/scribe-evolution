// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include <stdint.h>
#include <string.h>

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
// The owner can override the scaled estimate on the LEDs page.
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

// A map uses exclusive ends in physical order, e.g. B10,A25,D40,C53,S72,H160.
// Each button occurs once, followed by stem and head. A single NVS value
// keeps all boundaries together. Only automatic maps may have empty spans.
struct Map
{
    Range parts[6]{};
    int count = 0;

    Range get(Region region) const
    {
        if (region == Region::All) return {0,count};
        if (region == Region::Buttons) return {0,parts[4].first};
        return parts[static_cast<unsigned>(region)];
    }

    bool parse(const char *text, int pixels)
    {
        if (!text || pixels < 1 || pixels > 300) return false;
        Map result;
        result.count = pixels;
        if (strcmp(text, "auto") == 0)
        {
            for (int i=0; i<6; ++i) result.parts[i] = range(static_cast<Region>(i),pixels);
        }
        else
        {
            int first = 0;
            constexpr char names[] = "ABCDSH";
            for (int i=0; i<6; ++i)
            {
                if (!*text) return false;
                const char *key = strchr(names,*text++);
                if (!key) return false;
                int index = key-names;
                if ((i<4 ? index>=4 : index!=i) || result.parts[index].count) return false;
                if (*text<'1' || *text>'9') return false;
                int end = 0;
                while (*text>='0' && *text<='9')
                {
                    end = end*10 + (*text++ - '0');
                    if (end > pixels) return false;
                }
                if (end <= first || (i<5 ? *text++ != ',' : *text != 0)) return false;
                result.parts[index] = {first,end-first};
                first = end;
            }
            if (first != pixels) return false;
        }
        *this = result;
        return true;
    }
};

// Effects receive the same pointer and length as a whole-strip animation.
// Empty regions on short strips do not call the animation.
template<class Pixel, class Draw>
void draw(Pixel *pixels, int count, Region region, Draw render, const Map *map = nullptr)
{
    const Range span = map ? map->get(region) : range(region, count);
    if (pixels && span.count) render(pixels + span.first, span.count);
}

constexpr uint32_t palette[] = {0xff2080, 0x00e5c6, 0x8020ff, 0xffab80};

template<class Pixel>
Pixel buttonColour(int i)
{
    const uint32_t c = palette[i];
    return Pixel(c >> 16, (c >> 8) & 255, c & 255);
}

template<class Pixel>
void overlay(Pixel *pixels, int count, uint8_t held, const Map *map = nullptr)
{
    for (int i = 0; i < 4; ++i)
    {
        if (!(held & (1u << i))) continue;
        draw(pixels, count, static_cast<Region>(i), [&](Pixel *start, int size) {
            for (int k = 0; k < size; ++k) start[k] = buttonColour<Pixel>(i);
        }, map);
    }
}
}
