"""天空島 by day from a small boat (player, 2026-12-30 「天空岛的白天有很多鱼钓不上」).

Live 2K 繁中, 紅鶴游泳圈: right of the bar (x 1250-1275) is white cloud / pale
float, a wider white run than the star cursor.  It was taken for the cursor
and thrown out for lying past the bar, so 322 of 365 looks read no bar (8
casts, 1 fish).  Crops x700-1290 y905-980.
"""

import unittest
from pathlib import Path

import cv2
import numpy as np

from src.tasks.fishing.bar import read_bar

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fishing" / "skyday"
# file: cursor, blue zones, yellow zone (read by eye from the pictures)
LOOKS = {
    "f01_000_16.png": (777, [(920, 1081)], (1148, 1179)),
    "f02_002_53.png": (848, [(997, 1121)], (968, 996)),
    "f04_007_00.png": (1132, [(1106, 1147)], (933, 966)),
    "f05_004_05.png": (862, [(925, 949), (982, 1064)], (950, 980)),
    "f08_001_81.png": (1216, [(1122, 1132)], (1056, 1092)),
    "f08_004_47.png": (1069, [(1025, 1089)], (963, 1000)),
    "f08_004_78.png": (1146, [(1039, 1075)], (963, 1000)),
}


def frame(name, scale=1.0):
    full = np.zeros((1080, 1920, 3), np.uint8)
    crop = cv2.imread(str(FIXTURES / name))
    full[905 : 905 + crop.shape[0], 700 : 700 + crop.shape[1]] = crop
    if scale != 1.0:
        full = cv2.resize(full, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    return full


class SkyIslandByDayTest(unittest.TestCase):
    def test_the_bar_is_read_with_white_right_of_it(self):
        for name, (cursor, blue, yellow) in LOOKS.items():
            for scale in (1.0, 2 / 3, 4 / 3, 2.0):
                with self.subTest(name=name, scale=scale):
                    reading = read_bar(frame(name, scale))
                    self.assertTrue(reading.valid, reading.line())
                    self.assertAlmostEqual(reading.cursor, cursor, delta=3)
                    self.assertFalse(reading.red)
                    self.assertEqual(len(reading.blue), len(blue), reading.line())
                    for zone, (a, b) in zip(reading.blue, blue):
                        self.assertAlmostEqual(zone.start, a, delta=4)
                        self.assertAlmostEqual(zone.end, b, delta=4)
                    self.assertEqual(len(reading.yellow), 1, reading.line())
                    self.assertAlmostEqual(reading.yellow[0].start, yellow[0], delta=4)
                    self.assertAlmostEqual(reading.yellow[0].end, yellow[1], delta=4)

    def test_pink_float_under_the_bar_is_not_a_mouth(self):
        # 976-1001 / 966-998 were read as 别按 over the yellow.
        for name in ("f08_004_47.png", "f08_004_78.png"):
            with self.subTest(name=name):
                reading = read_bar(frame(name))
                self.assertFalse([z for z in reading.hazards if z.end > 790 and z.start < 1240], reading.line())
                self.assertFalse(reading.mouths)

    def test_red_rim_on_the_pale_float_does_not_cover_the_bar(self):
        # 芙拉薇亞 (大嘴 + 龍捲風, red rim): the rim on the pink float under the
        # bar read as 别按 over most of it, and the zones were gone.
        for name, cursor, blue, yellow in (
            ("boss_004_39.png", 1220, None, (1100, 1132)),
            ("boss_005_64.png", 1152, (1034, 1055), None),
            ("boss_006_58.png", 980, (880, 939), (1084, 1113)),
        ):
            with self.subTest(name=name):
                reading = read_bar(frame(name))
                self.assertAlmostEqual(reading.cursor, cursor, delta=4)
                self.assertEqual(len(reading.mouths), 1, reading.line())
                self.assertLess(reading.mouths[0].end, 885)
                self.assertFalse([z for z in reading.hazards if z.start > 890], reading.line())
                for want, zones in ((blue, reading.blue), (yellow, reading.yellow)):
                    if want:
                        self.assertTrue(any(abs(z.start - want[0]) <= 4 and abs(z.end - want[1]) <= 4 for z in zones), reading.line())

    def test_white_past_the_end_alone_is_no_cursor(self):
        picture = frame("f01_000_16.png")
        picture[905:980, 770:784] = picture[905:980, 790:804]  # the star painted over
        reading = read_bar(picture)
        self.assertIsNone(reading.cursor)
        self.assertFalse(reading.valid)


if __name__ == "__main__":
    unittest.main()
