"""단일 API 프로세스의 관리자 세션과 웹 제어 요청 처리."""
import hashlib
import hmac
import os
import secrets
from threading import Lock
import time

from control_state import DEVICES, update_manual


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest()


class Sessions:
    def __init__(self, password):
        self.password_hash = digest(password) if password and len(password) >= 8 else None
        self.tokens = {}
        self.failures = 0
        self.locked_until = 0
        self.lock = Lock()

    def _prune(self, now):
        for key in [k for k, end in self.tokens.items() if end <= now]:
            del self.tokens[key]

    def login(self, password):
        with self.lock:
            now = time.time()
            self._prune(now)
            if self.password_hash is None:
                return {"error": "관리자 로그인 준비 중"}, 501
            if now < self.locked_until:
                return {"error": "잠시 후 다시 시도하세요"}, 429
            if not isinstance(password, str) or not hmac.compare_digest(
                    self.password_hash, digest(password)):
                self.failures += 1
                if self.failures >= 5:
                    self.failures = 0
                    self.locked_until = now + 300
                    return {"error": "잠시 후 다시 시도하세요"}, 429
                return {"error": "비밀번호가 맞지 않아요"}, 401
            self.failures = 0
            token = secrets.token_urlsafe(32)
            expires = now + 12 * 3600
            self.tokens[digest(token)] = expires
            return {"token": token, "expires_t": expires}, 200

    def authorized(self, header):
        scheme, _, token = header.partition(" ")
        with self.lock:
            self._prune(time.time())
            return scheme.lower() == "bearer" and digest(token) in self.tokens


def command(sessions, header, kind, body, manual_path, status_path):
    if not sessions.authorized(header):
        return {"error": "관리자 로그인이 필요합니다"}, 401
    if kind == "control":
        device, value = body.get("device"), body.get("value")
        if device not in DEVICES or type(value) is not bool:
            return {"error": "장치와 제어 값을 확인하세요"}, 400
        update_manual(manual_path, status_path, False, device, value)
        return dict(result="ok", manual_mode=True, device=device, value=value, applied=True), 200

    auto = body.get("auto_mode", body.get("autoMode"))
    if type(auto) is not bool or body.get("autoMode", auto) is not auto:
        return {"error": "자동 모드 값을 확인하세요"}, 400
    update_manual(manual_path, status_path, auto)
    return dict(result="ok", manual_mode=not auto, request={"auto_mode": auto}), 200


def api_headers(origin, origins, preflight):
    headers = {"Cache-Control": "no-store"}
    if origin and origin != "*" and origin in origins:
        headers["Access-Control-Allow-Origin"] = origin
        if preflight:
            headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return headers


def register_api(app, paths):
    from dotenv import load_dotenv
    from flask import request, jsonify

    load_dotenv()
    sessions = Sessions(os.getenv("ADMIN_PASSWORD"))
    origins = {s.strip() for s in (os.getenv("WEB_ORIGINS") or "http://localhost:5173").split(",")}

    @app.after_request
    def api_response(response):
        if request.path.startswith("/api/") or request.path == "/api":
            response.vary.add("Origin")
            response.headers.update(api_headers(request.headers.get("Origin"), origins,
                                                request.method == "OPTIONS"))
            if response.status_code >= 400 and not response.is_json:
                response.set_data(jsonify({"error": response.status}).get_data())
                response.content_type = "application/json"
        return response

    def body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    @app.route("/api/auth/login", methods=["POST"])
    def login():
        return sessions.login(body().get("password"))

    @app.route("/api/control", methods=["POST"])
    @app.route("/api/settings", methods=["POST"])
    def change():
        return command(sessions, request.headers.get("Authorization", ""),
                       request.path.rsplit("/", 1)[1], body(), *paths())
