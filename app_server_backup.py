from flask import Flask, jsonify, request, send_from_directory
import os
import json
import time
import traceback

app = Flask(__name__)

STATUS_FILE = "/home/pi/mushroom/status.json"
CAMERA_DIR = os.path.join(os.path.dirname(__file__), "camera", "captures")


STAGE_TO_APP = {
    "발생": "발생단계",
    "생육": "생육단계",
    "수확": "수확단계",
    "발생단계": "발생단계",
    "생육단계": "생육단계",
    "수확단계": "수확단계",
}


def get_latest_camera_image_url():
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
            "ai_result": "status.json 파일 대기 중",
            "humidifier": False,
            "fan": False,
            "cooler": False,
            "led": False,
            "timestamp": time.time(),
        }

    with open(STATUS_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    stage = data.get("growth_stage", "생육단계")
    stage = STAGE_TO_APP.get(stage, stage)

    # controller.py의 status.json에 아직 없는 값은 앱 오류 방지를 위해 기본값으로 채움
    return {
        "temperature": float(data.get("temperature") or 0.0),
        "humidity": float(data.get("humidity") or 0.0),
        "co2": int(data.get("co2") or 0),
        "light": int(data.get("light") or 0),
        "growth_stage": stage,

        # 아래 값들은 controller.py에서 저장하면 그 값을 사용하고,
        # 없으면 기본값으로 앱에 전달
        "system_status": data.get("system_status", data.get("status", "정상")),
        "disease_status": data.get("disease_status", "정상"),
        "ai_result": data.get("ai_result", "controller.py의 status.json 읽는 중"),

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
            "disease_status": "확인 필요",
            "ai_result": f"status.json 읽기 오류: {str(e)}",
            "humidifier": False,
            "fan": False,
            "cooler": False,
            "led": False,
            "camera_image_url": None,
            "timestamp": time.time(),
        }), 500


@app.route("/api/control", methods=["POST"])
def control():
    # 실제 제어는 controller.py가 담당하므로 앱 제어 요청은 받기만 함
    body = request.get_json(silent=True) or {}
    print(f"[AppServer] 제어 요청 수신, 현재는 controller.py가 제어 담당: {body}")

    return jsonify({
        "result": "ok",
        "message": "controller.py가 자동제어를 담당합니다.",
        "request": body,
    })


@app.route("/api/settings", methods=["POST"])
def settings():
    # 단계/설정도 controller.py와 AI가 담당
    body = request.get_json(silent=True) or {}
    print(f"[AppServer] 설정 요청 수신, 현재는 controller.py가 상태 담당: {body}")

    return jsonify({
        "result": "ok",
        "message": "controller.py가 status.json을 생성합니다.",
        "request": body,
    })


if __name__ == "__main__":
    # 현재 핫스팟에서 IPv6 접속을 쓰고 있으므로 host='::' 사용
    app.run(host="::", port=5001)
