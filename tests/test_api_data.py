from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import api_data as api
from camera import stream
import mushroom_db as storage

try:
    import flask
except ImportError:
    flask = None


class DataTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "data/mushroom.db"
        with storage.database(self.path):
            pass
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)

    def test_history(self):
        self.db.executemany("INSERT INTO sensor_log(ts, temperature, humidity, lux) VALUES(?,?,?,?)",
                            [(api.iso(t), v, h, 0) for t, v, h in
                             [(100, 0, None), (101, 20, 95), (150, None, None), (200, 30, 99)]])
        data = api.history(self.db, {"from": "0", "to": "200", "step": "10"})
        self.assertEqual(data["from"], 100)
        self.assertEqual(data["points"], [
            api.point(100, 10, 95, None, 0), api.point(110), api.point(150, light=0)])
        for extra in ({}, {"step": "1"}):
            data = api.history(self.db, {"from": "0", "to": "100101", **extra})
            self.assertEqual(data["step"], 101)
        for key, value in [("from", "-1"), ("to", "NaN"), ("step", "0"),
                           ("step", "1.5"), ("to", "9" * 5000), ("to", "1")]:
            with self.assertRaises(ValueError):
                api.history(self.db, {"from": "1", "to": "200", key: value})

    def test_image_cursor(self):
        self.db.executemany("INSERT INTO image_log(ts,path) VALUES(?,?)",
                            [(api.iso(1799648100), str(i)) for i in range(105)])
        def query(**args):
            return api.images(self.db, args, lambda p: p if p not in ("1", "3") else None)

        page = query(limit="101")
        self.assertEqual(len(page["images"]), 100)
        self.assertEqual(query(before="1799648100")["images"], [])
        items = []
        while True:
            items.extend(page["images"])
            if page["next_before"] is None:
                break
            page = query(limit="1", before=str(page["next_before"]))
        self.assertEqual([int(item["url"]) for item in items],
                         [i for i in reversed(range(105)) if i not in (1, 3)])
        self.assertTrue(all(x["t"] > y["t"] for x, y in zip(items, items[1:])))

    def test_batch(self):
        now = datetime.fromtimestamp(500, storage.KST)
        self.assertEqual(api.growth(self.db, now)[1], 404)
        self.db.executemany("INSERT INTO batch(name, started_at, harvested_at) VALUES('a',?,?)",
                            [(api.iso(100), None), (api.iso(200), api.iso(500)), (api.iso(501), None)])
        self.assertEqual(api.growth(self.db, now),
                         dict(batch=dict(id=1, name="a", start_t=100), points=[]))

    @unittest.skipUnless(flask, "Flask 없음")
    def test_routes(self):
        import app_server as server

        status = self.root / "status.json"
        with patch.object(server, "BASE_DIR", str(self.root)), \
                patch.object(server, "STATUS_FILE", status), \
                patch.object(server, "CAMERA_DIR", str(self.root)), \
                patch.object(stream, "shared_dir", return_value=self.root):
            client = server.app.test_client()
            with patch.object(server, "BASE_DIR", str(self.root / "empty")):
                self.assertEqual(client.get("/api/history?from=-1&to=10").status_code, 400)
                self.assertEqual(client.get("/api/growth").status_code, 404)
                self.assertEqual(client.get("/api/images").json["images"], [])
                self.assertEqual(client.get("/api/alerts").json, {"alerts": []})
                self.assertFalse((self.root / "empty").exists())
            for route in ("history?from=0&to=NaN", "images?limit=0", "images?before=-1",
                          "alerts?limit=0"):
                response = client.get("/api/" + route)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.json)
            self.assertEqual(client.get("/api/growth").status_code, 404)
            self.assertEqual(client.get("/api/history?from=0&to=100").json["points"], [])
            values = client.get("/api/status").json
            for key in ("temperature", "humidity", "co2", "light"):
                self.assertIsNone(values[key])
            status.write_text('{"light":0,"co2":null,"humidity":"NaN"}')
            values = client.get("/api/status").json
            self.assertEqual(values["light"], 0)
            self.assertIsNone(values["humidity"])
            photo = "data/images/2026-01-01/000001.jpg"
            (self.root / photo).parent.mkdir(parents=True)
            (self.root / photo).write_bytes(b"test")
            self.db.executemany("INSERT INTO image_log(ts,path) VALUES(?,?)",
                                [(api.iso(1), photo), (api.iso(2), photo.replace("1.jpg", "2.jpg"))])
            self.db.commit()
            self.assertEqual(client.get("/api/images?limit=1").json, {
                "images": [{"t": 1, "url": "http://localhost/api/camera/20260101_000001.jpg"}],
                "next_before": None})
            stream.publish(self.root / "frame", stream.time.monotonic(), b"jpeg")
            viewers = [client.get("/api/stream") for _ in range(8)]
            try:
                self.assertEqual(client.get("/api/stream").status_code, 503)
                self.assertFalse(client.get("/api/forecast").json["available"])
                self.assertIn(b"jpeg", next(iter(viewers[0].response)))
            finally:
                for response in viewers:
                    response.close()
            with client.get("/api/stream") as response:
                self.assertEqual(response.status_code, 200)


class StreamTest(unittest.TestCase):
    def test_lease_and_timeout(self):
        now = 10.0

        def advance(delta):
            nonlocal now
            now += delta

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(stream, "shared_dir", return_value=Path(tmp)), \
                patch.object(stream.time, "monotonic", side_effect=lambda: now), \
                patch.object(stream.time, "sleep", side_effect=advance), \
                patch.object(stream, "encode", return_value=b"jpeg") as encode:
            def broadcast():
                stops = iter([False, True])
                event = SimpleNamespace(is_set=lambda: next(stops), wait=advance)
                stream.broadcast(SimpleNamespace(stopped=event, latest=(now, None, "source")))

            broadcast()
            encode.assert_not_called()
            stream.publish(Path(tmp) / "viewer", now)
            broadcast()
            encode.assert_called_once_with("source")
            service = stream.Stream()
            frames = service.open()
            self.assertIn(b"jpeg", next(frames))
            self.assertIsNone(next(frames, None))
            self.assertIsNone(service.open())
            advance(1.1)
            broadcast()
            encode.assert_called_once()
