from datetime import date, datetime, timedelta
import sqlite3
import tempfile
import unittest

from analysis.growth import daily_areas, load_areas, points
from api_data import growth
from mushroom_db import KST, database


class GrowthTest(unittest.TestCase):
    def test_daily_median_and_six_photo_threshold(self):
        day = date(2026, 1, 1)
        rows = [(f"2026-01-01T12:{index:02d}:00+09:00", value)
                for index, value in enumerate([1, 2, 3, 4, 5])]
        self.assertEqual(daily_areas(rows, day), [(day, None)])
        rows.append(("2026-01-01T12:05:00+09:00", 6))
        self.assertEqual(daily_areas(rows, day), [(day, 3.5)])
        rows = [("2026-01-01T12:00:00+09:00", value) for value in [1, 2, 3, 4, 5, 6, 7]]
        self.assertEqual(daily_areas(rows, day), [(day, 4)])

    def test_missing_days_and_valid_last_day(self):
        start = date(2026, 1, 1)
        rows = [("2026-01-01T23:59:00+09:00", 1)] * 6
        rows += [("2026-01-03T00:01:00+09:00", 3)] * 6
        self.assertEqual(daily_areas(rows, start), [
            (start, 1), (start + timedelta(days=1), None),
            (start + timedelta(days=2), 3)])
        self.assertEqual(daily_areas([], start), [])

    def test_three_day_average_and_growth(self):
        start = date(2026, 1, 1)
        areas = [(start, 1), (start + timedelta(days=1), 2),
                 (start + timedelta(days=2), 6), (start + timedelta(days=3), None),
                 (start + timedelta(days=4), 9)]
        self.assertEqual(points(areas), [
            {"date": "2026-01-01", "area_ratio": 1, "growth_rate": None},
            {"date": "2026-01-02", "area_ratio": 1.5, "growth_rate": 0.5},
            {"date": "2026-01-03", "area_ratio": 3, "growth_rate": 1.5},
            {"date": "2026-01-04", "area_ratio": None, "growth_rate": None},
            {"date": "2026-01-05", "area_ratio": 7.5, "growth_rate": None},
        ])

    def test_load_areas_filters_batch_dark_and_future(self):
        with tempfile.TemporaryDirectory() as temp:
            path = f"{temp}/test.db"
            with database(path) as db:
                db.execute("INSERT INTO batch(name, started_at) VALUES (?, ?)",
                           ("active", "2026-01-01T00:00:00+09:00"))
                db.execute("INSERT INTO batch(name, started_at) VALUES (?, ?)",
                           ("other", "2026-01-01T00:00:00+09:00"))
                image_rows = [
                    (1, "2026-01-01T23:59:59+09:00", 0, "a"),
                    (1, "2026-01-02T00:00:00+09:00", 1, "b"),
                    (2, "2026-01-01T12:00:00+09:00", 0, "c"),
                    (1, "2026-01-03T00:00:00+09:00", 0, "d"),
                ]
                for batch_id, ts, dark, name in image_rows:
                    image_id = db.execute(
                        "INSERT INTO image_log(batch_id, ts, path, is_dark) VALUES (?, ?, ?, ?)",
                        (batch_id, ts, name, dark)).lastrowid
                    db.execute("""INSERT INTO prediction_log(image_id, model, stage, area_ratio)
                                  VALUES (?, 'test', 'grow', ?)""", (image_id, 2.0))
                start = datetime(2026, 1, 1, tzinfo=KST)
                until = datetime(2026, 1, 2, tzinfo=KST)
                self.assertEqual(load_areas(db, 1, start, until), [
                    ("2026-01-01T23:59:59+09:00", 2.0)])

    def test_growth_api_payload(self):
        with tempfile.TemporaryDirectory() as temp:
            with database(f"{temp}/api.db") as db:
                db.execute("INSERT INTO batch(name, started_at) VALUES (?, ?)",
                           ("active", "2026-01-01T00:00:00+09:00"))
                for index in range(6):
                    image_id = db.execute(
                        "INSERT INTO image_log(batch_id, ts, path, is_dark) VALUES (1, ?, ?, 0)",
                        (f"2026-01-01T12:0{index}:00+09:00", f"api-{index}")).lastrowid
                    db.execute("""INSERT INTO prediction_log(image_id, model, stage, area_ratio)
                                  VALUES (?, 'test', 'grow', ?)""", (image_id, index + 1))
                now = datetime(2026, 1, 1, 23, 59, tzinfo=KST)
                self.assertEqual(growth(db, now), {
                    "batch": {"id": 1, "name": "active", "start_t": 1767193200},
                    "points": [{"date": "2026-01-01", "area_ratio": 3.5,
                                "growth_rate": None}],
                })


if __name__ == "__main__":
    unittest.main()
