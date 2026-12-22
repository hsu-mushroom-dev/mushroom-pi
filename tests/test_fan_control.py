"""환기팬 제어 회귀 테스트. 실제 GPIO와 시간을 사용하지 않는다."""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from config import FAN_FAILURE_INTERVAL_SECONDS, FAN_HYSTERESIS_PPM
from test_tapo_optional import controller


class FanControlTest(unittest.TestCase):
    def setUp(self):
        clock = SimpleNamespace(monotonic=lambda: self.now, strftime=time.strftime)
        self.enterContext(patch.object(controller, "time", clock))
        self.ctrl = controller.MushroomController(use_gpio=False)
        self.stage = "생육"
        self.enterContext(patch.object(controller, "get_stage_decision",
                                       lambda: (self.stage, "model")))
        self.data = SimpleNamespace(temperature=18, humidity=90, lux=None,
                                    co2=None, timestamp=1000)
        self.low = 1500 - FAN_HYSTERESIS_PPM

    def check(self, seconds, ppm, expected, manual=None):
        self.now = seconds
        self.data.co2 = ppm
        result = self.ctrl.evaluate(self.data, manual or {})
        self.assertIs(result.actuator.fan, expected)
        self.assertIs(self.ctrl._fan_on, expected)
        self.assertIn("환기팬 " + ("ON" if expected else "OFF"), result.actions)
        return result

    def test_thresholds_and_first_start(self):
        self.check(0, 1500, False)
        self.check(0, 1501, True)
        self.check(59, self.low, True)
        self.check(60, 1500, True)
        self.check(61, self.low + 1, True)
        self.check(62, self.low, False)
        self.check(121, 1501, False)
        self.check(122, 1501, True)

    def test_danger_bypasses_off_delay_only_above_limit(self):
        self.check(0, 1600, True)
        self.check(60, 1000, False)
        warning = self.check(61, 2500, False)
        self.assertEqual(warning.status, controller.ControlStatus.WARNING)
        danger = self.check(62, 2501, True)
        self.assertEqual(danger.status, controller.ControlStatus.DANGER)
        self.check(63, 800, True)

    def test_failure_holds_then_stays_off_until_recovery(self):
        self.check(0, 1600, True)
        cutoff = 100 + FAN_FAILURE_INTERVAL_SECONDS
        for t in (100, 100, 106, cutoff - 1):
            result = self.check(t, None, True)
            self.assertIn("CO2 센서 읽기 실패", result.alerts)
        for t in range(cutoff, cutoff + 3600, FAN_FAILURE_INTERVAL_SECONDS):
            self.check(t, None, False)
        self.check(cutoff + 3600, 1600, True)
        self.check(cutoff + 3700, None, True)
        self.check(cutoff + 3701, 900, False)

    def test_failure_from_boot(self):
        self.check(0, None, False)
        self.check(60, None, False)
        self.check(120, None, False)
        self.check(121, 2600, True)

    def test_manual_and_auto_on_same_measurement(self):
        self.ctrl.use_gpio = True
        fan = Mock(value=False)
        fan.on.side_effect = lambda: setattr(fan, "value", True)
        fan.off.side_effect = lambda: setattr(fan, "value", False)
        self.ctrl._devices["fan"] = fan
        self.ctrl._led = Mock()
        self.ctrl._tapo_humidifier.apply = AsyncMock()
        for t, manual, expected in [
            (0, {}, True), (1, {"fan": False}, False),
            (20, {"fan": False}, False), (20, {}, False), (61, {}, True),
        ]:
            result = self.check(t, 1600, expected, manual)
            self.ctrl.apply(result.actuator)
            self.assertIs(fan.value, self.ctrl._fan_on)
        self.check(62, 900, False, {"fan": False})
        self.check(63, 900, True, {"fan": True})
        self.check(63, 900, True)
        self.check(123, 900, False)

    def test_stage_change_and_harvest_equal_limits(self):
        self.check(0, 1300, False)
        self.stage = "발생"
        self.check(0, 1300, True)
        self.stage = "생육"
        self.check(60, 1300, False)
        self.stage = "수확"
        self.check(61, 1100, False)
        result = self.check(62, 1101, True)
        self.assertEqual(result.status, controller.ControlStatus.DANGER)
        self.check(122, 1100, True)
        self.check(123, 1100 - FAN_HYSTERESIS_PPM, False)

    def test_hour_near_limit(self):
        previous = False
        switches = 0
        for t in range(0, 3600, 6):
            ppm = 1580 if t % 12 == 0 else 1420
            self.data.timestamp = 1000 + t
            fan = self.check(t, ppm, True).actuator.fan
            switches += fan != previous
            previous = fan
        self.assertEqual(switches, 1)
