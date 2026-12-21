from flask import Flask, jsonify, request, send_from_directory
import os
import json
import time
import traceback
import subprocess
import sys
import signal
import atexit

try:
    from camera.capture import CameraCapture
except Exception:
    CameraCapture = None

app = Flask(__name__)

BASE_DIR = "/home/pi/mushroom"
STATUS_FILE = os.path.join(BASE_DIR, "status.json")
MANUAL_FILE = os.path.join(BASE_DIR, "manual_control.json")
CONTROLLER_FILE = os.path.join(BASE_DIR, "controller.py")

CAMERA_DIR = os.path.join(BASE_DIR, "camera", "captures")
CAMERA_CAPTURE_INTERVAL = 5

controller_process = None
camera_capture = None
last_camera_path = None
last_capture_time = 0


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


def setup_camera():
    global camera_capture

    if CameraCapture is None:
        print("[AppServer] CameraCapture import 실패")
        camera_capture = None
        return

    try:
        os.makedirs(CAMERA_DIR, exist_ok=True)
        camera_capture = CameraCapture()
        camera_capture.setup()
        print("[AppServer] 카메라 초기화 완료")
    except Exception as e:
        camera_capture = None
        print(f"[AppServer] 카메라 초기화 실패: {e}")


def capture_latest_image_if_needed():
    global last_camera_path, last_capture_time

    if camera_capture is None:
        return

    now = time.time()

    if last_camera_path is not None and now - last_capture_time < CAMERA_CAPTURE_INTERVAL:
        return

    try:
        last_camera_path = camera_capture.capture()
        last_capture_time = now
        print(f"[AppServer] 최신 이미지 촬영 완료: {last_camera_path}")
    except Exception as e:
        print(f"[AppServer] 카메라 촬영 실패: {e}")


def find_latest_image():
    if not os.path.isdir(CAMERA_DIR):
        return None

    images = [
        f for f in os.listdir(CAMERA_DIR)
        if f.lower().endswith((".jpg", ".jpeg", ".png"))
    ]

    if not images:
        return None

    latest = max(
        images,
        key=lambda f: os.path.getmtime(os.path.join(CAMERA_DIR, f))
    )

    return latest


def get_latest_camera_image_url():
    capture_latest_image_if_needed()

    latest = find_latest_image()

    if latest is None:
        return None

    return f"{request.host_url.rstrip('/')}/api/camera/{latest}"


def load_status_json():
    if not os.path.exists(STATUS_FILE):
        return {
            "temperature": 0.0,
            "humidity": 0.0,
            "co2": 0,
            "light": 0,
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
        "temperature": float(data.get("temperature") or 0.0),
        "humidity": float(data.get("humidity") or 0.0),
        "co2": int(data.get("co2") or 0),
        "light": int(data.get("light") or 0),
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
    return send_from_directory(CAMERA_DIR, filename)


@app.route("/api/status", methods=["GET"])
def status():
    try:
        return jsonify(load_status_json())

    except Exception as e:
        print("[AppServer] /api/status 오류")
        traceback.print_exc()

        return jsonify({
            "temperature": 0.0,
            "humidity": 0.0,
            "co2": 0,
            "light": 0,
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
    setup_camera()
    app.run(host="::", port=5001)
