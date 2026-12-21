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

    async def _do(self, name):
        if self.fail:
            raise OSError("unreachable")
        self.calls.append(name)

    async def on(self):
        await self._do("on")

    async def off(self):
        await self._do("off")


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
            await asyncio.sleep(60)
        return FakeNetwork.device


def fake(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    return m


FAKES = {
    "tapo": fake("tapo", ApiClient=FakeClient),
    "dotenv": fake("dotenv", load_dotenv=lambda: None),
    "gpiozero": fake("gpiozero", OutputDevice=mock.MagicMock()),
    "board": fake("board", D18=18),
    "neopixel": fake("neopixel", NeoPixel=mock.MagicMock()),
    "sensor": fake("sensor"),
    "sensor.sensor_data": fake("sensor.sensor_data", SensorData=object),
    "ai": fake("ai"),
    "ai.predictor": fake("ai.predictor", get_current_stage=lambda: "생육단계",
                         capture_and_predict=lambda: None),
}
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
with mock.patch.dict(sys.modules, FAKES):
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
        with mock.patch.object(tapo_plug, "TIMEOUT_SEC", 0.05):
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

    def test_status_reports_real_state(self):
        result = controller.ControlResult("생육단계", controller.ControlStatus.OK,
                                          controller.ActuatorState(humidifier=True))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "status.json")
            with mock.patch.object(controller, "STATUS_FILE", path):
                controller.save_status(20, 90, 900, 0, "생육단계", result, False, False)
            with open(path, encoding="utf-8") as f:
                status = json.load(f)
        self.assertFalse(status["humidifier"])
        self.assertFalse(status["humidifier_available"])
        self.assertIn("가습기 플러그 연결 안 됨", status["alerts"])


if __name__ == "__main__":
    unittest.main()
