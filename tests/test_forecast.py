from datetime import date, datetime, timedelta
import math
from pathlib import Path
import tempfile
import unittest

from analysis.forecast import curve_day, environment, estimate, evaluate
from api_data import forecast
from mushroom_db import KST, database

START = date(2027, 1, 5)
BEGIN = datetime(2027, 1, 5, tzinfo=KST)


def logistic(day, ninety, limit=60, slope=0.9):
    """ninety일째에 최대 면적의 90%가 되는 곡선."""
    return limit / (1 + math.exp(-slope * (day - ninety) - math.log(9)))


def series(days, value):
    return [(START + timedelta(days=day - 1), value(day)) for day in range(1, days + 1)]


class EstimateTest(unittest.TestCase):
    def test_finds_ninety_percent_day(self):
        for ninety in (9, 12, 15):
            points = [(day, logistic(day, ninety)) for day in range(1, ninety + 1)]
            with self.subTest(ninety=ninety):
                self.assertAlmostEqual(curve_day(points), ninety, delta=0.5)

    def test_averages_curve_and_expected_day(self):
        result = estimate(series(9, lambda day: logistic(day, 9)), START, START + timedelta(days=8))
        self.assertAlmostEqual(result["center"], 11, delta=0.3)
        self.assertLessEqual(result["from"], START + timedelta(days=8))
        self.assertGreaterEqual(result["to"], START + timedelta(days=12))

    def test_falls_back_to_expected_day(self):
        # 계속 두 배로 커지면 성장이 느려지는 시점을 알 수 없다.
        result = estimate(series(5, lambda day: 2 ** day / 10), START, START + timedelta(days=4))
        self.assertEqual(result, {"center": 13, "from": date(2027, 1, 15), "to": date(2027, 1, 19)})

    def test_needs_four_growing_days(self):
        as_of = START + timedelta(days=20)
        self.assertIsNone(estimate([], START, as_of))
        self.assertIsNone(estimate(series(3, float), START, as_of))
        self.assertIsNone(estimate(series(6, lambda day: 10), START, as_of))
        self.assertIsNone(estimate(series(6, lambda day: 10 - day), START, as_of))
        gaps = [(day, area if index % 2 else None)
                for index, (day, area) in enumerate(series(7, float))]
        self.assertIsNone(estimate(gaps, START, as_of))

    def test_future_data_is_ignored(self):
        areas = series(12, lambda day: logistic(day, 12))
        as_of = START + timedelta(days=8)
        changed = [(day, area if day <= as_of else 99) for day, area in areas]
        self.assertEqual(estimate(areas, START, as_of), estimate(changed, START, as_of))


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        with database(self.path) as db:
            db.execute("INSERT INTO batch(name, started_at) VALUES ('1주기', ?)", (BEGIN.isoformat(),))

    def add_areas(self, days, value):
        with database(self.path) as db:
            for day in range(1, days + 1):
                for minute in range(6):
                    ts = BEGIN + timedelta(days=day - 1, hours=9, minutes=minute)
                    key = db.execute("INSERT INTO image_log(batch_id, ts, path) VALUES (1, ?, ?)",
                                     (ts.isoformat(), str(ts))).lastrowid
                    db.execute("""INSERT INTO prediction_log(image_id, model, stage, area_ratio)
                                  VALUES (?, 'test', '생육', ?)""", (key, value(day)))

    def add_sensors(self, *rows):
        with database(self.path) as db:
            db.executemany("""INSERT INTO sensor_log(batch_id, ts, temperature, humidity, co2, stage)
                              VALUES (1, ?, ?, ?, ?, ?)""",
                           [((BEGIN + timedelta(minutes=minute)).isoformat(), *values)
                            for minute, *values in rows])

    def ask(self, now):
        with database(self.path) as db:
            return forecast(db, now)

    def test_environment_counts_recorded_rows_only(self):
        self.add_sensors((0, 18, 90, 1000, "생육"), (1, 25, 90, 1000, "생육"),
                         (600, None, 70, 1000, "생육"), (601, 18, 90, 1000, "수확"),
                         (9999, 99, 99, 9999, "생육"))
        with database(self.path) as db:
            result = environment(db, 1, BEGIN, BEGIN + timedelta(days=1))
        # 3행이 범위 밖이고 한 행은 30초다.
        self.assertEqual(result, dict(stage="수확", avg_temperature=20.3, avg_humidity=85.0,
                                      avg_co2=1000, out_of_range_minutes=2))

    def test_api_reasons(self):
        now = BEGIN + timedelta(days=8, hours=12)
        self.assertEqual(forecast(None, now),
                         {"available": False, "reason": "진행 중인 재배가 없어요"})
        self.assertEqual(self.ask(BEGIN - timedelta(days=1))["reason"], "진행 중인 재배가 없어요")
        self.assertEqual(self.ask(now)["reason"], "생육 데이터 수집 중")
        self.add_areas(9, lambda day: logistic(day, 12))
        self.assertEqual(self.ask(now)["reason"], "센서 자료가 부족해요")
        self.add_sensors((0, 18, None, 1000, "생육"))
        self.assertEqual(self.ask(now)["reason"], "센서 자료가 부족해요")

    def test_api_success_and_past_due(self):
        self.add_areas(9, lambda day: 2 ** day / 10)
        self.add_sensors((0, 18, 90, 1000, "생육"))
        now = BEGIN + timedelta(days=8, hours=12)
        self.assertEqual(self.ask(now), {
            "available": True, "stage": "생육단계", "harvest_from": "2027-01-15",
            "harvest_to": "2027-01-19", "days_left": 2, "updated_t": int(now.timestamp()),
            "basis": {"avg_temperature": 18.0, "avg_humidity": 90.0, "avg_co2": 1000,
                      "out_of_range_minutes": 0}})
        late = self.ask(BEGIN + timedelta(days=30))
        self.assertEqual((late["harvest_from"], late["harvest_to"], late["days_left"]),
                         ("2027-02-04", "2027-02-04", 0))

    def test_evaluate_uses_only_earlier_data(self):
        self.add_areas(13, lambda day: logistic(day, 13))
        with database(self.path) as db:
            self.assertEqual(list(evaluate(db)), [])
            db.execute("UPDATE batch SET harvested_at=?",
                       ((BEGIN + timedelta(days=12, hours=15)).isoformat(),))
        with database(self.path) as db:
            before = list(evaluate(db))
            self.assertEqual([row[1] for row in before], [3, 1])
            for _, _, _, actual, error in before:
                self.assertEqual(actual, 13)
                self.assertAlmostEqual(error, 0, delta=0.5)
            db.execute("UPDATE prediction_log SET area_ratio=1 WHERE image_id>?", (12 * 6,))
            self.assertEqual(list(evaluate(db)), before)


if __name__ == "__main__":
    unittest.main()
