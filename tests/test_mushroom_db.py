import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import mushroom_db as db
from test_tapo_optional import controller


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "mushroom.db"
        patch = mock.patch.object(db, "DB_PATH", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def test_reinitialize_and_preserve(self):
        with db.database() as conn:
            conn.execute("CREATE TABLE legacy (value TEXT)")
            conn.execute("INSERT INTO legacy VALUES ('keep')")
            conn.execute("INSERT INTO event_log(ts,type) VALUES ('t','water')")
        for _ in range(2):
            with db.database() as conn:
                self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone(), ("wal",))
                names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
                self.assertTrue(set(db.SCHEMA) <= names)
                self.assertEqual(conn.execute("SELECT * FROM legacy").fetchall(), [('keep',)])
                self.assertEqual(conn.execute("SELECT type FROM event_log").fetchall(), [('water',)])

    def test_incompatible_table_untouched(self):
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(db.SCHEMA["image_log"].replace(" UNIQUE", ""))
            conn.execute("INSERT INTO image_log(ts,path) VALUES ('t','keep')")
            conn.commit()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(sqlite3.DatabaseError, "image_log"):
            with db.database():
                self.fail()
        self.assertEqual(self.path.read_bytes(), before)

    def test_batch(self):
        with mock.patch("sys.argv", ["mushroom_db.py", "batch", "1주기", "2025-02-01"]):
            db.main()
            db.main()
        self.run_loop(10)
        with db.database() as conn:
            self.assertEqual(conn.execute("SELECT started_at FROM batch").fetchall(),
                             [("2025-02-01T00:00:00+09:00",)])
            self.assertEqual(conn.execute("SELECT batch_id FROM sensor_log").fetchall(), [(1,)])

    def run_loop(self, duration, *, available=False, is_on=False):
        self.clock = 0
        ctrl = controller.MushroomController()
        ctrl._devices["fan"] = mock.Mock(value=False)
        ctrl._led = mock.Mock()
        ctrl._tapo_humidifier = SimpleNamespace(apply=mock.AsyncMock(), is_on=is_on,
                                                available=available)
        dht, cds, co2 = mock.Mock(), mock.Mock(), mock.Mock()
        dht.read.side_effect = OSError("sensor")
        cds.read.return_value = (0, 0)

        def read_co2():
            self.clock += 0.7
            return None

        def sleep(seconds):
            self.assertGreater(seconds, 0)
            self.assertLessEqual(seconds, 0.5)
            self.clock += seconds
            if self.clock >= duration:
                raise KeyboardInterrupt

        co2.read.side_effect = read_co2
        manual = dict(manual_mode=True, fan=True, humidifier=True, led=True)
        with mock.patch.object(db, "time", SimpleNamespace(monotonic=lambda: self.clock)), \
                mock.patch("alerts.time", SimpleNamespace(monotonic=lambda: self.clock)), \
                mock.patch.object(controller, "get_stage_decision", return_value=("생육", "model")), \
                mock.patch.object(controller, "SensorData", side_effect=lambda **kw:
                                  SimpleNamespace(timestamp=1767225600 + self.clock, **kw)), \
                mock.patch.object(controller, "load_manual_control", return_value=manual), \
                mock.patch.object(controller, "save_status", side_effect=OSError("disk")), \
                mock.patch.object(controller, "time", mock.Mock(
                    sleep=sleep, monotonic=lambda: self.clock, strftime=lambda _: "10")), mock.patch("builtins.print"), \
                self.assertRaises(KeyboardInterrupt):
            controller.control_loop(ctrl, dht, cds, co2, db.SensorLogger())
        loops = ctrl._led.fill.call_count
        for sensor in (dht, cds, co2):
            self.assertEqual(sensor.read.call_count, loops)
        self.assertGreater(loops, 1)
        return loops

    def test_hour_with_latency_null_zero_and_applied_states(self):
        loops = self.run_loop(3600)
        with db.database() as conn:
            rows = conn.execute("""
                SELECT ts, batch_id, temperature, humidity, co2, lux, lux_raw,
                       fan, led, humidifier, manual_mode, stage, control_status
                FROM sensor_log ORDER BY id
            """).fetchall()
            alerts = conn.execute("SELECT type, count(*) FROM alert_log GROUP BY type").fetchall()
        self.assertEqual(dict(alerts), {"sensor_fail": 3, "camera_fail": 1})
        self.assertEqual(loops, 538)
        self.assertEqual(len(rows), 120)
        self.assertEqual(rows[0], ("2026-01-01T09:00:00+09:00", None, None, None,
                                   None, 0, 0, 0, 1, None, 1, "생육", "주의"))

    def test_humidifier_state_by_connection(self):
        self.run_loop(10, available=True, is_on=False)
        self.run_loop(10, available=True, is_on=True)
        self.run_loop(10, available=False)
        with db.database() as conn:
            rows = conn.execute("SELECT humidifier FROM sensor_log ORDER BY id").fetchall()
        self.assertEqual(rows, [(0,), (1,), (None,)])

    def test_locked_and_disk_failure_continue(self):
        with db.database() as lock:
            lock.execute("INSERT INTO event_log(ts,type) VALUES ('t','test')")
            start = time.monotonic()
            self.assertEqual(self.run_loop(20), 3)
            self.assertLess(time.monotonic() - start, 1)
        with mock.patch.object(db.sqlite3, "connect", side_effect=OSError("disk full")):
            self.assertEqual(self.run_loop(20), 3)
        self.run_loop(20)
        with db.database() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM sensor_log").fetchone(), (1,))


class SensorLifecycleTest(unittest.TestCase):
    def test_sensor_failures_do_not_block_loop_or_cleanup(self):
        for index, name in enumerate(("dht", "cds", "co2")):
            with self.subTest(sensor=name):
                ctrl = mock.Mock()
                sensors = [mock.Mock() for _ in range(3)]
                sensors[index].setup.side_effect = OSError("setup")
                sensors[index].cleanup.side_effect = OSError("cleanup")
                with mock.patch.object(controller, "control_loop", side_effect=KeyboardInterrupt) as loop, \
                        mock.patch("builtins.print") as output:
                    controller.run_controller(ctrl, *sensors)
                loop.assert_called_once_with(ctrl, *sensors, mock.ANY, mock.ANY)
                for sensor in sensors:
                    sensor.setup.assert_called_once_with()
                    sensor.cleanup.assert_called_once_with()
                ctrl.cleanup.assert_called_once_with()
                output.assert_any_call(f"[{name}] 초기화 실패: setup")
                output.assert_any_call(f"[{name}] 정리 실패: cleanup")
