from flask import Flask, jsonify, request, send_from_directory
import os
import json
import time
import traceback
import subprocess
import sys
import signal
from contextlib import closing
from datetime import datetime
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote
from api_data import register, sensor_value

from mushroom_db import KST

app = Flask(__name__)

BASE_DIR = str(Path(__file__).resolve().parent)
STATUS_FILE = os.path.join(BASE_DIR, "status.json")
MANUAL_FILE = os.path.join(BASE_DIR, "manual_control.json")
CONTROLLER_FILE = os.path.join(BASE_DIR, "controller.py")

CAMERA_DIR = os.path.join(BASE_DIR, "camera", "captures")

controller_process = None


def load_manual_control():
    if not os.path.exists(MANUAL_FILE):
        return {
            "manual_mode": False,
            "humidifier": False,
            "fan": False,
            "led": False,
        }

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


def save_manual_control(data):
    with open(MANUAL_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


STAGE_TO_APP = {
    "발생": "발생단계",
    "생육": "생육단계",
    "수확": "수확단계",
    "발생단계": "발생단계",
    "생육단계": "생육단계",
    "수확단계": "수확단계",
}


def start_controller():
    global controller_process

    if controller_process is not None and controller_process.poll() is None:
        return

    try:
        controller_process = subprocess.Popen(
            [sys.executable, CONTROLLER_FILE],
            cwd=BASE_DIR,
        )
        print(f"[AppServer] controller.py 자동 실행 시작, pid={controller_process.pid}")
    except Exception as e:
        controller_process = None
        print(f"[AppServer] controller.py 자동 실행 실패: {e}")


def stop_controller():
    global controller_process

    if controller_process is None:
        return

    if controller_process.poll() is None:
        print("[AppServer] controller.py 종료 중")
        try:
            controller_process.send_signal(signal.SIGINT)
            controller_process.wait(timeout=5)
        except Exception:
            controller_process.terminate()

    controller_process = None


def safe_image(root, relative):
    path = Path(root) / relative
    try:
        if path.is_file() and path.resolve() == path.absolute():
            return path
    except (OSError, RuntimeError):
        pass
    return None


LEGACY_NAME = re.compile(r"[^/\\:\x00-\x1f]+\.(?:jpg|jpeg|png)", re.I)


def legacy_image(name):
    if LEGACY_NAME.fullmatch(name):
        return safe_image(CAMERA_DIR, name)
    return None


def image_name(path):
    if isinstance(path, str):
        match = re.fullmatch(r"data/images/([0-9]{4}-[0-9]{2}-[0-9]{2})/([0-9]{6}\.jpg)", path)
        if match and safe_image(BASE_DIR, path):
            return match[1].replace("-", "") + "_" + match[2]
    return None


register(app, lambda: BASE_DIR, image_name)


def find_latest_image():
    root = Path(BASE_DIR)
    uri = (root / "data/mushroom.db").as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=0.05)) as db:
            for (path,) in db.execute("SELECT path FROM image_log ORDER BY ts DESC, id DESC"):
                name = image_name(path)
                if name:
                    return name
    except (sqlite3.Error, OSError):
        pass

    try:
        # 기존 사진 수천 장의 절대 경로를 요청마다 모두 해석하지 않는다.
        with os.scandir(CAMERA_DIR) as entries:
            images = (entry for entry in entries if LEGACY_NAME.fullmatch(entry.name)
                      and entry.is_file(follow_symlinks=False))
            latest = max(images, key=lambda entry: entry.stat().st_mtime, default=None)
        return latest.name if latest and legacy_image(latest.name) else None
    except OSError:
        return None


def get_latest_camera_image_url():
    latest = find_latest_image()
    if latest:
        return f"{request.host_url.rstrip('/')}/api/camera/{quote(latest)}"
    return None


def load_status_json():
    if not os.path.exists(STATUS_FILE):
        return {
            "temperature": None,
            "humidity": None,
            "co2": None,
            "light": None,
            "growth_stage": "생육단계",
            "system_status": "대기",
            "humidifier_available": False,
            "status_reasons": [],
            "disease_status": "정상",
            "humidifier": False,
            "fan": False,
            "cooler": False,
            "led": False,
            "camera_image_url": get_latest_camera_image_url(),
            "timestamp": time.time(),
        }

    with open(STATUS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    stage = data.get("growth_stage", "생육단계")
    stage = STAGE_TO_APP.get(stage, stage)

    control_status = data.get("system_status", data.get("status", "정상"))
    alerts = data.get("alerts", [])
    reasons = [a for a in alerts if isinstance(a, str)] if isinstance(alerts, list) else []
    # 이전 파일에서는 플러그 경고가 마지막에 있을 수 있다.
    plug_alert = "가습기 플러그 연결 안 됨"
    if plug_alert in reasons and plug_alert not in reasons[:3]:
        reasons[2] = plug_alert

    return {
        "temperature": sensor_value(data.get("temperature"), float),
        "humidity": sensor_value(data.get("humidity"), float),
        "co2": sensor_value(data.get("co2"), int),
        "light": sensor_value(data.get("light"), int),
        "growth_stage": stage,

        "system_status": control_status,
        "humidifier_available": bool(data.get("humidifier_available", True)),
        "status_reasons": reasons[:3],
        "disease_status": data.get("disease_status", "정상"),

        "humidifier": bool(data.get("humidifier", False)),
        "fan": bool(data.get("fan", False)),
        "cooler": bool(data.get("cooler", False)),
        "led": bool(data.get("led", False)),

        "camera_image_url": get_latest_camera_image_url(),
        "timestamp": data.get("timestamp", time.time()),
    }


@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "message": "Smart Mushroom Status Server",
        "status": "running",
        "source": STATUS_FILE,
        "controller_running": controller_process is not None and controller_process.poll() is None,
    })


