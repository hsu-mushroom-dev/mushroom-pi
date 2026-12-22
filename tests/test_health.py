import runpy
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import mushroom_db


NOW = 1799648400
FAILED = {"dht11": "fail", "mhz14a": "fail", "cds": "fail"}
EMPTY = {
    "collector": "stopped", "last_sensor_t": None, "last_image_t": None,
    "sensors": FAILED, "camera": "fail",
}


def stamp(age):
    return datetime.fromtimestamp(NOW - age, mushroom_db.KST).isoformat()


class HealthTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "data" / "mushroom.db"
        self.path.parent.mkdir()
        routes = {}
        flask = mock.Mock()
        flask.Flask.return_value.route.side_effect = (
            lambda path, methods=("GET",): lambda fn: routes.setdefault((path, tuple(methods)), fn)
        )
        flask.jsonify.side_effect = lambda data: (data, 200)
        with mock.patch.dict(sys.modules, flask=flask):
            runpy.run_module("app_server")
        self.get = routes["/api/health", ("GET",)]
        self.get.__globals__.update(BASE_DIR=tmp.name, time=mock.Mock(time=lambda: NOW))

    def health(self):
        data, status = self.get()
        self.assertEqual(status, 200)
        return data

    def create_db(self):
        db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(db.close)
        for sql in mushroom_db.SCHEMA.values():
            db.execute(sql)
        self.db = db

    def sensor(self, age, temp=None, humidity=None, co2=None, lux=None):
        self.db.execute("""
            INSERT INTO sensor_log(ts, temperature, humidity, co2, lux)
            VALUES (?, ?, ?, ?, ?)
        """, (stamp(age), temp, humidity, co2, lux))

    def image(self, age):
        self.db.execute("INSERT INTO image_log(ts, path) VALUES (?, ?)", (stamp(age), str(age)))

    def test_missing_empty_and_locked(self):
        with mock.patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
            self.assertEqual(self.health(), EMPTY)
            connect.assert_called_once_with(self.path.as_uri() + "?mode=ro", uri=True, timeout=0.05)
        self.assertFalse(self.path.exists())
        self.path.touch()
        self.assertEqual(self.health(), EMPTY)
        self.create_db()
        self.assertEqual(self.health(), EMPTY)
        self.sensor(0, 20, 80, 500, 0)
        self.db.execute("BEGIN EXCLUSIVE")
        self.assertEqual(self.health(), EMPTY)

    def test_future_and_inclusive_cutoffs(self):
        self.create_db()
        self.sensor(-1, 20, 80, 500, 10)
        self.image(-1)
        self.assertEqual(self.health(), EMPTY)
        self.sensor(90, 20, 80, 500, 0)
        self.image(660)
        self.assertEqual(self.health(), {
            "collector": "running", "last_sensor_t": NOW - 90, "last_image_t": NOW - 660,
            "sensors": {"dht11": "ok", "mhz14a": "ok", "cds": "ok"}, "camera": "ok",
        })

    def test_stale_records(self):
        self.create_db()
        self.sensor(91, 20, 80, 500, 10)
        self.image(661)
        self.assertEqual(self.health(), dict(EMPTY, last_sensor_t=NOW - 91, last_image_t=NOW - 661))
        self.image(0)
        self.assertEqual(self.health()["camera"], "ok")

    def test_mixed_nulls_and_paired_dht(self):
        self.create_db()
        self.sensor(301, 20, 80, 500, 10)
        self.sensor(0)
        self.assertEqual(self.health(), dict(EMPTY, collector="running", last_sensor_t=NOW))
        self.sensor(300, temp=20, co2=500)
        self.sensor(30, humidity=80)
        self.sensor(-1, 20, 80, 500, 10)
        self.assertEqual(self.health()["sensors"], dict(FAILED, mhz14a="ok"))
        self.sensor(60, 20, 80)
        self.assertEqual(self.health()["sensors"], dict(FAILED, dht11="ok", mhz14a="ok"))
