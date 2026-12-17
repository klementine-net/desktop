import random
import unittest

import cairo

from klementine_desktop import face
from klementine_desktop.motion import MOODS, THOUGHTS, Motion
from klementine_desktop.moves import BODY, MOVES, Move, arc, ease, wave
from klementine_desktop.worn import Worn, seat

COLOURS = {"body": "#ff8432", "ink": "#24231d"}


def painted(draw, size=400):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    draw(cairo.Context(surface))
    surface.flush()
    data = bytes(surface.get_data())
    return [(i // 4 % size, i // 4 // size) for i in range(3, len(data), 4) if data[i] > 128]


class Looking(unittest.TestCase):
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


class Eyes(unittest.TestCase):
    #: One eye of the Klementine app at rest, as its `eyePath` writes it: "M -3.24 -22 L 3.24 -22 Q 18.36 -22 ..."
    APP = [(-3.24, -22), (3.24, -22), [(18.36, -22), (18.36, -6.88)], (18.36, 15.2), [(18.36, 22), (11.56, 14.03)],
           [(0, 3.57), (-11.56, 14.03)], [(-18.36, 22), (-18.36, 15.2)], (-18.36, -6.88), [(-18.36, -22), (-3.24, -22)]]

    def eye(self, side=1, blink=0.0, **channels):
        def draw(ctx):
            ctx.translate(200, 200)
            face._eye(ctx, {**face.REST, **channels}, side, blink)
        return set(painted(draw))

    def test_are_those_of_the_app(self):
        def app(ctx):
            ctx.translate(200, 200)
            ctx.scale(1.12, 1.12)
            at = self.APP[0]
            for step in self.APP:
                if isinstance(step, list):
                    face._curve(ctx, at, *step)
                else:
                    ctx.line_to(*step)
                at = step[-1] if isinstance(step, list) else step
            ctx.fill()
        theirs, hers = set(painted(app)), self.eye()
        self.assertLess(len(theirs ^ hers), 0.03 * len(theirs))

    def test_something_of_them_is_always_there_and_never_far_away(self):
        chance = random.Random(4)
        for _ in range(400):
            channels = {"eye_open": chance.uniform(0, 1.4), "eye_size": chance.uniform(0.8, 1.2), "smile": chance.uniform(-1, 1),
                        "slant": chance.uniform(-1, 1), "brow": chance.uniform(-1, 1), "arch": chance.choice((0, chance.uniform(-1.1, 1.1))),
                        "wink": chance.choice((0, chance.uniform(0, 1.1)))}
            spots = self.eye(chance.choice((-1, 1)), chance.choice((0, 1, chance.random())), **channels)
            self.assertGreater(len(spots), 80, channels)
            self.assertTrue(all(abs(x - 200) < 34 and abs(y - 200) < 50 for x, y in spots), channels)

    def test_shut_is_a_line_also_when_she_smiles(self):
        for channels in ({"eye_open": 0.06}, {"blink": 1}, {"eye_open": 1.3, "blink": 1}):
            rows = {y for _, y in self.eye(**channels)}
            self.assertLessEqual(len(rows), 7, channels)


class Moving(unittest.TestCase):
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

    def hops(self, her, seconds=3.0):
        """Every sixtieth of a second: how high her feet are, and how tall she is."""
        her._next_blink = 1e9
        out = [(her.y - her.lift, her.squash.value)]
        for _ in range(round(seconds * 60)):
            her.step(1 / 60)
            out.append((her.y - her.lift, her.squash.value))
        return out

    def test_looks_at_a_pointer_that_comes_near_and_not_in_her_sleep(self):
        for mood, place, looking in (("resting", (200, 500 - 50), (-1, 0)), ("resting", (500, 200), (0, -1)), ("resting", (50, 450), (0, 0)),
                                     ("asleep", (200, 450), (0, 0))):
            her = self.her()
            her.set_mood(mood)
            her.notice(*place)
            self.assertEqual(tuple(round(way) for way in her.looking_at), looking, (mood, place))

    def test_does_not_glance_away_from_what_she_looks_at(self):
        her = self.her()
        her._next_glance = 0
        her.look(-1, 0, 5)
        for _ in range(30):
            her.step(1 / 60)
            self.assertEqual(her.looking_at, (-1, 0))
        her = self.her()
        her._next_glance = 0
        her.step(1 / 60)
        self.assertNotEqual(her.looking_at, (0, 0), "with nothing to look at she glances around")

    def test_gives_way_softly_and_more_the_deeper_she_falls(self):
        flattest = []
        for height in (10, 40, 70):
            her = self.her()
            her.leap(her.x + 60, her.y, height)
            way = self.hops(her)
            self.assertLess(max(abs(b[1] - a[1]) for a, b in zip(way, way[1:])), 0.13)  # no frame in which she snaps
            landed = max(i for i, (feet, _) in enumerate(way) if feet < her.y - 0.01)
            flattest.append(min(tall for _, tall in way[landed:]))
            self.assertAlmostEqual(min(feet for feet, _ in way), her.y - height, delta=1)
            self.assertEqual((her._along, her._soft), (0, False))
            self.assertAlmostEqual(her.squash.value, 1, places=1)
        self.assertGreater(flattest[0], flattest[1])
        self.assertGreater(flattest[1], flattest[2])

    def test_a_hop_up_never_goes_under_the_way_there(self):
        her = self.her()
        her.leap(her.x + 300, her.y - 120, 50)
        top = her.y - 170
        self.assertAlmostEqual(min(feet for feet, _ in self.hops(her)), top, delta=1)
        self.assertEqual(her.lift, 0)

    def test_bounces_on_out_of_a_landing(self):
        her = self.her()
        her.leap(her.x + 60, her.y, 60)
        her.leap(her.x + 120, her.y, 60)
        feet = [feet for feet, _ in self.hops(her)]
        ground = [i for i, y in enumerate(feet) if y == her.y]
        between = [i for i in ground if min(feet[:i + 1]) < her.y and min(feet[i:]) < her.y]
        self.assertTrue(5 <= len(between) <= 16, len(between))  # down and up again, without a pause

    def test_many_bounces_come_to_an_end(self):
        her = self.her()
        her.bounce(1000)
        self.run_for(her, 4)
        self.assertEqual((her.hopping, her.lift), (False, 0))

    def test_a_hop_in_a_move_ends_where_the_next_begins(self):
        from klementine_desktop.moves import Pose
        def at(t, height=34, room=200):
            pose = Pose({}, 0, 0, room)
            pose.hop(t, height)
            return pose.lift, pose.squash
        self.assertEqual(at(0), at(1))
        self.assertAlmostEqual(at(0.5)[0], 34)
        for t in (0, 0.17, 0.83, 1):
            for one, other in zip(at(t - 1e-6), at(t + 1e-6)):
                self.assertAlmostEqual(one, other, places=2)
        self.assertAlmostEqual(at(-1)[1], 1)
        self.assertAlmostEqual(at(3)[1], 1, places=3)
        self.assertAlmostEqual(at(0.5, 120, 10)[0], 10)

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

    def test_the_slices_go_where_a_move_takes_her(self):
        her = self.her()
        her.move("rock")
        self.run_for(her, 0.3)
        left = min(left for left, _, _, _ in her.slices())
        self.assertAlmostEqual(left, -50 + her.aside, delta=2)
        self.assertGreater(abs(her.aside), 8)

    def test_every_move_ends_where_it_began(self):
        for name, move in MOVES.items():
            her = self.her()
            her._next_bounce = her._next_glance = her._next_blink = 1e9
            her.move(name)
            moved = False
            for _ in range(round((move.seconds + 3) * 60)):
                her.step(1 / 60)
                moved = moved or her._unsettled
            self.assertTrue(moved, name)
            self.assertFalse(her.lively, name)
            self.assertEqual(her._body, {key: rest for key, (rest, _, _) in BODY.items()}, name)
            self.assertEqual((her.x, her.y), (500, 500), name)

    def test_no_move_jumps(self):
        for name, move in MOVES.items():
            her = self.her()
            her.move(name)
            before = dict(her._body)
            for _ in range(round((move.seconds + 1) * 60)):
                her.step(1 / 60)
                for key, most in (("x", 26), ("lift", 26), ("lean", 11), ("squash", 0.12), ("size", 0.06)):
                    self.assertLess(abs(her._body[key] - before[key]), most, f"{name}: {key}")
                before = dict(her._body)

    def test_another_mood_ends_a_move_and_a_turn_is_not_undone(self):
        her = self.her()
        her.move("cheer")
        self.run_for(her, 0.8)
        self.assertGreater(her._body["spin"], 180)
        her.set_mood("thinking")
        self.assertFalse(her.performing)
        self.assertLess(abs(her._body["spin"]), 180)
        self.run_for(her, 1)
        self.assertEqual(her._body["spin"], 0)

    def test_low_under_her_bubble(self):
        her = self.her()
        her.ceiling = True
        her.move("cheer")
        for _ in range(70):
            her.step(1 / 60)
            self.assertLessEqual(her._raise, 10)

    def test_rolls_far_and_hops_near(self):
        her = self.her()
        her.roll(900)
        self.assertTrue(her.hopping)
        turned = []
        for _ in range(60 * 4):
            her.step(1 / 60)
            turned.append(her._spin)
        self.assertEqual((her.x, her.hopping, her._spin), (900, False, 0))
        self.assertGreater(max(turned), 300)
        her.roll(950)
        self.assertIsNone(her._roll)
        self.assertTrue(her.hopping)

    def test_she_stays_on_the_ground_however_she_is_turned(self):
        for name in ("square", "triangle", "heart"):
            for spin in (0, 30, 45, 110, 200):
                shape, her = face.SHAPES[name], self.her()
                spots = painted(lambda ctx: face.draw(ctx, COLOURS, face.face("happy"), shape, spin=spin, low=her._low(shape, spin)))
                self.assertAlmostEqual(max(y for _, y in spots), face.GROUND, delta=2, msg=f"{name} {spin}")


class Wearing(unittest.TestCase):
    def test_it_rests_on_every_shape(self):
        for name, shape in face.SHAPES.items():
            for tilt in (0, 12):
                x, y, angle = seat(shape, 96, tilt)
                self.assertLess(abs(angle), 36, name)
                inside = [py for px, py in shape.outline if abs(px - x) < 48 and py < shape.eyes]
                self.assertLess(abs(min(inside) - y), 60, name)  # neither in the air nor deep inside

    def test_it_flies_up_when_she_comes_down_and_lands_again(self):
        hat, circle = Worn(lambda ctx: None, 96, 120, 0), face.SHAPES["circle"]
        hat.step(1 / 60, circle, 0, 0)
        self.assertEqual(hat.air, 0)
        for _ in range(8):
            hat.step(1 / 60, circle, 1500, 0)
        self.assertGreater(hat.air, 8)
        for _ in range(90):
            hat.step(1 / 60, circle, 0, 0)
        self.assertFalse(hat.moving)

    def test_what_sticks_out_does_not_go_through_the_ground(self):
        circle = face.SHAPES["circle"]
        for reach in (0, 190):
            roof = Worn(lambda ctx: None, 96, 120, 0, reach)
            roof.step(1 / 60, circle, 0, 0)
            self.assertAlmostEqual(max(x for x, _ in roof.corners()), max(48, reach), delta=3)


class Time(unittest.TestCase):
    def test_what_happens_once_happens_once_also_at_the_ends(self):
        for frames in (7, 60, 144):
            her, seen = Motion(100, COLOURS, random.Random(1)), []

            def move(me, t):
                seen.extend(when for when in (0, 0.5, 0.99, 1) if me.passes(when))
            MOVES["test"] = Move(move, 0.7)
            self.addCleanup(MOVES.pop, "test", None)
            her.move("test")
            for _ in range(frames * 2):
                her.step(1 / frames)
            self.assertEqual(seen, [0, 0.5, 0.99, 1], frames)

    def test_the_shapes_of_time(self):
        self.assertEqual([ease(t, 0.2, 0.4) for t in (0, 0.2, 0.4, 1)], [0, 0, 1, 1])
        self.assertEqual([arc(t, 0.2, 0.6) for t in (0.1, 0.4, 0.7)], [0, 1, 0])
        self.assertAlmostEqual(wave(0), 0)
        self.assertAlmostEqual(wave(1, 3), 0)


class Words(unittest.TestCase):
    def test_what_a_model_writes_becomes_markup(self):
        from klementine_desktop.window import is_markup, markup
        for text, made in {
            "**Big** & <small>": "<b>Big</b> &amp; &lt;small&gt;",
            "- `a*b*`": "• <tt>a*b*</tt>",
            "[Read on](https://x.org/a?b=1&c=2)": '<a href="https://x.org/a?b=1&amp;c=2">Read on</a>',
            "[no](javascript:alert)": "[no](javascript:alert)",
        }.items():
            self.assertEqual(markup(text), made)
            self.assertTrue(is_markup(made), made)
        self.assertFalse(is_markup("<b>open"))

    def test_the_bubble_grows_with_the_persons_text_and_not_out_of_the_screen(self):
        from klementine_desktop import window
        self.addCleanup(window._room)
        for text, screen, size in ((1, 1000, (344, 470)), (0.8, 1000, (344, 470)), (1.5, 1000, (516, 705)),
                                   (1.5, 700, (516, 552)), (1.5, 400, (516, 470)), (4, 2000, (688, 940))):
            window._room(text, screen)
            self.assertEqual((window.WIDTH, window.HEIGHT), size, (text, screen))
            self.assertLess(window.INSIDE, window.WIDTH)


if __name__ == "__main__":
    unittest.main()
