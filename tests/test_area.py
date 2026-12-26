import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

import cv2
import numpy as np

from analysis import area
from camera import capture
import mushroom_db

FULL = (0, 0, 1, 1)
RESULT = {"stage": "생육", "elapsed_ms": 1, "all_probs": {"발생": 1, "생육": 98, "수확": 1}}


def photo(radius=50):
    image = np.full((200, 400, 3), 60, np.uint8)
    cv2.circle(image, (100, 100), radius, (230, 235, 240), -1)
    return image


class AreaTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        for target, value in (("analysis.area.ROOT", self.root), ("camera.capture.ROOT", self.root),
                              ("mushroom_db.DB_PATH", self.root / "data/mushroom.db"),
                              ("config.AREA_ROI", FULL)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_area(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = area.main(list(args))
        return code, output.getvalue()

    def store(self, image, second=0, **patches):
        with patch("ai.predictor.predict", return_value=RESULT), \
                patch("ai.predictor.update_stage"), contextlib.redirect_stdout(io.StringIO()):
            capture.store(image, datetime(2027, 1, 5, 12, 0, second, tzinfo=mushroom_db.KST))

    def ratios(self):
        with mushroom_db.database() as db:
            return [row[0] for row in db.execute(
                "SELECT area_ratio FROM prediction_log ORDER BY image_id")]

    def test_circle_area_matches_geometry(self):
        self.assertAlmostEqual(area.measure(photo(), FULL)[0],
                               100 * np.pi * 50 ** 2 / (200 * 400), delta=1)
        self.assertAlmostEqual(area.measure(photo(), (0, 0, 0.5, 1))[0],
                               100 * np.pi * 50 ** 2 / (200 * 200), delta=1)
        self.assertEqual(area.measure(photo(), (0.5, 0, 0.5, 1))[0], 0)

    def test_noise_and_colored_objects_are_ignored(self):
        image = photo(0)
        image[::10, ::10] = 255
        image[50:100, 200:300] = (0, 0, 255)
        self.assertEqual(area.measure(image, FULL)[0], 0)

    def test_roi_validation(self):
        self.assertIsNotNone(area.measure(photo(), (0.1, 0.7, 0.9, 0.3)))
        with patch("config.AREA_ROI", None):
            self.assertIsNone(area.measure(photo()))
        for roi in ((0, 0, 1), (0, 0, 0, 1), (-0.1, 0, 1, 1), (0.5, 0, 0.6, 1),
                    (True, 0, 1, 1), (float("nan"), 0, 1, 1), "0011", (0, 0, 0.0001, 1)):
            with self.subTest(roi=roi), self.assertRaises(ValueError):
                area.measure(photo(), roi)

    def test_store_saves_area_and_isolates_failure(self):
        self.store(photo())
        self.store(np.zeros((200, 400, 3), np.uint8), 1)
        with patch("analysis.area.measure", side_effect=RuntimeError("실패")):
            self.store(photo(), 2)
        with patch("config.AREA_ROI", None):
            self.store(photo(), 3)
        first, *others = self.ratios()
        self.assertAlmostEqual(first, 9.8, delta=1)
        self.assertEqual(others, [None, None, None])

    def test_backfill_skips_unusable_photos(self):
        with patch("config.AREA_ROI", None):
            for second in range(3):
                self.store(photo(), second)
            self.assertEqual(self.run_area("backfill")[0], 1)
        folder = self.root / "data/images/2027-01-05"
        (folder / "120001.jpg").write_bytes(b"broken")
        area._write_image(self.root / "outside.jpg", photo())
        with mushroom_db.database() as db:
            db.execute("UPDATE image_log SET path='outside.jpg' WHERE id=3")
        code, output = self.run_area("backfill")
        self.assertEqual(code, 0)
        self.assertIn("계산 1장, 건너뜀 2장", output)
        self.assertEqual([value is None for value in self.ratios()], [False, True, True])
        self.assertIn("계산 0장", self.run_area("backfill")[1])
        self.assertIn("계산 1장", self.run_area("backfill", "--all")[1])

    def test_backfill_does_not_create_database(self):
        self.assertEqual(self.run_area("backfill")[0], 1)
        self.assertFalse(mushroom_db.DB_PATH.exists())

    def test_preview_keeps_originals(self):
        source = self.root / "사진.jpg"
        area._write_image(source, photo())
        original = source.read_bytes()
        out = self.root / "미리보기"
        self.assertIn("%", self.run_area("preview", str(source), "--out", str(out))[1])
        saved = (out / "사진.jpg").read_bytes()
        self.assertNotEqual(saved, original)
        for folder in (out, self.root):
            self.assertIn("건너뜀", self.run_area("preview", str(source), "--out", str(folder))[1])
        self.assertEqual((out / "사진.jpg").read_bytes(), saved)
        self.assertEqual(source.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
