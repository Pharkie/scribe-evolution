"""slicecheck's one-sided ledge rule (scb-gxj). Run: enclosure/py enclosure/test_slicecheck.py

Synthetic parts only: walls 4.0 tall with a slab from 4.0 to 5.0 sticking out
from them, so the slab's first layer is the one under test. The printed pieces
behind each case are named at it."""
import math
import unittest

import numpy as np

import slicecheck


def prism(pts, z0, z1):
    """The side walls of the polygon pts from z0 to z1: all a horizontal slice
    cuts, and their corners are all the vertices check_object needs."""
    tris = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        a0, b0, a1, b1 = (ax, ay, z0), (bx, by, z0), (ax, ay, z1), (bx, by, z1)
        tris += [(a0, b0, b1), (a0, b1, a1)]
    return np.array(tris, float)


def box(x0, x1, y0, y1, z0, z1):
    return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)


def turned(tris, deg):
    a = math.radians(deg)
    out = tris.copy()
    out[..., 0] = tris[..., 0] * math.cos(a) - tris[..., 1] * math.sin(a)
    out[..., 1] = tris[..., 0] * math.sin(a) + tris[..., 1] * math.cos(a)
    return out


def arc(r0, r1, deg, n=48):
    """An annular sector, deg either side of +x."""
    t = [math.radians(deg * (2 * i / n - 1)) for i in range(n + 1)]
    return ([(r1 * math.cos(a), r1 * math.sin(a)) for a in t]
            + [(r0 * math.cos(a), r0 * math.sin(a)) for a in reversed(t)])


def kinds(meshes):
    return [f["kind"] for f in slicecheck.check_object(meshes)]


class LedgeTests(unittest.TestCase):
    def ledge(self, reach, length=10.0):
        return [box(0, 3, 0, length, 0, 5), box(3, 3 + reach, 0, length, 4, 5)]

    def test_one_sided_2_6(self):
        # scb-bni.2: a 2.6 ledge printed onto nothing
        found = slicecheck.check_object(self.ledge(2.6))
        self.assertEqual([f["kind"] for f in found], ["one-sided ledge"])
        self.assertAlmostEqual(found[0]["reach"], 2.6, delta=0.1)

    def test_one_sided_at_an_angle(self):
        for deg in (17, 45):
            self.assertEqual(kinds([turned(m, deg) for m in self.ledge(2.6)]), ["one-sided ledge"], deg)

    def test_one_sided_on_a_curve(self):
        # the LED shelf follows the wall, so a chord of it ends on the wall both ways
        wall = prism(arc(30, 33, 40), 0, 5)
        self.assertEqual(kinds([wall, prism(arc(27.4, 30, 40), 4, 5)]), ["one-sided ledge"])

    def test_bridge_of_the_same_size(self):
        # 2.6 x 10, held at both its short ends, and at both its long sides
        ends = [box(0, 2.6, -3, 0, 0, 5), box(0, 2.6, 10, 13, 0, 5), box(0, 2.6, 0, 10, 4, 5)]
        sides = [box(-3, 0, 0, 10, 0, 5), box(2.6, 5.6, 0, 10, 0, 5), box(0, 2.6, 0, 10, 4, 5)]
        for bridge in (ends, sides):
            for deg in (0, 3, 45):
                self.assertEqual(kinds([turned(m, deg) for m in bridge]), [], deg)

    def test_bridge_beside_a_wall_across_a_gap(self):
        # head_body z 67.6: a wall nearer than the bridge's ends, across air,
        # is not what a pixel is held by
        walls = [box(-3, 0, -3, 8, 0, 5), box(16, 19, -3, 8, 0, 5), box(0, 16, -3, -1, 0, 5)]
        self.assertEqual(kinds(walls + [box(0, 16, 4, 8, 4, 5)]), [])

    def test_held_on_three_sides(self):
        walls = [box(0, 3, 0, 9, 0, 5), box(8, 11, 0, 9, 0, 5), box(3, 8, 6, 9, 0, 5)]
        self.assertEqual(kinds(walls + [box(3, 8, 0, 6, 4, 5)]), [])

    def test_known_good_joint2_head(self):
        # test_joint2_head, printed and passed on Test prints 10: 16 mm2 reaching 1.7
        self.assertEqual(kinds(self.ledge(1.7, 9.4)), [])

    def test_known_good_rocker_corner(self):
        # the rocker panel's 1.5 mm2 corner at z 3.4 (Test prints 3): a one-line
        # tip reaching 2.7 from the wall
        self.assertEqual(kinds([box(0, 3, 0, 10, 0, 5), box(3, 5.7, 4, 4.55, 4, 5)]), [])


if __name__ == "__main__":
    unittest.main()
