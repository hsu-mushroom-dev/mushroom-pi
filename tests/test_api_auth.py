from concurrent.futures import ThreadPoolExecutor
import importlib
import os
from pathlib import Path
import sys
import threading
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest import mock

from api_auth import Sessions, command, api_headers
from control_state import active_manual, read_json, write_json
from test_tapo_optional import controller, FAKES

PASSWORD = "테스트용 비밀번호"


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.sessions = Sessions(PASSWORD)

    def test_disabled(self):
        for password in (None, "", "1234567"):
            sessions = Sessions(password)
            self.assertEqual(sessions.login(password)[1], 501)
            self.assertFalse(sessions.authorized("Bearer any"))

    def test_lock_and_expiry(self):
        with mock.patch("api_auth.time.time", return_value=100) as now:
            for code in [401] * 4 + [429]:
                self.assertEqual(self.sessions.login("wrong")[1], code)
            now.return_value = 399
            self.assertEqual(self.sessions.login(PASSWORD)[1], 429)
            now.return_value = 400
            result, code = self.sessions.login(PASSWORD)
            self.assertEqual(code, 200)
            self.assertEqual(result["expires_t"], 43600)
            token = result["token"]
            self.assertNotIn(token.encode(), self.sessions.tokens)
            self.assertTrue(self.sessions.authorized("Bearer " + token))
            now.return_value = 43600
            self.assertFalse(self.sessions.authorized("Bearer " + token))
            self.assertFalse(self.sessions.tokens)

    def test_cors(self):
        allowed = {"https://farm", "*"}
        for origin in (None, "*", "https://farm.example", "http://farm"):
            self.assertEqual(api_headers(origin, allowed, True), {"Cache-Control": "no-store"})
        headers = api_headers("https://farm", allowed, True)
        self.assertEqual(headers["Access-Control-Allow-Origin"], "https://farm")
        self.assertNotIn("Access-Control-Allow-Credentials", headers)
        self.assertIn("Authorization", headers["Access-Control-Allow-Headers"])
        self.assertIn("POST", headers["Access-Control-Allow-Methods"])


class ControlTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manual = Path(tmp.name, "manual.json")
        self.status = Path(tmp.name, "status.json")
        self.sessions = Sessions(PASSWORD)
        self.header = "Bearer " + self.sessions.login(PASSWORD)[0]["token"]

    def send(self, kind, **body):
        return command(self.sessions, self.header, kind, body, self.manual, self.status)

    def test_validation(self):
        for kind in ("control", "settings"):
            for header in ("", "Bearer fake", self.header.replace("Bearer", "Basic")):
                self.assertEqual(command(self.sessions, header, kind, {}, self.manual, self.status)[1], 401)
            self.assertEqual(self.send(kind)[1], 400)
        for value in (None, "false", 0, 1, [], {}):
            self.assertEqual(self.send("control", device="fan", value=value)[1], 400)
            for key in ("autoMode", "auto_mode"):
                self.assertEqual(self.send("settings", **{key: value})[1], 400)
        self.assertEqual(self.send("control", device="cooler", value=False)[1], 400)
        self.assertEqual(self.send("settings", auto_mode=False, autoMode=0)[1], 400)
        self.assertFalse(self.manual.exists())

    def test_concurrent_commands(self):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda d: self.send("control", device=d, value=True), ["led", "fan"]))
        self.assertEqual([r[1] for r in results], [200, 200])
        state = read_json(self.manual)
        self.assertTrue(state["fan"] and state["led"])
        self.assertFalse(state["humidifier"])

    def test_seed_and_extend(self):
        with mock.patch("control_state.time.time", return_value=100) as now:
            write_json(self.manual, dict(manual_mode=True, humidifier=True))
            write_json(self.status, dict(timestamp=70, led=True))
            self.send("control", device="fan", value=True)
            self.assertEqual(read_json(self.manual), dict(manual_mode=True, manual_until=1900,
                                                          led=True, fan=True, humidifier=False))
            now.return_value = 101
            self.send("control", device="fan", value=False)
            self.assertEqual(read_json(self.manual)["manual_until"], 1901)
            self.send("settings", auto_mode=True)
            result, code = self.send("settings", autoMode=False)
            self.assertEqual(result["request"], {"auto_mode": False})
            self.assertEqual(read_json(self.manual)["manual_until"], 1901)
            self.assertFalse(read_json(self.manual)["led"])

    def test_clock_rollback_limit(self):
        write_json(self.manual, dict(manual_mode=True, manual_until=1960))
        self.assertTrue(active_manual(self.manual, 100))
        self.assertFalse(active_manual(self.manual, 99))

    def test_slow_read_command_expiry_and_completion(self):
        ctrl, logger = mock.Mock(), mock.Mock()
        dht, cds, co2 = mock.Mock(), mock.Mock(), mock.Mock()
        cds.read.return_value = (1, 2)
        co2.read.return_value = 400
        expired = threading.Event()
        worker_ids, published = [], []
        clock = SimpleNamespace(time=lambda: self.now)
        self.now = 100

        def read():
            worker_ids.append(threading.get_ident())
            if len(worker_ids) == 2:
                write_json(self.manual, dict(manual_mode=True, manual_until=1900, fan=True))
                self.sent = time.monotonic()
                self.assertTrue(expired.wait(3))
                write_json(self.manual, dict(manual_mode=True, manual_until=3700, led=True))
            return 20, 90

        def evaluate(data, manual):
            self.assertIs(threading.current_thread(), threading.main_thread())
            return SimpleNamespace(actuator=manual, stage="생육", print_report=lambda: None)

        def publish(*args):
            self.assertIs(threading.current_thread(), threading.main_thread())
            manual = args[5].actuator
            published.append((manual.get("fan"), manual.get("led")))
            if manual.get("fan"):
                self.assertLess(time.monotonic() - self.sent, 1)
                self.now = 1900
            elif len(published) == 3:
                expired.set()

        dht.read.side_effect = read
        ctrl.evaluate.side_effect = evaluate
        with mock.patch.multiple(controller, MANUAL_FILE=self.manual, time=clock,
                                 SensorData=SimpleNamespace, save_status=publish,
                                 wait_for_commands=lambda c, d, a, stop: a):
            controller.control_loop(ctrl, dht, cds, co2, logger, lambda: len(published) >= 4)
        self.assertEqual(published, [(None, None), (True, None), (None, None), (None, True)])
        self.assertEqual(len(worker_ids), 2)
        self.assertEqual(len(set(worker_ids)), 1)
        self.assertNotIn(threading.get_ident(), worker_ids)
        self.assertEqual(ctrl.apply.call_count, 4)
        self.assertEqual(ctrl.record_sensors.call_count, 2)
        first, second = ctrl.record_sensors.call_args_list
        for call in ctrl.evaluate.call_args_list[:3]:
            self.assertIs(call.args[0], first.args[1])
        self.assertIsNot(first.args[1], second.args[1])

    def test_stop_during_first_read_waits_before_cleanup(self):
        for sig in (controller.signal.SIGINT, controller.signal.SIGTERM):
            ctrl, dht, cds, co2 = (mock.Mock() for _ in range(4))
            cds.read.return_value = (0, 0)
            order = []

            def read():
                controller.signal.getsignal(sig)(sig, None)
                time.sleep(0.6)
                order.append("read")
                return 20, 90

            dht.read.side_effect = read
            dht.cleanup.side_effect = lambda: order.append("cleanup")
            previous = controller.signal.getsignal(sig)
            with mock.patch.multiple(controller, SensorData=SimpleNamespace,
                                     SensorLogger=mock.Mock(), load_manual_control=mock.Mock()), \
                    mock.patch("builtins.print"):
                controller.run_controller(ctrl, dht, cds, co2)
                controller.load_manual_control.assert_not_called()
            self.assertIs(controller.signal.getsignal(sig), previous)
            self.assertEqual(order, ["read", "cleanup"])
            ctrl.apply.assert_not_called()

    def test_wait_and_expiry_without_api(self):
        ctrl = controller.MushroomController(use_gpio=False)
        data = SimpleNamespace(temperature=None, humidity=90, co2=400, lux=0, timestamp=100)
        write_json(self.manual, dict(manual_mode=True, fan=True))
        clock = SimpleNamespace(time=lambda: self.now, monotonic=lambda: self.now,
                                strftime=lambda _: "00")
        self.now = 100
        observations = []

        def sleep(delay):
            self.assertLessEqual(delay, 0.5)
            if self.now == 100:
                write_json(self.manual, dict(manual_mode=True, manual_until=1900,
                                             fan=True, led=True, humidifier=True))
            else:
                observations.append(read_json(self.status))
            self.now += delay

        clock.sleep = sleep
        with mock.patch.multiple(controller, MANUAL_FILE=self.manual, STATUS_FILE=self.status,
                                 time=clock, get_stage_decision=lambda: ("생육", "model")), mock.patch("builtins.print"):
            self.assertEqual(controller.load_manual_control(), {})
            controller.wait_for_commands(ctrl, data, {})
            self.assertEqual(self.now, 106)
            state = observations[0]
            self.assertEqual((state["mode"], state["manual_until"]), ("manual", 1900))
            self.assertTrue(state["fan"] and state["led"])
            self.assertFalse(state["humidifier"])
            self.assertEqual(state["timestamp"], 100)
            self.now = 1899.5
            controller.wait_for_commands(ctrl, data, controller.load_manual_control())
            state = read_json(self.status)
            self.assertEqual((state["mode"], state["manual_until"]), ("auto", None))
            self.assertFalse(state["fan"])
            self.assertEqual(state["timestamp"], 100)


