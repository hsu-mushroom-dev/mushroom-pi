"""배포 설정(Docker Compose, Nginx, tmpfiles)과 프록시/상태 디렉터리 회귀 방지 테스트."""
from importlib import reload
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class DeployConfigTest(unittest.TestCase):
    def test_compose_security_and_stream_settings(self):
        compose = (ROOT / "deploy/docker/docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("${MUSHROOM_SHM_DIR:-/dev/shm/mushroom-1000}:/dev/shm/mushroom-1000", compose)
        self.assertNotIn("/dev/shm/mushroom-1000:ro", compose)
        self.assertNotIn("${MUSHROOM_ROOT:-/home/pi/mushroom}:/state", compose)
        self.assertIn("${MUSHROOM_STATE_DIR:-/home/pi/mushroom/state}:/state", compose)
        self.assertIn("subnet: 172.28.0.0/24", compose)

    def test_nginx_real_ip_and_forwarded_proto(self):
        conf = (ROOT / "deploy/docker/nginx/default.conf").read_text(encoding="utf-8")
        self.assertIn("set_real_ip_from 172.28.0.0/24;", conf)
        self.assertIn("real_ip_header CF-Connecting-IP;", conf)
        self.assertIn("map $http_x_forwarded_proto $forwarded_proto", conf)
        self.assertIn("proxy_set_header X-Forwarded-Proto $forwarded_proto;", conf)
        self.assertNotIn("proxy_set_header X-Forwarded-Proto $scheme;", conf)

    def test_tmpfiles_config_matches_stream_requirements(self):
        tmpfiles = (ROOT / "deploy/tmpfiles.d/mushroom.conf").read_text(encoding="utf-8").strip()
        self.assertEqual(tmpfiles, "d /dev/shm/mushroom-1000 0700 pi pi -")

    def test_migration_uses_sqlite_online_backup(self):
        guide = (ROOT / "deploy/MIGRATION.md").read_text(encoding="utf-8")
        self.assertIn(".backup", guide)
        self.assertNotIn("cp /home/pi/mushroom/data/mushroom.db", guide)

    def test_controller_state_dir_env(self):
        fake_modules = {
            "gpiozero": types.SimpleNamespace(OutputDevice=object),
            "board": types.SimpleNamespace(D18=18),
            "neopixel": types.SimpleNamespace(NeoPixel=object),
            "adafruit_dht": types.ModuleType("adafruit_dht"),
            "spidev": types.ModuleType("spidev"),
            "serial": types.ModuleType("serial"),
            "sensor.sensor_data": types.SimpleNamespace(SensorData=object),
            "tapo_plug": types.SimpleNamespace(TapoHumidifier=object),
            "ai.predictor": types.SimpleNamespace(get_current_stage=lambda: "생육"),
            "camera.capture": types.SimpleNamespace(CameraCapture=None),
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(sys.modules, fake_modules), \
                 mock.patch.dict(os.environ, {"MUSHROOM_STATE_DIR": tmp}):
                sys.modules.pop("controller", None)
                import controller
                reload(controller)
                self.assertEqual(controller.STATUS_FILE, Path(tmp) / "status.json")
                self.assertEqual(controller.MANUAL_FILE, Path(tmp) / "manual_control.json")
            sys.modules.pop("controller", None)

    def test_app_server_proxy_fix_preserves_https_photo_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / "state"
            state_dir.mkdir()
            (state_dir / "status.json").write_text("{}", encoding="utf-8")

            day_dir = Path(tmp) / "data/images/2026-01-01"
            day_dir.mkdir(parents=True)
            (day_dir / "000001.jpg").write_bytes(b"jpg")

            db_path = Path(tmp) / "data/mushroom.db"
            import mushroom_db
            with mushroom_db.database(db_path) as db:
                db.execute(
                    "INSERT INTO image_log(ts, path) VALUES (?, ?)",
                    ("2026-01-01T00:00:01+09:00", "data/images/2026-01-01/000001.jpg"),
                )
                db.commit()

            with mock.patch.dict(os.environ, {"MUSHROOM_STATE_DIR": str(state_dir), "TRUST_PROXY": "1"}):
                sys.modules.pop("app_server", None)
                import app_server
                reload(app_server)
                self.assertEqual(app_server.STATUS_FILE, str(state_dir / "status.json"))
                self.assertEqual(app_server.MANUAL_FILE, str(state_dir / "manual_control.json"))

                with mock.patch.object(app_server, "BASE_DIR", tmp), \
                     mock.patch.object(app_server, "safe_image", return_value=day_dir / "000001.jpg"):
                    client = app_server.app.test_client()
                    headers = {"Host": "farm.example.com", "X-Forwarded-Proto": "https"}
                    status_res = client.get("/api/status", headers=headers)
                    images_res = client.get("/api/images?limit=1", headers=headers)
                    self.assertEqual(status_res.status_code, 200)
                    self.assertEqual(
                        status_res.json["camera_image_url"],
                        "https://farm.example.com/api/camera/20260101_000001.jpg",
                    )
                    self.assertEqual(images_res.status_code, 200)
                    self.assertEqual(
                        images_res.json["images"][0]["url"],
                        "https://farm.example.com/api/camera/20260101_000001.jpg",
                    )
            sys.modules.pop("app_server", None)


if __name__ == "__main__":
    unittest.main()
