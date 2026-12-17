// SPDX-License-Identifier: CC-BY-NC-SA-4.0
#pragma once
#include "LedRegions.h"

namespace LedFeedback
{
using LedRegions::Map;
using LedRegions::Region;
enum class State : uint8_t { Idle, Printing, Paper, Fault, Waiting };

inline bool welcomeOnRecovery(State previous, State current)
{
    return previous == State::Waiting && (current == State::Idle || current == State::Printing);
}

struct Animation
{
    uint8_t held = 0;
    int travelling = -1;
    uint32_t launched = 0;
    State state = State::Idle;
    uint32_t since = 0;
    bool preview = false;
    Map draft{};
    static constexpr uint32_t journeyMs = 1100;

    void cancelPreview()
    {
        if (!preview) return;
        preview = false;
        travelling = -1;
        state = State::Idle;
    }

    void startPreview(const Map &map, int key, State signal, uint32_t now)
    {
        preview = true;
        draft = map;
        travelling = key;
        state = signal;
        since = launched = now;
    }

    // Called under the output lock. Only a rising edge launches a trail.
    bool tick(uint32_t now, uint8_t buttons, State live)
    {
        const bool changed = buttons != held || state != live || travelling >= 0 || preview;
        const uint8_t pressed = buttons & ~held;
        held = buttons;
        if (preview && (buttons || live != State::Idle ||
                        now - since >= (travelling >= 0 ? journeyMs : 3200u)))
            cancelPreview();
        if (!preview)
        {
            if (state != live) { state = live; since = now; }
            if (live == State::Fault || live == State::Paper) travelling = -1;
            else for (int i = 0; i < 4; ++i)
                if (pressed & (1u << i)) { travelling = i; launched = now; }
        }
        if (travelling >= 0 && now - launched >= journeyMs) travelling = -1;
        return changed || state != State::Idle;
    }

    // Smoothstep on a triangle wave. Keep a low glow between peaks.
    static int pulse(uint32_t elapsed, int period)
    {
        const int phase = (elapsed % period) * 510 / period;
        const int t = phase > 255 ? 510 - phase : phase;
        return 24 + (t * t * (765 - 2 * t) / 65025) * 176 / 255;
    }

    template<class Pixel>
    void render(Pixel *frame, const Map &saved, uint32_t now) const
    {
        const Map &map = preview ? draft : saved;
        const auto head = map.get(Region::Head);
        const auto stem = map.get(Region::Stem);
        if (state == State::Fault)
        {
            const Pixel red(pulse(now - since, 2200), 0, 0);
            for (int i = 0; i < map.count; ++i) frame[i] = red;
            return;
        }
        LedRegions::overlay(frame, map.count, held, &map);
        if (state != State::Idle)
        {
            const bool paper = state == State::Paper;
            const int v = pulse(now - since, paper ? 2000 : 1350);
            const Pixel colour = state == State::Waiting ? Pixel(0, v / 8, v / 3)
                                 : paper ? Pixel(v, v * 2 / 5, 0) : Pixel(0, v, 0);
            for (int i = 0; i < head.count; ++i) frame[head.first + i] = colour;
        }
        if (travelling < 0) return;
        const uint32_t age = now - launched;
        if (age >= journeyMs) return;
        const auto colour = LedRegions::buttonColour<Pixel>(travelling);
        if (age < 180)
            LedRegions::overlay(frame, map.count, 1u << travelling, &map);
        // A bright leading edge runs up the stem with a soft, 300 ms tail.
        for (int i = 0; i < stem.count; ++i)
        {
            const int lag = int(age) - 100 - 640 * i / (stem.count > 1 ? stem.count - 1 : 1);
            if (lag >= 0 && lag < 300)
                frame[stem.first + i] = fade(colour, 300 - lag, 300);
        }
        if (state == State::Idle && age >= 740)
        {
            const int t = age - 740;
            const Pixel glow = t < 80 ? fade(colour, t, 80) : fade(colour, 360 - t, 280);
            for (int i = 0; i < head.count; ++i) frame[head.first + i] = glow;
        }
    }

    template<class Pixel>
    static Pixel fade(const Pixel &c, int value, int scale)
    {
        return Pixel(c.r * value / scale, c.g * value / scale, c.b * value / scale);
    }
};
}
