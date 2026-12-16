import random
import unittest

import cairo

from klementine_buddy import face
from klementine_buddy.motion import MOODS, THOUGHTS, Motion

COLOURS = {"body": "#ff8432", "ink": "#24231d"}


def painted(draw, size=400):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    draw(cairo.Context(surface))
    surface.flush()
    data = bytes(surface.get_data())
    return [(i // 4 % size, i // 4 // size) for i in range(3, len(data), 4) if data[i] > 128]


class Look(unittest.TestCase):
    def test_every_shape_covers_the_same_area(self):
        for name, shape in face.SHAPES.items():
            ring = shape.outline
            area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2
            self.assertAlmostEqual(area / (3.14159 * face.RADIUS ** 2), 1, 2, name)

    def test_every_face_stands_on_the_ground_inside_its_box(self):
        for name in face.FACES:
            f = {**face.face(name), "tilt": 0}
            spots = painted(lambda ctx: face.draw(ctx, COLOURS, f, face.shape_of(name)))
            self.assertAlmostEqual(max(y for _, y in spots), face.GROUND, delta=2, msg=name)
            self.assertGreater(min(y for _, y in spots), 0, name)
            self.assertTrue(0 < min(x for x, _ in spots) and max(x for x, _ in spots) < 399, name)

    def test_there_is_a_face_for_every_mood_and_a_shape_for_every_face(self):
        self.assertLessEqual(set(MOODS.values()), set(face.FACES))
        self.assertLessEqual({f["shape"] for f in face.FACES.values()} | set(THOUGHTS), set(face.SHAPES))
        for name, values in face.FACES.items():
            self.assertLessEqual(set(values) - {"shape"}, set(face.REST), name)


class Move(unittest.TestCase):
    def her(self):
        her = Motion(100, COLOURS, random.Random(1))
        her.place(500, 500)
        return her

    def run_for(self, her, seconds):
        for _ in range(round(seconds * 60)):
            her.step(1 / 60)

    def test_hops_where_she_is_sent_and_lands(self):
        her = self.her()
        her.hop(1000)
        heights = []
        for _ in range(60 * 4):
            her.step(1 / 60)
            heights.append(her.lift)
        self.assertEqual((her.x, her.y, her.lift, her.hopping), (1000, 500, 0, False))
        self.assertGreater(max(heights), 15)

    def test_calm_means_no_hop_and_nothing_flies(self):
        her = self.her()
        her.calm = True
        her.hop(700)
        her.burst("heart")
        self.assertEqual((her.x, her.hopping, her._particles), (700, False, []))

    def test_settles_so_that_she_costs_nothing(self):
        her = self.her()
        her.show("love", 0.5)
        self.run_for(her, 0.2)
        self.assertTrue(her.lively)
        her._next_bounce = her._next_glance = her._next_blink = 1e9
        self.run_for(her, 4)
        self.assertFalse(her.lively)
        self.assertIs(her.shape, face.SHAPES["circle"])

    def test_takes_other_shapes_while_she_thinks(self):
        her = self.her()
        her.set_mood("thinking")
        seen = set()
        for _ in range(60 * 6):
            her.step(1 / 60)
            seen.add(id(her.settled))
        self.assertEqual(seen, {id(face.SHAPES[name]) for name in THOUGHTS})
        her.set_mood("resting")
        self.run_for(her, 3)
        self.assertIs(her.settled, face.SHAPES["circle"])
        self.assertAlmostEqual(her.turn.value, 0, 1)

    def test_can_be_drawn_in_the_moment_she_appears(self):
        her = self.her()
        her.appear()
        self.assertEqual(painted(her.draw), [])

    def test_a_long_pause_does_not_throw_her(self):
        her = self.her()
        her.bounce()
        her.step(3600)
        self.assertLess(her.time, 1)

    def test_the_slices_cover_her_body(self):
        her = self.her()
        slices = her.slices()
        self.assertAlmostEqual(min(top for _, top, _, _ in slices), -100, delta=2)
        self.assertAlmostEqual(max(wide for _, _, wide, _ in slices), 100, delta=2)


if __name__ == "__main__":
    unittest.main()
