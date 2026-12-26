"""
센서 데이터 -> 환경 판단 -> 장치 제어
AI 모델로 단계(발생/생육/수확)를 받아
단계별 profile을 기준으로 모듈 제어
"""
from concurrent.futures import ThreadPoolExecutor, wait
import os
from pathlib import Path
import signal
from control_state import active_manual, write_json
import time
from gpiozero import OutputDevice
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from sensor.sensor_data import SensorData
from mushroom_db import SensorLogger
from alerts import AlertMonitor
from config import (MUSHROOM_PROFILES, PinConfig, RELAY_ACTIVE_LOW,
                    FAN_HYSTERESIS_PPM, FAN_MIN_INTERVAL_SECONDS, FAN_FAILURE_INTERVAL_SECONDS,
                    TEMP_DANGER_MARGIN, HUMI_DANGER_MARGIN)
import board 
import neopixel
from tapo_plug import TapoHumidifier
import asyncio
from ai.predictor import get_current_stage
from camera.capture import CameraCapture

#우선순위
_STATUS_ORDER = ["정상", "주의", "위험"]

_BASE_DIR = Path(__file__).resolve().parent
_STATE_DIR = Path(os.getenv("MUSHROOM_STATE_DIR") or _BASE_DIR)
STATUS_FILE = _STATE_DIR / "status.json"
MANUAL_FILE = _STATE_DIR / "manual_control.json"

class ControlStatus(Enum):
    OK = "정상"
    WARNING = "주의"
    DANGER = "위험"

def _escalate(current: ControlStatus, new: ControlStatus) -> ControlStatus:
    if _STATUS_ORDER.index(new.value) > _STATUS_ORDER.index(current.value):
        return new
    return current


def load_manual_control() -> dict:
    return active_manual(MANUAL_FILE, time.time())


@dataclass
class ActuatorState:
    humidifier : bool = False
    fan        : bool = False
    led        : bool = False

    def summary(self) -> str:
        def s(v): return "ON " if v else "OFF"
        return (
            f"가습기={s(self.humidifier)} 환기팬={s(self.fan)} LED={s(self.led)}"
        )

@dataclass
class ControlResult:
    stage     : str
    status    : ControlStatus
    actuator  : ActuatorState
    alerts    : list[str] = field(default_factory=list)
    actions   : list[str] = field(default_factory=list)
    timestamp : float     = field(default_factory=time.time)
    manual_mode: bool = False
    manual_until: Optional[float] = None

    def print_report(self):
        print(f"\n{'-'*50}")
        print(f"[{time.strftime('%H:%M:%S')}] 단계: {self.stage} |  제어 상태: {self.status.value}")
        print(f"------------------------------")
        for a in self.alerts:  print(f" {a}")
        for a in self.actions:  print(f" -> {a}")
        print(f"------------------------------")
        print(f" {self.actuator.summary()}")
        print(f"{'-'*50}")