try:
    import flask
except ImportError:
    flask = None


@unittest.skipUnless(flask, "Flask 미설치")
class FlaskTest(unittest.TestCase):
    def test_web(self):
        with TemporaryDirectory() as tmp, mock.patch.dict(os.environ, ADMIN_PASSWORD=PASSWORD,
                WEB_ORIGINS="https://farm, http://localhost:5173"), mock.patch.dict(
                    sys.modules, dotenv=FAKES["dotenv"]):
            sys.modules.pop("app_server", None)
            api = importlib.import_module("app_server")
            api.MANUAL_FILE = Path(tmp, "manual.json")
            api.STATUS_FILE = Path(tmp, "status.json")
            api.get_latest_camera_image_url = lambda: None
            client = api.app.test_client()
            origin = {"Origin": "https://farm"}
            url = "/api/control"
            pre = client.options(url, headers={**origin, "Access-Control-Request-Method": "POST"})
            self.assertIn("Authorization", pre.headers["Access-Control-Allow-Headers"])
            denied = client.get("/api/status", headers={"Origin": "https://farm.evil"})
            self.assertNotIn("Access-Control-Allow-Origin", denied.headers)
            self.assertEqual(denied.json["timestamp"], 0)
            self.assertIsNone(denied.json["temperature"])
            api.STATUS_FILE.write_bytes(b"{")
            for response, code in [(client.post(url, headers=origin), 401),
                                   (client.get("/api/missing", headers=origin), 404),
                                   (client.get("/api/status", headers=origin), 500)]:
                self.assertEqual(response.status_code, code)
                self.assertEqual(set(response.json), {"error"})
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], "https://farm")
                self.assertIn("Origin", response.vary)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            login = client.post("/api/auth/login", json={"password": PASSWORD})
            headers = {"Authorization": "Bearer " + login.json["token"]}
            res = client.post(url, headers=headers, json={"device": "led", "value": True})
            self.assertTrue(res.json["applied"])
            self.assertTrue(read_json(api.MANUAL_FILE)["led"])
            write_json(api.STATUS_FILE, {"mode": "manual", "manual_until": 1900, "timestamp": 100})
            status = client.get("/api/status").json
            self.assertEqual((status["mode"], status["manual_until"]), ("manual", 1900))
            res = client.post("/api/settings", headers=headers, json={"auto_mode": True})
            self.assertFalse(res.json["manual_mode"])
