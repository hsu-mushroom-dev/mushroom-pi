import importlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock


PASSWORD = "compatibility-test-password"


class ApiCompatibilityTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        with mock.patch.dict(os.environ, ADMIN_PASSWORD=PASSWORD):
            sys.modules.pop("app_server", None)
            self.api = importlib.import_module("app_server")
        self.api.BASE_DIR = str(self.root)
        self.api.STATUS_FILE = str(self.root / "status.json")
        self.api.MANUAL_FILE = str(self.root / "manual_control.json")
        self.api.CAMERA_DIR = str(self.root / "camera" / "captures")
        self.api.get_latest_camera_image_url = lambda: None
        self.client = self.api.app.test_client()
        login = self.client.post("/api/auth/login", json={"password": PASSWORD})
        self.auth = {"Authorization": "Bearer " + login.json["token"]}

    def write_status(self, values):
        Path(self.api.STATUS_FILE).write_text(json.dumps(values), encoding="utf-8")

    def test_status_shape_types_and_stage_labels(self):
        # 인수 시점(handover-2026-12-20)의 키. 새 키 추가는 허용한다.
        expected = {
            "temperature", "humidity", "co2", "light", "growth_stage", "system_status",
            "disease_status", "humidifier", "fan",
            "cooler", "led", "camera_image_url", "timestamp",
        }
        stages = {"발생": "발생단계", "생육": "생육단계", "수확": "수확단계"}
        for raw, label in stages.items():
            self.write_status({"temperature": 20.5, "humidity": 90.0, "co2": 950,
                               "light": 12, "growth_stage": raw, "timestamp": 10.5})
            result = self.client.get("/api/status").json
            self.assertLessEqual(expected, set(result))
            self.assertEqual(result["growth_stage"], label)
            self.assertIsInstance(result["temperature"], float)
            self.assertIsInstance(result["humidity"], float)
            self.assertIsInstance(result["co2"], int)
            self.assertIsInstance(result["light"], int)
            self.assertIsInstance(result["timestamp"], float)
            for key in ("humidifier", "fan", "cooler", "led"):
                self.assertIsInstance(result[key], bool)
            self.assertIsNone(result["camera_image_url"])

    def test_sensor_read_failure_is_null(self):
        self.write_status({"temperature": "bad", "humidity": None, "co2": "bad", "light": None})
        result = self.client.get("/api/status").json
        for key in ("temperature", "humidity", "co2", "light"):
            self.assertIsNone(result[key])

    def test_control_and_settings_bodies_and_response_keys(self):
        for device in ("humidifier", "fan", "led"):
            response = self.client.post("/api/control", headers=self.auth,
                                        json={"device": device, "value": True})
            self.assertEqual(response.status_code, 200)
            self.assertLessEqual({"result", "manual_mode", "device", "value", "applied"},
                                 set(response.json))
            self.assertEqual(response.json["device"], device)
            self.assertTrue(response.json["value"])
            self.assertTrue(response.json["applied"])

        for key in ("auto_mode", "autoMode"):
            for auto in (True, False):
                body = {key: auto}
                response = self.client.post("/api/settings", headers=self.auth, json=body)
                self.assertEqual(response.status_code, 200)
                expected = {"result": "ok", "manual_mode": not auto,
                            # 옛 이름도 받지만 응답에는 새 이름으로 돌려준다.
                            "request": {"auto_mode": auto}}
                self.assertEqual({k: response.json.get(k) for k in expected}, expected)

    def test_unauthenticated_controls_are_rejected(self):
        for path, body in (("/api/control", {"device": "fan", "value": True}),
                           ("/api/settings", {"auto_mode": True})):
            response = self.client.post(path, json=body)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(set(response.json), {"error"})

    def test_camera_legacy_filename_route(self):
        camera = Path(self.api.CAMERA_DIR)
        camera.mkdir(parents=True)
        (camera / "capture.jpg").write_bytes(b"image-data")
        response = self.client.get("/api/camera/capture.jpg")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, b"image-data")
        response.close()


if __name__ == "__main__":
    unittest.main()