class MushroomController:

    def __init__(self, mushroom: str ="느타리", use_gpio: bool =True):
        if mushroom not in MUSHROOM_PROFILES:
            raise ValueError(f"지원 프로파일: {list(MUSHROOM_PROFILES.keys())}")
        self._mushroom_profile = MUSHROOM_PROFILES[mushroom]
        self._alerts = AlertMonitor(self._mushroom_profile)
        self._mushroom_name    = mushroom
        self.use_gpio          = use_gpio
        self._devices          = {}
        self._led_on = None
        self._fan_on = False
        self._fan_last_switch = None
        self._fan_min_interval = FAN_MIN_INTERVAL_SECONDS
        self._co2_failed_since = None
        self._tapo_humidifier = TapoHumidifier()
    
    #현재 단계
    def _current_stage_name(self) -> str:
        return get_current_stage()

    #GPIO/LED/가습기 초기화
    def setup(self) -> None:
        if self.use_gpio:
            self._devices = {
                "fan"       : OutputDevice(PinConfig.FAN,        active_high=not RELAY_ACTIVE_LOW, initial_value=False),
            }
        self._led = neopixel.NeoPixel(
            board.D18,
            144,
            brightness=0.15,
            auto_write=True 
        )
        # 플러그가 없어도 계속 진행한다 (tapo_plug.py가 주기적으로 재시도)
        asyncio.run(self._tapo_humidifier.setup())
        print(f"[Controller] 초기화 완료 ({self._mushroom_name})")

    #센서 데이터 통합 판단
    def evaluate(self, data: SensorData, manual=None) -> ControlResult:
        stage    = self._current_stage_name()
        p        = self._mushroom_profile[stage]
        actuator = ActuatorState()
        alerts   = []
        actions  = []
        status   = ControlStatus.OK
  

        s1 = self._evaluate_temperature(data.temperature, p, alerts, actions)
        s2 = self._evaluate_humidity   (data.humidity,    p, actuator, alerts, actions)
        s3 = self._evaluate_light      (data.lux,         p, actuator, alerts, actions)
        if manual is None:
            manual = load_manual_control()
        s4 = self._evaluate_co2(data.co2, p, actuator, alerts, actions, manual)

        for s in (s1, s2, s3, s4):
            status = _escalate(status, s)
        if manual:
            actuator = ActuatorState(humidifier=manual.get("humidifier") is True,
                                     fan=actuator.fan,
                                     led=manual.get("led") is True)
            actions.append("수동 제어 모드 적용")
            status = _escalate(status, ControlStatus.WARNING)

        return ControlResult(stage=stage, status=status,
                             manual_mode=bool(manual), manual_until=manual.get("manual_until"),
                             timestamp=data.timestamp,
                             actuator=actuator, alerts=alerts, actions=actions)

    #온도
    def _evaluate_temperature(self, temp, p, alerts, actions) -> ControlStatus:
        if temp is None:
            alerts.append("온도 센서 읽기 실패")
            return ControlStatus.WARNING

        if temp < p["temp_min"]:
            if temp < p["temp_min"] - TEMP_DANGER_MARGIN:
                alerts.append(f"온도 위험 저하: {temp:.1f}C (기준 {p['temp_min']}C)")
                return ControlStatus.DANGER
            alerts.append(f"온도 낮음: {temp:.1f}C (기준 {p['temp_min']}C)")
            return ControlStatus.WARNING
        elif temp > p["temp_max"]:
            if temp > p["temp_max"] + TEMP_DANGER_MARGIN:
                alerts.append(f"온도 위험 과열: {temp:.1f}C (기준 {p['temp_max']}C)")
                return ControlStatus.DANGER
            alerts.append(f"온도 높음: {temp:.1f}C (기준 {p['temp_max']}C)")
            return ControlStatus.WARNING
        actions.append(f"온도 정상 ({temp:.1f}C)")
        return ControlStatus.OK

    #습도
    def _evaluate_humidity(self, humi, p, actuator, alerts, actions) -> ControlStatus:
        if humi is None:
            alerts.append("습도 센서 읽기 실패")
            return ControlStatus.WARNING

        if humi < p["humi_min"]:
            actuator.humidifier = True
            actions.append(f"가습기 ON ({humi:.1f}% < {p['humi_min']}%)")
            if humi < p["humi_min"] - HUMI_DANGER_MARGIN:
                alerts.append(f"습도 부족: {humi:.1f}%")
                return ControlStatus.DANGER
            return ControlStatus.WARNING

        elif humi > p["humi_max"]:
            return ControlStatus.WARNING
        actions.append(f"습도 정상 ({humi:.1f}%)")
        return ControlStatus.OK
        

    #조도
    def _evaluate_light(self, lux, p, actuator, alerts, actions) -> ControlStatus:
        """
        if lux is None:
            alerts.append("조도 센서 읽기 실패")
            return ControlStatus.WARNING
        """
        lux_mode = p.get("lux_mode","off")
        hour     = int(time.strftime("%H"))
        minute   = int(time.strftime("%M"))
        
        #밤 시간 및 off 상태에서 led OFF
        
        if lux_mode == "off" or not (8 <= hour < 20):
            actuator.led = False
            
            return ControlStatus.OK
        
        #1시간 마다 10분 ON
        if lux_mode == "flash10":
            if minute < 10:
                actuator.led = True
                #actions.append(f"LED ON (발생 조명 10분)")
            else:
                actuator.led = False
                #actions.append(f"LED OFF (발생 조명 대기)")
            return ControlStatus.OK

        if lux_mode == "flash20":
            if minute < 20:
                actuator.led = True
                #actions.append(f"LED ON (생육 조명 20분)")
            else:
                actuator.led = False
                #actions.append(f"LED OFF (생육 조명 대기)")
            return ControlStatus.OK

        return ControlStatus.OK
    
    #이산화탄소
    def _evaluate_co2(self, co2, p, actuator, alerts, actions, manual=None) -> ControlStatus:
        now = time.monotonic()
        if co2 is not None:
            self._co2_failed_since = None
        elif self._co2_failed_since is None:
            self._co2_failed_since = now

        # 수동 명령도 최종 출력이 바뀔 때만 유지 시간을 다시 잰다.
        fan = self._fan_on
        if manual:
            fan = manual.get("fan") is True
        elif co2 is None:
            # 일시 오류는 현재 상태를 유지하고, 장기 장애는 팬을 끈 채 sensor_fail 경고로 알린다.
            if now - self._co2_failed_since >= FAN_FAILURE_INTERVAL_SECONDS:
                fan = False
        elif co2 > p["co2_danger"]:
            fan = True
        elif (self._fan_last_switch is None or
              now - self._fan_last_switch >= self._fan_min_interval):
            if co2 > p["co2_max"]:
                fan = True
            elif co2 <= p["co2_max"] - FAN_HYSTERESIS_PPM:
                fan = False

        if fan != self._fan_on:
            self._fan_on = fan
            self._fan_last_switch = now
        actuator.fan = fan
        actions.append(f"환기팬 {'ON' if fan else 'OFF'}")

        if co2 is None:
            alerts.append("CO2 센서 읽기 실패")
            return ControlStatus.WARNING

        if co2 > p["co2_danger"]:
            alerts.append(f"CO2 위험: {co2} ppm")
            return ControlStatus.DANGER

        elif co2 > p["co2_max"]:
            actions.append(f"CO2 높음 ({co2} ppm > {p['co2_max']})")
            return ControlStatus.WARNING

        actions.append(f"CO2 정상 ({co2} ppm)")
        return ControlStatus.OK

    #GPIO
    def apply(self, actuator: ActuatorState) -> None:
        if not self.use_gpio:
            return
        if actuator.fan:
            self._devices["fan"].on()
        else:
            self._devices["fan"].off()
        color = (0,40,0) if actuator.led else (0,0,0)
        self._led.fill(color)
        self._led_on = any(color)
            
        asyncio.run(self._tapo_humidifier.apply(actuator.humidifier))

    def record_sensors(self, logger, data, result):
        try:
            fan = self._devices["fan"].value if self.use_gpio else None
        except Exception as exc:
            print(f"[fan] 출력 상태 조회 실패: {exc}")
            fan = None
        humidifier = self.humidifier_on if self.humidifier_available else None
        logger.record(data, result, fan, self._led_on, humidifier)
        self._alerts.record(data, result.stage, logger.path)

    #가습기 플러그 연결 여부와 실제 전원 상태
    @property
    def humidifier_available(self) -> bool:
        return self._tapo_humidifier.available

    @property
    def humidifier_on(self) -> bool:
        return self._tapo_humidifier.is_on

    #전체 OFF
    def all_off(self):
        if self.use_gpio:
            for d in self._devices.values():
                d.off()
 
    def cleanup(self):
        self.all_off()
        for d in self._devices.values():
            d.close()
        self._led.fill((0, 0, 0))
        asyncio.run(self._tapo_humidifier.cleanup())
        print("[Controller]  정리 완료")


