import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import api_data
import mushroom_db
from alerts import AlertMonitor
from config import MUSHROOM_PROFILES


class AlertTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        self.restart()

    def restart(self):
        self.monitor = AlertMonitor(MUSHROOM_PROFILES["느타리"])

    def tick(self, now, stage="생육", wall=None, **values):
        fields = dict(temperature=18, humidity=90, co2=800 + now % 100, lux=0, lux_raw=0)
        fields.update(values)
        fields["timestamp"] = 1700000000 + (now if wall is None else wall)
        with patch("alerts.time.monotonic", return_value=now):
            self.monitor.record(SimpleNamespace(**fields), stage, self.path)

    def rows(self, **args):
        with closing(sqlite3.connect(self.path)) as db:
            return api_data.alerts(db, args)["alerts"]

    def sudden_rows(self):
        return [row for row in self.rows() if row["type"] == "sudden_change"]

    def feed(self, start, values, step=6, stage=None, **fixed):
        """같은 간격으로 값을 넣고 다음 시각을 돌려준다."""
        for index, value in enumerate(values):
            args = (start + index * step,) + ((stage,) if stage else ())
            self.tick(*args, **{**fixed, **value})
        return start + len(values) * step

    @staticmethod
    def temps(*values):
        return [dict(temperature=value) for value in values]

    def test_single_spike_never_alerts_even_on_startup(self):
        for spike_at in (0, 1, 5):
            self.restart()
            values = [90] * 110
            values[spike_at] = 20
            self.feed(0, [dict(humidity=value) for value in values])
        self.assertEqual(self.sudden_rows(), [])

    def test_step_change_alerts_once_after_confirmation(self):
        # 중앙값이 바뀌는 데 2회, 연속 확인에 3회가 걸린다.
        now = self.feed(0, self.temps(18, 18, 18, 25, 25, 25))
        self.assertEqual(self.sudden_rows(), [])
        self.feed(now, self.temps(25, 25, 25))
        rows = self.sudden_rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["level"], rows[0]["message"]), ("주의", "온도 급상승 · 7°C"))

    def test_drop_and_partial_recovery_keep_direction(self):
        self.feed(0, [dict(humidity=value) for value in (90, 90, 90, 60, 60, 65, 65, 65, 65)])
        self.assertIn("습도 급하락", self.sudden_rows()[0]["message"])

    def test_co2_only_detects_rises(self):
        self.feed(0, [dict(co2=value) for value in [1800] * 3 + [900] * 8])
        self.assertEqual(self.sudden_rows(), [])
        self.restart()
        self.feed(0, [dict(co2=value) for value in [900] * 3 + [1800] * 8])
        self.assertEqual(len(self.sudden_rows()), 1)

    def test_slow_change_is_not_sudden(self):
        # 1시간에 6°C, 10분에 1°C
        self.feed(0, self.temps(*(18 + index / 100 for index in range(600))))
        self.assertEqual(self.sudden_rows(), [])

    def test_missing_values_do_not_hide_change(self):
        self.feed(0, self.temps(18, None, 18, None, 18, 25, None, 25, None, 25, None, 25, 25))
        self.assertEqual(len(self.sudden_rows()), 1)

    def test_long_gap_starts_over(self):
        now = self.feed(0, self.temps(18, 18, 18))
        self.feed(now + 121, self.temps(*[25] * 10))
        self.assertEqual(self.sudden_rows(), [])

    def test_clears_after_ten_quiet_minutes_despite_missing_values(self):
        now = self.feed(0, self.temps(18, 18, 18, *[25] * 8))
        self.feed(now, self.temps(*[25, 25, None] * 60))
        self.assertIsNone(self.sudden_rows()[0]["resolved_t"])
        self.feed(now + 1080, self.temps(*[25, 25, None] * 60))
        rows = self.sudden_rows()
        self.assertEqual(len(rows), 1)
        self.assertIsNotNone(rows[0]["resolved_t"])

    def test_open_alert_clears_after_restart_or_stage_change(self):
        for stage in (None, "발생"):
            self.restart()
            self.feed(0, self.temps(18, 18, 18, *[25] * 8))
            self.assertIsNone(self.sudden_rows()[0]["resolved_t"])
            if stage is None:
                self.restart()
            self.feed(100, self.temps(*[25] * 110), stage=stage)
            self.assertIsNotNone(self.sudden_rows()[0]["resolved_t"])
        self.assertEqual(len(self.sudden_rows()), 2)

    def test_channels_open_and_clear_independently(self):
        start = [dict(temperature=18, humidity=90)] * 3
        now = self.feed(0, start + [dict(temperature=25, humidity=90)] * 100)
        now = self.feed(now, [dict(temperature=25, humidity=60)] * 20)
        self.feed(now, [dict(temperature=25, humidity=60)] * 100)
        state = {row["message"].split()[0]: row["resolved_t"] for row in self.sudden_rows()}
        self.assertIsNotNone(state["온도"])
        self.assertIsNone(state["습도"])

    def test_spike_null_and_continuous_recovery(self):
        self.tick(0, humidity=82)
        self.tick(290)
        self.tick(300, humidity=82)
        self.tick(599, humidity=None)
        self.tick(600, humidity=82)
        with mushroom_db.database(self.path) as db:
            db.execute("INSERT INTO image_log(ts,path) VALUES (?, 'photo')", (api_data.iso(1700000899),))
        self.tick(899, humidity=82, wall=50000)
        self.assertEqual(self.rows(), [])
        self.tick(900, humidity=82, wall=0)
        self.assertEqual(self.rows(), [dict(id=1, t=1700000000, level="주의",
            type="humidity_low", message="습도 낮음 · 82%", action="가습기 물을 확인하세요",
            resolved_t=None)])
        self.tick(901)
        self.tick(1020, humidity=None)
        self.tick(1100, humidity=98)
        self.tick(1220)
        self.tick(1339)
        self.assertIsNone(self.rows()[0]["resolved_t"])
        self.tick(1340)
        self.assertEqual(self.rows()[0]["resolved_t"], 1700001340)

    def test_restart_escalation_and_batch(self):
        mushroom_db.register_batch("1주기", "2023-01-01", path=self.path)
        for t in (0, 300):
            self.tick(t, co2=2500, temperature=24, humidity=75)
        self.assertEqual([a["level"] for a in self.rows()], ["주의"] * 3)
        self.restart()
        for t in (301, 601):
            self.tick(t, co2=2501, temperature=25, humidity=74)
        self.tick(602, co2=1800, temperature=23, humidity=80)
        self.assertEqual([a["level"] for a in self.rows()], ["위험"] * 3)
        self.assertEqual({a["t"] for a in self.rows()}, {1700000300})
        with mushroom_db.database(self.path) as db:
            self.assertEqual(db.execute("SELECT DISTINCT batch_id FROM alert_log").fetchall(), [(1,)])
        self.restart()
        self.tick(603)
        self.tick(723)
        self.assertTrue(all(a["resolved_t"] for a in self.rows() if a["type"] != "camera_fail"))

    def test_stage_change(self):
        self.tick(0, temperature=15)
        self.tick(299, "발생", temperature=15)
        self.tick(300, "발생", temperature=15)
        self.assertEqual(self.rows(), [])
        self.tick(599, "발생", temperature=15)
        self.assertEqual(self.rows()[0]["type"], "temperature_low")
        self.tick(600, "수확", temperature=15, humidity=70)
        self.tick(720, "수확", temperature=15, humidity=70)
        self.assertEqual(self.rows()[-1]["resolved_t"], 1700000720)

    def test_failure_by_channel_and_no_range_resolution_on_null(self):
        for t in (0, 300):
            self.tick(t, humidity=96)
        for t in (301, 600):
            self.tick(t, temperature=None, humidity=None)
        self.assertEqual(len(self.rows()), 1)
        self.tick(601, temperature=None, humidity=None)
        self.tick(602, humidity=None)
        self.tick(722, humidity=None)
        rows = [a for a in self.rows() if a["type"] == "sensor_fail"]
        self.assertEqual(len(rows), 2)
        self.assertEqual({a["level"] for a in rows}, {"위험"})
        self.assertEqual({a["message"].split()[0]: a["resolved_t"] for a in rows},
                         {"온도": 1700000722, "습도": None})
        self.assertIsNone(self.rows()[-1]["resolved_t"])

    def test_resolution_and_night(self):
        for t in (0, 299, 599):
            self.tick(t, co2=800)
        self.assertEqual(self.rows(), [])
        self.tick(600, co2=800)
        self.assertEqual([a["type"] for a in self.rows()], ["sensor_stuck"])
        self.tick(601, co2=None)
        self.assertIsNone(self.rows()[0]["resolved_t"])
        self.tick(602, co2=800)
        self.tick(603, co2=801)
        self.assertEqual(self.rows()[0]["resolved_t"], 1700000603)

    def test_camera_deadline_and_new_image(self):
        self.tick(0)
        self.tick(660, wall=10000)
        self.assertEqual(self.rows(), [])
        self.tick(661, wall=1)
        self.assertEqual(self.rows()[0]["type"], "camera_fail")
        with mushroom_db.database(self.path) as db:
            db.execute("INSERT INTO image_log(ts,path) VALUES (?, 'a')", (api_data.iso(1),))
        self.tick(662)
        self.assertEqual(self.rows()[0]["resolved_t"], 1700000662)

    def test_restart_fixed_value(self):
        self.tick(0, co2=800)
        self.tick(600, co2=800)
        self.restart()
        self.tick(601, co2=800)
        self.assertIsNone(self.rows()[0]["resolved_t"])
        self.restart()
        self.tick(602, co2=801)
        self.assertEqual(self.rows()[0]["resolved_t"], 1700000602)

    def test_locked_then_retry(self):
        self.tick(0, humidity=96)
        with mushroom_db.database(self.path) as lock:
            lock.execute("BEGIN IMMEDIATE")
            self.tick(300, humidity=96)
            self.assertEqual(self.rows(), [])
        self.tick(306)
        self.assertEqual(self.rows()[0]["t"], 1700000300)
        self.assertEqual(self.rows()[0]["type"], "humidity_high")

    def test_old_db_and_limits(self):
        self.assertEqual(api_data.alerts(None, {}), {"alerts": []})
        with closing(sqlite3.connect(self.path)) as db, db:
            for name, sql in mushroom_db.SCHEMA.items():
                if name != "alert_log":
                    db.execute(sql)
            db.execute("INSERT INTO event_log(ts,type) VALUES ('t','keep')")
            self.assertEqual(api_data.alerts(db, {}), {"alerts": []})
        with mushroom_db.database(self.path) as db:
            self.assertEqual(db.execute("SELECT type FROM event_log").fetchone(), ("keep",))
            db.executemany("""INSERT INTO alert_log(ts,level,type,message,action)
                VALUES (?, '주의','camera_fail','m','a')""", [(api_data.iso(5),)] * 105)
        self.assertEqual(len(self.rows()), 50)
        self.assertEqual(len(self.rows(limit="101")), 100)
        self.assertEqual(self.rows(limit="1")[0]["id"], 105)
        for limit in ("0", "-1", "1.5"):
            with self.assertRaises(ValueError):
                self.rows(limit=limit)
