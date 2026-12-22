import runpy
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import mushroom_db as db
from camera import capture
from ai import predictor
from test_tapo_optional import app_server as api, controller


class CameraTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.start = datetime(2027, 1, 4, 9, 30, tzinfo=db.KST)
        self.now = 0
        self.cam = capture.CameraCapture()
        self.frame = mock.Mock()
        self.frame.mean.return_value = 120
        self.result = dict(stage="생육", elapsed_ms=3.1,
                           all_probs={"발생": 10., "생육": 90., "수확": 0.})
        self.predict = mock.Mock(return_value=self.result)
        self.legacy = self.root / "camera/captures"
        self.legacy.mkdir(parents=True)
        self.cv = mock.Mock()
        self.cv.imencode.return_value = True, SimpleNamespace(tobytes=lambda: b"jpeg")
        for patch in (
            mock.patch.dict(sys.modules, cv2=self.cv),
            mock.patch.object(db, "DB_PATH", self.root / "data/mushroom.db"),
            mock.patch.object(capture, "ROOT", self.root),
            mock.patch.object(capture, "time", SimpleNamespace(monotonic=lambda: self.now)),
            mock.patch.object(predictor, "datetime", SimpleNamespace(
                now=lambda tz: self.start + timedelta(seconds=self.now))),
            mock.patch.object(predictor, "_vote", predictor.StageVote()),
            mock.patch.object(predictor, "predict", self.predict),
            mock.patch.object(api, "BASE_DIR", str(self.root)),
            mock.patch.object(api, "CAMERA_DIR", str(self.legacy)),
            mock.patch.object(api, "STATUS_FILE", str(self.root / "status.json")),
            mock.patch.object(api, "request", SimpleNamespace(host_url="http://pi/")),
            mock.patch.object(api, "send_from_directory", lambda d, n: Path(d) / n),
            mock.patch("builtins.print"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def tick(self, seconds):
        self.now = seconds
        self.cam.latest = (seconds, self.start + timedelta(seconds=seconds), self.frame)
        self.cam.save_due()

    def rows(self, sql):
        with db.database() as conn:
            return conn.execute(sql).fetchall()

    def test_hour_with_delays_and_stale_frame(self):
        for i in range(12):
            self.tick(i * 300 + (7 if i % 2 else 0))
        self.tick(3599)
        self.assertEqual(self.cam.next_due, 3600)
        self.now = 3900
        self.cam.save_due()
        self.assertEqual(len(list(self.root.rglob("*.jpg"))), 12)
        self.assertEqual(self.predict.call_count, 12)
        self.assertEqual(self.rows("SELECT count(*) FROM prediction_log"), [(12,)])
        self.tick(3910)
        self.assertEqual(self.cam.next_due, 4200)
        self.assertEqual(self.predict.call_count, 13)

    def test_first_day_keeps_raw_predictions(self):
        db.register_batch("입상", self.start.isoformat())
        for i in range(5):
            self.tick(300 * i)
        self.assertEqual(predictor.get_stage_decision(), ("발생", "date_limit"))
        self.assertEqual(self.rows("SELECT stage, p_grow FROM prediction_log"), [("생육", 90)] * 5)

    def test_batch_nearest_dark_and_prediction(self):
        batch = db.register_batch("a", "2027-01-01")
        db.register_batch("b", "2027-01-05")
        with db.database() as conn:
            for offset in (-40, 10, 240, 539):
                conn.execute("INSERT INTO sensor_log(ts) VALUES (?)",
                             ((self.start + timedelta(seconds=offset)).isoformat(),))
        self.frame.mean.return_value = 1
        self.tick(0)
        self.assertEqual(predictor.get_current_stage(), "발생")
        relative = "data/images/2027-01-04/093000.jpg"
        self.predict.assert_called_once_with(str(self.root / relative))
        self.assertEqual(self.rows("SELECT batch_id, ts, path FROM image_log"),
                         [(batch, self.start.isoformat(), relative)])
        self.assertEqual(self.rows("SELECT * FROM prediction_log"),
                         [(1, 1, predictor.MODEL_NAME, "생육", 10, 90, 0, None, 3)])
        self.frame.mean.return_value = 120
        self.tick(300)
        self.assertEqual(predictor.get_current_stage(), "발생")
        self.predict.side_effect = ValueError()
        self.tick(600)
        self.predict.side_effect = None
        self.tick(900)
        self.assertEqual(self.rows("SELECT sensor_log_id,is_dark FROM image_log ORDER BY id"),
                         [(2, 1), (3, 0), (None, 0), (None, 0)])
        self.assertEqual(self.rows("SELECT image_id FROM prediction_log"), [(1,), (2,), (4,)])

        self.assertEqual(predictor.get_current_stage(), "발생")
        self.tick(1200)
        self.assertEqual(predictor.get_current_stage(), "생육")
        db.register_batch("새 주기", (self.start + timedelta(seconds=1500)).isoformat())
        self.frame.mean.return_value = 1
        self.tick(1500)
        self.assertEqual(predictor.get_current_stage(), "발생")

    def test_no_overwrite_or_partial_file_and_db_failure(self):
        with mock.patch.object(db, "record_image", side_effect=sqlite3.Error()):
            self.tick(0)
        path = next(self.root.rglob("*.jpg"))
        self.assertEqual(path.read_bytes(), b"jpeg")
        path.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            capture.save_jpeg(self.frame, path)
        self.cv.imencode.side_effect = OSError()
        with self.assertRaises(OSError):
            capture.save_jpeg(self.frame, path.with_name("other.jpg"))
        self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertEqual(path.read_bytes(), b"original")

    def test_retry_and_control_while_camera_unavailable(self):
        bad, good = mock.Mock(), mock.Mock()
        self.cv.VideoCapture.waitAny.side_effect = [(False, []), (True, [0])]
        good.retrieve.return_value = True, self.frame
        ctrl, sensor = mock.Mock(), mock.Mock()
        sensor.read.return_value = (1, 2)
        waits = []

        def wait(delay):
            waits.append(delay)
            if delay == capture.RETRY:
                self.assertIsNone(self.cam.latest)
                with mock.patch.object(controller, "SensorData"), \
                        mock.patch.object(controller, "save_status"), \
                        mock.patch.object(controller, "time") as clock, \
                        self.assertRaises(KeyboardInterrupt):
                    clock.monotonic.return_value = 0
                    clock.sleep.side_effect = KeyboardInterrupt
                    controller.control_loop(ctrl, sensor, sensor, mock.Mock(), mock.Mock())
            else:
                self.assertIs(self.cam.latest[2], self.frame)
                self.cam.stopped.set()

        with mock.patch.object(capture, "open_camera", side_effect=[OSError(), bad, good]), \
                mock.patch.object(self.cam.stopped, "wait", side_effect=wait):
            self.cam.read_loop()
        self.assertEqual(waits, [capture.RETRY, capture.RETRY, 0.2])
        self.assertEqual(ctrl.apply.call_count, 2)
        self.assertEqual(ctrl.record_sensors.call_count, 2)
        bad.release.assert_called_once()
        good.release.assert_called_once()

    def test_slow_read_discards_even_successful_frame(self):
        camera = mock.Mock()
        del self.cv.VideoCapture.waitAny

        def delayed():
            self.now += capture.MAX_AGE + 1
            return True, self.frame

        camera.read.side_effect = delayed
        with mock.patch.object(capture, "open_camera", return_value=camera), \
                mock.patch.object(self.cam.stopped, "wait",
                                  side_effect=lambda _: self.cam.stopped.set()) as wait:
            self.cam.read_loop()
        wait.assert_called_once_with(capture.RETRY)
        camera.release.assert_called_once()
        self.assertIsNone(self.cam.latest)

    def test_api_read_only_fallback_and_paths(self):
        flask = mock.Mock()
        flask.Flask.return_value.route.side_effect = lambda *a, **kw: lambda f: f
        with mock.patch.dict(sys.modules, flask=flask, dotenv=mock.Mock()):
            runpy.run_module("app_server", run_name="__main__")
        self.assertIsNone(api.status()["camera_image_url"])
        self.assertFalse(db.DB_PATH.exists())
        old = self.legacy / "old_01.png"
        old.touch()
        self.assertEqual(api.find_latest_image(), old.name)
        self.tick(0)
        name = "20270104_093000.jpg"
        self.assertEqual(api.status()["camera_image_url"], "http://pi/api/camera/" + name)
        self.assertEqual(api.camera_image(name).read_bytes(), b"jpeg")
        self.assertEqual(api.camera_image(old.name), old)
        with mock.patch.object(api.sqlite3, "connect", side_effect=api.sqlite3.OperationalError("locked")):
            self.assertEqual(api.find_latest_image(), old.name)
        with db.database() as conn:
            conn.execute("INSERT INTO image_log(ts,path) VALUES ('9999','../../outside.jpg')")
        self.assertEqual(api.find_latest_image(), name)
        with mock.patch.object(Path, "resolve", return_value=self.root / "outside.jpg"):
            self.assertEqual(api.camera_image(old.name), ("", 404))
            self.assertEqual(api.camera_image(name), ("", 404))
        for unsafe in ("../outside.jpg", r"..\outside.jpg", "/outside.jpg", "secret.json"):
            self.assertEqual(api.camera_image(unsafe), ("", 404))
        self.cv.VideoCapture.assert_not_called()
