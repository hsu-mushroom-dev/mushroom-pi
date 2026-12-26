"""매 측정마다 경고를 판정하고 상태가 바뀔 때만 기록한다."""
from collections import deque
from datetime import datetime
import sqlite3
from statistics import median
import time

from config import HUMI_DANGER_MARGIN, TEMP_DANGER_MARGIN
from mushroom_db import ACTIVE_BATCH, KST, database

# 급변: 10분 안의 변화, 공백 한계, 연속 확인 횟수, 해제 대기 (초)
SUDDEN_WINDOW = 600
SUDDEN_GAP = 120
SUDDEN_CONFIRMATIONS = 3
SUDDEN_CLEAR = 600
SUDDEN_LIMITS = {"temperature": 3, "humidity": 15, "co2": 800}
SUDDEN_UNITS = {"temperature": "°C", "humidity": "%p", "co2": " ppm"}
SUDDEN_ACTIONS = {
    "temperature": "문이 열렸는지, 냉난방이 바뀌었는지 확인하세요",
    "humidity": "문이 열렸는지, 가습기 물과 전원을 확인하세요",
    "co2": "환기팬과 배기구를 확인하세요",
}

SENSORS = {"temperature": "온도", "humidity": "습도", "co2": "CO₂", "lux": "조도"}
ACTIONS = {
    "temperature_low": "재배실 난방 상태를 확인하세요",
    "temperature_high": "재배실 냉방 상태를 확인하세요",
    "humidity_low": "가습기 물을 확인하세요",
    "humidity_high": "가습기가 계속 작동하는지 확인하세요",
    "co2_high": "환기팬과 배기구를 확인하세요",
}