def save_status(temp, humi, co2, lux, stage, result=None,
                humidifier_on=None, humidifier_available=True):
    if result is not None:
        system_status = result.status.value
        humidifier = result.actuator.humidifier
        fan = result.actuator.fan
        led = result.actuator.led
        alerts = list(result.alerts)
        actions = result.actions
    else:
        system_status = "정상"
        humidifier = False
        fan = False
        led = False
        alerts = []
        actions = []

    # 요청한 값이 아니라 플러그의 실제 상태를 알린다
    if humidifier_on is not None:
        humidifier = humidifier_on
    if not humidifier_available:
        humidifier = False
        alerts.insert(0, "가습기 플러그 연결 안 됨")

    status = {
        "temperature": temp,
        "humidity": humi,
        "co2": co2,
        "light": lux,
        "growth_stage": stage,

        "system_status": system_status,
        "disease_status": "정상",

        "humidifier": humidifier,
        "humidifier_available": humidifier_available,
        "fan": fan,
        "cooler": False,
        "led": led,

        "alerts": alerts,
        "actions": actions,
        "timestamp": result.timestamp if result else time.time(),
        "mode": "manual" if result and result.manual_mode else "auto",
        "manual_until": result.manual_until if result and result.manual_mode else None,
    }
    write_json(STATUS_FILE, status)


