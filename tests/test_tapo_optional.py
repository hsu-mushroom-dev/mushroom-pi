"""가습기 플러그가 없어도 제어가 멈추지 않는지 확인. Pi 없이 PC에서 실행:
python -m unittest discover -s tests
"""
import asyncio
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock


class FakeDevice:
    def __init__(self):
        self.calls, self.fail = [], False
        self.device_on = False

    async def _do(self, name):
        if self.fail:
            raise OSError("unreachable")
        self.calls.append(name)

    async def on(self):
        await self._do("on")
        self.device_on = True

    async def off(self):
        await self._do("off")
        self.device_on = False

    async def get_device_info(self):
        await self._do("조회")
        return types.SimpleNamespace(device_on=self.device_on)


class FakeNetwork:
    """client.p110() 동작: 정상 / 연결 거부 / 무응답"""
    mode, device = "ok", None


class FakeClient:
    def __init__(self, *_):
        pass

    async def p110(self, _ip):
        if FakeNetwork.mode == "refused":
            raise OSError("unreachable")
        if FakeNetwork.mode == "hang":
            await asyncio.Future()
        return FakeNetwork.device


def fake(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    return m


FAKES = {
    "flask": fake("flask", Flask=mock.Mock(return_value=types.SimpleNamespace(
        after_request=lambda f: f, route=lambda *args, **kwargs: lambda func: func)),
        jsonify=lambda data: data, request=None, send_from_directory=None),
    "camera.capture": fake("camera.capture", CameraCapture=None),
    "tapo": fake("tapo", ApiClient=FakeClient),
    "dotenv": fake("dotenv", load_dotenv=lambda: None),
    "gpiozero": fake("gpiozero", OutputDevice=mock.MagicMock()),
    "board": fake("board", D18=18),
    "neopixel": fake("neopixel", NeoPixel=mock.MagicMock()),
    "sensor": fake("sensor"),
    "sensor.sensor_data": fake("sensor.sensor_data", SensorData=object),
    "ai": fake("ai"),
    "ai.predictor": fake("ai.predictor", get_stage_decision=lambda: ("생육", "model")),
}
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with mock.patch.dict(sys.modules, FAKES):
    import app_server
    import controller
    import tapo_plug


class TapoOptionalTest(unittest.TestCase):
    def setUp(self):
        FakeNetwork.mode, FakeNetwork.device = "ok", FakeDevice()
        self.clock = 1000.0
        # time 모듈 자체를 바꾸면 asyncio의 시계도 멈추므로 tapo_plug 안의 이름만 바꾼다
        p = mock.patch.object(tapo_plug, "time", types.SimpleNamespace(monotonic=lambda: self.clock))
        p.start()
        self.addCleanup(p.stop)
        self.ctrl = controller.MushroomController()

    def apply(self, humidifier, fan=False):
        self.ctrl.apply(controller.ActuatorState(humidifier=humidifier, fan=fan))

    def test_normal_only_sends_changes(self):
        self.ctrl.setup()
        for want in (True, True, False, False):
            self.apply(want)
        self.assertEqual(FakeNetwork.device.calls, ["off", "on", "off"])

    def test_missing_plug_does_not_stop_startup_or_fan(self):
        FakeNetwork.mode = "refused"
        self.ctrl.setup()
        self.apply(True, fan=True)
        self.ctrl._devices["fan"].on.assert_called()
        self.assertFalse(self.ctrl.humidifier_available)
        self.assertFalse(self.ctrl.humidifier_on)
        self.ctrl.cleanup()

    def test_silent_plug_times_out(self):
        FakeNetwork.mode = "hang"
        with mock.patch.object(tapo_plug, "TIMEOUT_SEC", 0):
            self.ctrl.setup()
        self.assertFalse(self.ctrl.humidifier_available)

    def test_reconnects_after_retry_interval(self):
        FakeNetwork.mode = "refused"
        self.ctrl.setup()
        FakeNetwork.mode = "ok"
        self.clock += tapo_plug.RETRY_SEC - 1
        self.apply(True)
        self.assertFalse(self.ctrl.humidifier_available)
        self.clock += 1
        self.apply(True)
        self.assertTrue(self.ctrl.humidifier_on)

    def test_lost_while_running_then_recovers(self):
        self.ctrl.setup()
        self.apply(True)
        FakeNetwork.device.fail = True
        self.apply(False)
        self.assertFalse(self.ctrl.humidifier_available)
        FakeNetwork.device.fail = False
        self.clock += tapo_plug.RETRY_SEC
        self.apply(True)
        self.assertTrue(self.ctrl.humidifier_on)

    def test_cleanup_reconnects_after_failed_off(self):
        self.ctrl.setup()
        self.apply(True)
        FakeNetwork.device.fail = True
        self.apply(False)
        FakeNetwork.device = FakeDevice()
        self.ctrl.cleanup()
        self.assertEqual(FakeNetwork.device.calls, ["off"])

    def test_cleanup_after_on_timeout_warns_if_reconnect_fails(self):
        self.ctrl.setup()
        with mock.patch.object(FakeNetwork.device, "on", side_effect=asyncio.TimeoutError):
            self.apply(True, fan=True)
        FakeNetwork.mode = "refused"
        fan = self.ctrl._devices["fan"]
        fan.reset_mock()
        with mock.patch("builtins.print") as output:
            self.ctrl.cleanup()
        self.assertIn("가습기가 켜져 있을 수", str(output.call_args_list))
        fan.off.assert_called_once()
        self.ctrl._led.fill.assert_called_with((0, 0, 0))

    def test_cleanup_skips_network_when_off(self):
        self.ctrl.setup()
        self.apply(True)
        self.apply(False)
        self.clock += 60
        with mock.patch.object(FakeClient, "p110") as connect:
            self.ctrl.cleanup()
        connect.assert_not_called()
        self.assertEqual(FakeNetwork.device.calls, ["off", "on", "off"])

    def test_checks_every_thirty_seconds_and_corrects_external_changes(self):
        self.ctrl.setup()
        device = FakeNetwork.device
        device.device_on = True
        for _ in range(4):
            self.clock += 6
            self.apply(False)
        self.assertEqual(device.calls, ["off"])
        self.clock += 6
        self.apply(False)
        self.assertEqual(device.calls, ["off", "조회", "off"])
        self.apply(True)
        device.device_on = False
        self.clock += 30
        self.apply(True)
        self.assertEqual(device.calls[-2:], ["조회", "on"])
        self.assertTrue(device.device_on)
        self.clock += 30
        self.apply(True)
        self.apply(True)
        self.assertEqual(device.calls[-2:], ["on", "조회"])

    def test_query_timeout_disconnects_and_cleanup_retries(self):
        self.ctrl.setup()
        self.apply(True)
        self.clock += 30
        with mock.patch.object(tapo_plug, "TIMEOUT_SEC", 0):
            self.apply(True, fan=True)
        self.assertFalse(self.ctrl.humidifier_available)
        self.ctrl.cleanup()
        self.assertFalse(FakeNetwork.device.device_on)

    def test_status_reports_real_state(self):
        result = controller.ControlResult("생육단계", controller.ControlStatus.OK,
                                          controller.ActuatorState(humidifier=True))
        result.stage_source = "date_limit"
        result.alerts = ["온도", "습도", "조도"]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "status.json")
            with mock.patch.object(controller, "STATUS_FILE", path):
                controller.save_status(20, 90, 900, 0, "생육단계", result, False, False)
            with mock.patch.object(app_server, "STATUS_FILE", path), \
                    mock.patch.object(app_server, "get_latest_camera_image_url", return_value=None):
                response = app_server.status()
            self.assertEqual(response["stage_source"], "date_limit")
            self.assertIs(response["humidifier_available"], False)
            self.assertEqual(response["status_reasons"], ["가습기 플러그 연결 안 됨", "온도", "습도"])
            with open(path, encoding="utf-8") as f:
                status = json.load(f)
        self.assertFalse(status["humidifier"])
        self.assertFalse(status["humidifier_available"])
        self.assertIn("가습기 플러그 연결 안 됨", status["alerts"])

    def test_manual_reason_follows_sensor_and_plug_warnings(self):
        warnings = ["온도 센서 읽기 실패", "습도 센서 읽기 실패", "가습기 플러그 연결 안 됨"]
        for alerts in ([], warnings[:1], warnings):
            data = {"mode": "manual", "system_status": "주의", "alerts": alerts}
            with mock.patch.object(app_server.os.path, "exists", return_value=True), \
                    mock.patch("builtins.open", mock.mock_open(read_data=json.dumps(data))), \
                    mock.patch.object(app_server, "get_latest_camera_image_url", return_value=None):
                self.assertEqual(app_server.status()["status_reasons"],
                                 (alerts + ["수동 모드 사용 중"])[:3])

    def test_status_keeps_late_plug_alert_from_old_controller(self):
        data = {"alerts": ["온도", "습도", "조도", "가습기 플러그 연결 안 됨"],
                "humidifier_available": False}
        with mock.patch.object(app_server.os.path, "exists", return_value=True), \
                mock.patch("builtins.open", mock.mock_open(read_data=json.dumps(data))), \
                mock.patch.object(app_server, "get_latest_camera_image_url", return_value=None):
            response = app_server.status()
        self.assertEqual(response["status_reasons"], ["온도", "습도", "가습기 플러그 연결 안 됨"])

    def test_status_defaults_for_missing_old_and_broken_files(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(app_server, "STATUS_FILE", os.path.join(d, "status.json")), \
                mock.patch.object(app_server, "get_latest_camera_image_url", return_value=None):
            missing = app_server.status()
            self.assertEqual(missing["system_status"], "대기")
            self.assertIs(missing["humidifier_available"], False)
            self.assertEqual(missing["status_reasons"], [])
            with open(app_server.STATUS_FILE, "w", encoding="utf-8") as f:
                json.dump({"growth_stage": "수확"}, f)
            old = app_server.status()
            self.assertIsNone(old["stage_source"])
            self.assertEqual(old["growth_stage"], "수확단계")
            self.assertIs(old["humidifier_available"], True)
            self.assertEqual(old["status_reasons"], [])
            with mock.patch("builtins.open", side_effect=OSError):
                broken, code = app_server.status()
            self.assertEqual(code, 500)
            self.assertEqual(set(broken), {"error"})


if __name__ == "__main__":
    unittest.main()