class AlertMonitor:
    def __init__(self, profile):
        self.profile = profile
        self.stage = None
        self.since = {}
        self.last_co2 = None
        self.image_id = None
        self.image_time = None
        self.states = {}
        self.pending = []
        self.sudden = {}
        self.sudden_raw = {}
        self.sudden_hits = {}
        self.sudden_seen = {}

    def _emit(self, kind, level=None, message=None, action=None, sensor="", upgrade=False):
        # 같은 판정을 반복 기록하지 않는다. 실패한 전이는 커밋까지 순서대로 보관한다.
        key = kind, sensor
        state = level, upgrade, message if level is None else None
        if self.states.get(key) != state:
            self.states[key] = state
            self.pending.append((self.ts, kind, sensor, level, message, action, upgrade))

    def _held(self, key, condition, seconds):
        if not condition:
            self.since.pop(key, None)
            return False
        return self.now - self.since.setdefault(key, self.now) >= seconds

    def _range(self, field, value, low, high, danger_low, danger_high, unit):
        normal = value is not None and (low is None or value >= low) and value <= high
        recovered = self._held((field, "normal"), normal, 120)
        for direction, limit, danger, label in (
            ("low", low, danger_low, "낮음"), ("high", high, danger_high, "높음")
        ):
            if limit is None:
                continue
            kind = field + "_" + direction
            outside = value is not None and (value < limit if direction == "low" else value > limit)
            due = self._held((field, direction), outside, 300)
            if recovered:
                self._emit(kind)
            elif outside:
                severe = danger is not None and (value < danger if direction == "low" else value > danger)
                if due or severe:
                    # 재시작 직후에도 열린 건은 즉시 승급하되 신규 건은 5분을 기다린다.
                    self._emit(kind, "위험" if severe else "주의",
                               f"{SENSORS[field]} {label} · {value:g}{unit}",
                               ACTIONS[kind], upgrade=not due)

    def _sensors(self, data):
        for field, name in SENSORS.items():
            missing = getattr(data, field) is None
            if self._held(("fail", field), missing, 300):
                self._emit("sensor_fail", "위험", f"{name} 센서 읽기 실패 · 5분 이상",
                           f"{name} 센서 전원과 배선을 확인하세요", sensor=name)
            if self._held(("valid", field), not missing, 120):
                self._emit("sensor_fail", sensor=name)

        if data.co2 is None:
            self.since.pop("stuck", None)
            return
        message = f"CO₂ 센서 값 고정 · {data.co2} ppm"
        if data.co2 != self.last_co2:
            self.since.pop("stuck", None)
            # 재시작 후 첫 유효값은 DB에 남은 고정값과 비교한다.
            self._emit("sensor_stuck", sensor="CO₂",
                       message=message if self.last_co2 is None else None)
        self.last_co2 = data.co2
        if self._held("stuck", True, 600):
            self._emit("sensor_stuck", "주의", message,
                       "CO₂ 센서 표시값이 환기 후 변하는지 확인하세요", sensor="CO₂")

    def _reset_sudden(self, field):
        self.sudden[field] = deque()
        self.sudden_raw[field] = deque(maxlen=3)
        self.sudden_hits[field] = 0
        self.since.pop(("sudden_clear", field), None)

    def _sudden_changes(self, data):
        for field, limit in SUDDEN_LIMITS.items():
            value = getattr(data, field)
            # DHT11은 가끔 읽기에 실패하므로 결측은 건너뛰고, 긴 공백만 새로 시작한다.
            if value is None:
                continue
            if self.now - self.sudden_seen.get(field, self.now) > SUDDEN_GAP:
                self._reset_sudden(field)
            self.sudden_seen[field] = self.now

            raw = self.sudden_raw[field]
            raw.append(value)
            if len(raw) < raw.maxlen:
                continue
            # 중앙값을 써서 한 번 튄 값은 비교 기준에도 남기지 않는다.
            current = median(raw)
            samples = self.sudden[field]
            samples.append((self.now, current))
            while self.now - samples[0][0] > SUDDEN_WINDOW:
                samples.popleft()
            values = [sample[1] for sample in samples]
            rise = current - min(values)
            # 환기로 CO₂가 내려가는 것은 정상이다.
            fall = 0 if field == "co2" else max(values) - current

            if max(rise, fall) < limit:
                self.sudden_hits[field] = 0
                if self._held(("sudden_clear", field), True, SUDDEN_CLEAR):
                    self._emit("sudden_change", sensor=SENSORS[field])
                continue
            self.since.pop(("sudden_clear", field), None)
            self.sudden_hits[field] += 1
            if self.sudden_hits[field] >= SUDDEN_CONFIRMATIONS:
                change = f"상승 · {rise:.4g}" if rise >= fall else f"하락 · {fall:.4g}"
                self._emit("sudden_change", "주의",
                           f"{SENSORS[field]} 급{change}{SUDDEN_UNITS[field]}",
                           SUDDEN_ACTIONS[field], sensor=SENSORS[field])

    def _camera(self, db, timestamp):
        row = db.execute("SELECT id, ts FROM image_log ORDER BY id DESC LIMIT 1").fetchone()
        if row and row[0] != self.image_id:
            # 시작할 때만 기존 사진의 나이를 추정하고 이후에는 새 행으로 촬영을 감지한다.
            age = 0
            if self.image_id is None:
                try:
                    age = max(0, timestamp - datetime.fromisoformat(row[1]).timestamp())
                except (TypeError, ValueError, OverflowError, OSError):
                    # 잘못된 사진 시각이 다른 센서 경고의 기록까지 막지 않게 한다.
                    age = self.now - self.image_time
            self.image_time = self.now - age
            self.image_id = row[0]
        elif not row:
            self.image_id = 0
        if self.now - self.image_time > 660:
            self._emit("camera_fail", "주의", "사진 없음 · 11분 초과",
                       "카메라 연결과 저장 공간을 확인하세요")
        elif row:
            self._emit("camera_fail")

    def record(self, data, stage, path=None):
        self.now = time.monotonic()
        if self.image_time is None:
            self.image_time = self.now
        if stage != self.stage:
            self.stage = stage
            for field in SUDDEN_LIMITS:
                self._reset_sudden(field)
            for field in ("temperature", "humidity", "co2"):
                for direction in ("low", "high", "normal"):
                    self.since.pop((field, direction), None)
        p = self.profile[stage]
        try:
            self.ts = datetime.fromtimestamp(data.timestamp, KST).isoformat(timespec="seconds")
            self._range("temperature", data.temperature, p["temp_min"], p["temp_max"],
                        p["temp_min"] - TEMP_DANGER_MARGIN, p["temp_max"] + TEMP_DANGER_MARGIN, "°C")
            self._range("humidity", data.humidity, p["humi_min"], p["humi_max"],
                        p["humi_min"] - HUMI_DANGER_MARGIN, None, "%")
            self._range("co2", data.co2, None, p["co2_max"], None, p["co2_danger"], " ppm")
            self._sensors(data)
            self._sudden_changes(data)
            with database(path) as db:
                self._camera(db, data.timestamp)
                if self.pending and not db.in_transaction:
                    db.execute("BEGIN IMMEDIATE")
                for event in self.pending:
                    _save(db, *event)
            self.pending.clear()
        except (sqlite3.Error, OSError, OverflowError, ValueError) as exc:
            print(f"[alert_log] 기록 실패: {exc}")


def _save(db, ts, kind, sensor, level, message, action, upgrade):
    # 공개 type은 공통이므로 센서 경고의 첫 단어를 채널 식별자로 유지한다.
    row = db.execute("""
        SELECT id, level, message FROM alert_log
        WHERE type=? AND resolved_at IS NULL AND message LIKE ?
    """, (kind, sensor + " %" if sensor else "%")).fetchone()
    if row:
        if level is None and message != row[2]:
            db.execute("UPDATE alert_log SET resolved_at=? WHERE id=?", (ts, row[0]))
        elif level == "위험" and row[1] == "주의":
            db.execute("UPDATE alert_log SET level=?, message=? WHERE id=?", (level, message, row[0]))
    elif level and not upgrade:
        db.execute(f"""
            INSERT INTO alert_log(batch_id, ts, level, type, message, action)
            VALUES ({ACTIVE_BATCH}, ?, ?, ?, ?, ?)
        """, (ts, ts, ts, level, kind, message, action))