def read_sensor(sensor, failure):
    try:
        return sensor.read()
    except Exception as exc:
        print(f"[{type(sensor).__name__}] 읽기 실패: {exc}")
        return failure


def apply_and_publish(ctrl, data, manual, logger=None):
    result = ctrl.evaluate(data, manual)
    result.print_report()
    ctrl.apply(result.actuator)
    if logger is not None:
        ctrl.record_sensors(logger, data, result)
    try:
        save_status(data.temperature, data.humidity, data.co2, data.lux,
                    result.stage, result, ctrl.humidifier_on, ctrl.humidifier_available)
    except OSError as exc:
        print(f"[status] 저장 실패: {exc}")


def check_command(ctrl, data, applied):
    current = load_manual_control()
    if current != applied:
        apply_and_publish(ctrl, data, current)
    return current


def wait_for_commands(ctrl, data, applied, stopping=lambda: False):
    # 센서 주기는 다시 시작하지 않는다. 마지막 확인 후에만 다음 측정으로 넘어간다.
    deadline = time.monotonic() + 6
    while not stopping():
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.5, remaining))
        if stopping():
            return
        applied = check_command(ctrl, data, applied)
        if time.monotonic() >= deadline:
            return applied


def read_measurement(dht, cds, co2):
    temp, humi = read_sensor(dht, (None, None))
    lux, raw = read_sensor(cds, (None, None))
    co2_val = read_sensor(co2, None)
    return SensorData(temperature=temp, humidity=humi, lux=lux, lux_raw=raw, co2=co2_val)


def control_loop(ctrl, dht, cds, co2, logger, stopping=lambda: False):
    data = None
    applied = {}
    # 실행 중인 읽기가 끝나야 executor를 나가고 센서를 정리할 수 있다.
    with ThreadPoolExecutor(max_workers=1) as reader:
        while not stopping():
            pending = reader.submit(read_measurement, dht, cds, co2)
            while not wait([pending], timeout=0.5).done:
                if stopping():
                    return
                if data is not None:
                    applied = check_command(ctrl, data, applied)
            if stopping():
                return
            data = pending.result()
            # 읽기가 끝나는 시점에 저장된 명령도 새 측정에 반영한다.
            applied = load_manual_control()
            apply_and_publish(ctrl, data, applied, logger)
            applied = wait_for_commands(ctrl, data, applied, stopping)


def run_controller(ctrl, dht, cds, co2):
    sensors = (("dht", dht), ("cds", cds), ("co2", co2))
    stopping = False

    def request_stop(signum, frame):
        nonlocal stopping
        stopping = True

    previous = {sig: signal.signal(sig, request_stop)
                for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        run_sensors(ctrl, sensors, lambda: stopping)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def run_sensors(ctrl, sensors, stopping):
    try:
        for name, sensor in sensors:
            try:
                sensor.setup()
            except Exception as exc:
                print(f"[{name}] 초기화 실패: {exc}")

        print("시작")
        control_loop(ctrl, *(sensor for _, sensor in sensors), SensorLogger(), stopping)
    except KeyboardInterrupt:
        print("\n종료")
    finally:
        for name, sensor in sensors:
            try:
                sensor.cleanup()
            except Exception as exc:
                print(f"[{name}] 정리 실패: {exc}")
        ctrl.cleanup()


if __name__ == "__main__":
    from sensor.DHT11 import DHT11Sensor
    from sensor.CDS   import CdSSensor
    from sensor.MHZ14A import MHZ14ASensor
    
    
    #셋업 및 카메라 스레드
    ctrl = MushroomController(mushroom="느타리", use_gpio=True)
    ctrl.setup()
    camera = CameraCapture()
    camera.start()

    try:
        run_controller(ctrl, DHT11Sensor(), CdSSensor(), MHZ14ASensor())
    finally:
        camera.stop()
