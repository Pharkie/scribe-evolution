"""Check RevA button numbering and the default strip order without hardware.

Run enclosure/py enclosure/check_buttons.py after changing key placement,
board pins, switch wiring or the LED layout.
"""
from itertools import groupby
import math
import re

import model as m


def check():
    src = m.HERE.parent / "src"
    board = (src / "config/boards/esp32s3_custom_pcb.h").read_text()
    pins = re.search(r"BOARD_BUTTON_PINS\[4\]\s*=\s*\{([^}]+)\}", board)
    assert pins and [int(p) for p in pins[1].split(",")] == [8, 7, 6, 5]
    # Looking at the paper slot, +X is on the left and +Y is near the user.
    expected = [("J6", 1, 1), ("J5", 1, -1), ("J4", -1, -1), ("J3", -1, 1)]
    leads = m.base_lead_paths()
    for k, (ref, sx, sy) in enumerate(expected):
        assert m.KEY_PLUG[k] == ref and m.PLUGS[ref][2] == f"key {k + 1}'s switch"
        for x, y, _ in m.key_pins(k):
            assert x * sx > 0 and y * sy > 0, ref
        assert max(leads[ref][-1]) < 61, f"{ref} routed across the base"
        motion = m.key_press_motion(k)
        assert motion["nodes"][0] == f"Key cap {k + 1}"
        x, y, _ = motion["followers"][0]["at"]
        assert x * sx > 0 and y * sy > 0, ref

    def sector(led):
        _, x, y, *_ = led
        angle = (math.degrees(math.atan2(y, x)) - m.P.SPLIT_TURN) % 360
        return 1 + (-int(angle // 90)) % 4

    ring = [(key, len(list(group))) for key, group in groupby(m.led_positions(), sector)]
    firmware = (src / "leds/LedRegions.h").read_text()
    layout = re.findall(r"\{Region::Button(\d),\s*(\d+)\}", firmware)
    assert ring == [(int(k), int(n)) for k, n in layout], ring
    print("RevA keys 1–4 match the switch leads, motion pivots and board pins.")
    print("LED groups from USB-C (button, pixels)", ring)


if __name__ == "__main__":
    check()
