"""
센서 데이터 -> 환경 판단 -> 장치 제어
AI 모델로 단계(발생/생육/수확)를 받아
단계별 profile을 기준으로 모듈 제어
"""
import json
import time
from gpiozero import OutputDevice
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from sensor.sensor_data import SensorData
from mushroom_db import SensorLogger
from config  import MUSHROOM_PROFILES, PinConfig, RELAY_ACTIVE_LOW
import board 
import neopixel
from tapo_plug import TapoHumidifier
import asyncio
from ai.predictor import get_current_stage, capture_and_predict
import threading

#우선순위
_STATUS_ORDER = ["정상", "주의", "위험"]

STATUS_FILE = "/home/pi/mushroom/status.json"
MANUAL_FILE = "/home/pi/mushroom/manual_control.json"

class ControlStatus(Enum):
    OK = "정상"
    WARNING = "주의"
    DANGER = "위험"

def _escalate(current: ControlStatus, new: ControlStatus) -> ControlStatus:
    if _STATUS_ORDER.index(new.value) > _STATUS_ORDER.index(current.value):
        return new
    return current


def load_manual_control() -> dict:
    try:
        with open(MANUAL_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {
            "manual_mode": False,
            "humidifier": False,
            "fan": False,
            "led": False,
        }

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
        self._mushroom_name    = mushroom
        self.use_gpio          = use_gpio
        self._devices          = {}
        self._led_on = None
        self._fan_on = False
        self._fan_last_switch = 0
        self._fan_min_interval = 0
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
    def evaluate(self, data: SensorData) -> ControlResult:
        stage    = self._current_stage_name()
        p        = self._mushroom_profile[stage]
        actuator = ActuatorState()
        alerts   = []
        actions  = []
        status   = ControlStatus.OK
  

        s1 = self._evaluate_temperature(data.temperature, p, alerts, actions)
        s2 = self._evaluate_humidity   (data.humidity,    p, actuator, alerts, actions)
        s3 = self._evaluate_light      (data.lux,         p, actuator, alerts, actions)
        s4 = self._evaluate_co2         (data.co2,         p, actuator, alerts, actions)

        for s in (s1, s2, s3, s4):
            status = _escalate(status, s)
        manual = load_manual_control()

        if manual.get("manual_mode", False):
            if "humidifier" in manual:
                actuator.humidifier = bool(manual["humidifier"])
            if "fan" in manual:
                actuator.fan = bool(manual["fan"])
            if "led" in manual:
                actuator.led = bool(manual["led"])

            actions.append("수동 제어 모드 적용")
            status = _escalate(status, ControlStatus.WARNING)

        return ControlResult(stage=stage, status=status,
                             manual_mode=bool(manual.get("manual_mode", False)),
                             actuator=actuator, alerts=alerts, actions=actions)

    #온도
    def _evaluate_temperature(self, temp, p, alerts, actions) -> ControlStatus:
        if temp is None:
            alerts.append("온도 센서 읽기 실패")
            return ControlStatus.WARNING

        if temp < p["temp_min"]:
            if temp < p["temp_min"] - 3:
                alerts.append(f"온도 위험 저하: {temp:.1f}C (기준 {p['temp_min']}C)")
                return ControlStatus.DANGER
            alerts.append(f"온도 낮음: {temp:.1f}C (기준 {p['temp_min']}C)")
            return ControlStatus.WARNING
        elif temp > p["temp_max"]:
            if temp > p["temp_max"] + 3:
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
            if humi < p["humi_min"] - 10:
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
    def _evaluate_co2(self, co2, p, actuator, alerts, actions) -> ControlStatus:

        if co2 is None:
            alerts.append("CO2 센서 읽기 실패")
            return ControlStatus.WARNING

        now = time.time()

        if co2 >= p["co2_max"]:
            if not self._fan_on and (now - self._fan_last_switch > self._fan_min_interval):
                self._fan_on = True
                self._fan_last_switch = now

        elif co2 < p["co2_max"]:
            if self._fan_on and (now - self._fan_last_switch > self._fan_min_interval):
                self._fan_on = False
                self._fan_last_switch = now
        
        actuator.fan = self._fan_on

        if co2 > p["co2_danger"]:
            alerts.append(f"CO2 위험: {co2} ppm")
            actions.append("환기팬  ON")
            return ControlStatus.DANGER

        elif co2 > p["co2_max"]:
            actions.append(f"환기팬 ON ({co2} ppm > {p['co2_max']})")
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
        "timestamp": time.time()
    }

    with open(STATUS_FILE, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
def read_sensor(sensor, failure):
    try:
        return sensor.read()
    except Exception as exc:
        print(f"[{type(sensor).__name__}] 읽기 실패: {exc}")
        return failure


def control_loop(ctrl, dht, cds, co2, logger):
    while True:
        temp, humi = read_sensor(dht, (None, None))
        lux, raw = read_sensor(cds, (None, None))
        co2_val = read_sensor(co2, None)
        data = SensorData(temperature=temp, humidity=humi, lux=lux, lux_raw=raw, co2=co2_val)
        result = ctrl.evaluate(data)
        result.print_report()
        ctrl.apply(result.actuator)
        ctrl.record_sensors(logger, data, result)
        try:
            save_status(
                temp=temp,
                humi=humi,
                co2=co2_val,
                lux=lux,
                stage=get_current_stage(),
                result=result,
                humidifier_on=ctrl.humidifier_on,
                humidifier_available=ctrl.humidifier_available
            )
        except OSError as exc:
            print(f"[status] 저장 실패: {exc}")
        time.sleep(6)


def run_controller(ctrl, dht, cds, co2):
    sensors = (("dht", dht), ("cds", cds), ("co2", co2))
    try:
        for name, sensor in sensors:
            try:
                sensor.setup()
            except Exception as exc:
                print(f"[{name}] 초기화 실패: {exc}")

        print("시작")
        control_loop(ctrl, dht, cds, co2, SensorLogger())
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
    t = threading.Thread(target = capture_and_predict, daemon = True)
    t.start()    

    dht = DHT11Sensor()
    cds = CdSSensor()
    co2 = MHZ14ASensor()

    run_controller(ctrl, dht, cds, co2)