@app.route("/api/camera/<filename>", methods=["GET"])
def camera_image(filename):
    match = re.fullmatch(r"([0-9]{4})([0-9]{2})([0-9]{2})_([0-9]{6}\.jpg)", filename)
    if match:
        day = "-".join(match.groups()[:3])
        path = safe_image(BASE_DIR, f"data/images/{day}/{match[4]}")
        if path:
            return send_from_directory(str(path.parent), path.name)
    if legacy_image(filename):
        return send_from_directory(CAMERA_DIR, filename)
    return "", 404


@app.route("/api/health", methods=["GET"])
def health():
    now = int(time.time())
    upper = datetime.fromtimestamp(now, KST).isoformat(timespec="seconds")
    lower = datetime.fromtimestamp(now - 300, KST).isoformat(timespec="seconds")
    result = {
        "collector": "stopped",
        "last_sensor_t": None,
        "last_image_t": None,
        "sensors": {"dht11": "fail", "mhz14a": "fail", "cds": "fail"},
        "camera": "fail",
    }
    uri = (Path(BASE_DIR) / "data/mushroom.db").as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=0.05)) as db:
            db.execute("BEGIN")
            # 두 로그 모두 KST ISO 초 단위로 저장하므로 ts 인덱스로 미래 기록을 제외한다.
            sensor_t, image_t = db.execute("""
                SELECT CAST(strftime('%s', (SELECT MAX(ts) FROM sensor_log WHERE ts <= ?)) AS INTEGER),
                       CAST(strftime('%s', (SELECT MAX(ts) FROM image_log WHERE ts <= ?)) AS INTEGER)
            """, (upper, upper)).fetchone()
            result["last_sensor_t"] = sensor_t
            result["last_image_t"] = image_t
            if image_t is not None and 0 <= now - image_t <= 660:
                result["camera"] = "ok"
            if sensor_t is not None and 0 <= now - sensor_t <= 90:
                result["collector"] = "running"
                dht, co2, lux = db.execute("""
                    SELECT MAX(temperature IS NOT NULL AND humidity IS NOT NULL),
                           COUNT(co2), COUNT(lux)
                    FROM sensor_log WHERE ts BETWEEN ? AND ?
                """, (lower, upper)).fetchone()
                result["sensors"] = {
                    "dht11": "ok" if dht else "fail",
                    "mhz14a": "ok" if co2 else "fail",
                    "cds": "ok" if lux else "fail",
                }
    except (sqlite3.Error, OSError):
        pass
    return jsonify(result)


@app.route("/api/status", methods=["GET"])
def status():
    try:
        return jsonify(load_status_json())

    except Exception as e:
        print("[AppServer] /api/status 오류")
        traceback.print_exc()

        return jsonify({
            "temperature": None,
            "humidity": None,
            "co2": None,
            "light": None,
            "growth_stage": "생육단계",
            "system_status": "주의",
            "humidifier_available": False,
            "status_reasons": [],
            "disease_status": "확인 필요",
            "humidifier": False,
            "fan": False,
            "cooler": False,
            "led": False,
            "camera_image_url": None,
            "timestamp": time.time(),
        }), 500


@app.route("/api/control", methods=["POST"])
def control():
    body = request.get_json(silent=True) or {}

    device = body.get("device")
    value = bool(body.get("value"))

    if device not in ["humidifier", "fan", "led"]:
        return jsonify({
            "result": "ok",
            "applied": False,
            "request": body,
        })

    manual = load_manual_control()
    manual["manual_mode"] = True
    manual[device] = value
    save_manual_control(manual)

    print(f"[AppServer] 수동 제어 모드 저장: {device} = {value}")

    return jsonify({
        "result": "ok",
        "manual_mode": True,
        "device": device,
        "value": value,
        "applied": True,
    })


@app.route("/api/settings", methods=["POST"])
def settings():
    body = request.get_json(silent=True) or {}

    auto_value = body.get("auto_mode", body.get("autoMode", None))

    manual = load_manual_control()

    if auto_value is True:
        manual["manual_mode"] = False
        save_manual_control(manual)
        print("[AppServer] 자동 제어 모드로 전환")

    elif auto_value is False:
        manual["manual_mode"] = True
        save_manual_control(manual)
        print("[AppServer] 수동 제어 모드로 전환")

    return jsonify({
        "result": "ok",
        "manual_mode": manual["manual_mode"],
        "request": body,
    })


if __name__ == "__main__":
    app.run(host="::", port=5001, threaded=True)
