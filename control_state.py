"""API가 명령을 쓰고 controller가 적용 상태를 쓰는 단일 작성자 파일 두 개."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
import time

DEVICES = ("fan", "led", "humidifier")
_write_lock = Lock()


def write_json(path, data):
    tmp = NamedTemporaryFile(dir=Path(path).parent, delete=False)
    try:
        with tmp:
            tmp.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(tmp.name, path)
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise


def read_json(path):
    try:
        with open(path, encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def active_manual(path, now):
    data = read_json(path)
    until = data.get("manual_until")
    if (data.get("manual_mode") is True and type(until) in (float, int)
            and now < until <= now + 1800 + 60):
        return data
    return {}


def update_manual(path, status_path, auto, device=None, value=None):
    with _write_lock:
        now = time.time()
        state = active_manual(path, now)
        if not auto and not state:
            status = read_json(status_path)
            stamp = status.get("timestamp")
            fresh = type(stamp) in (float, int) and 0 <= now - stamp <= 30
            state = {key: fresh and status.get(key) is True for key in DEVICES}
        if device is not None:
            state[device] = value
        state.update(manual_mode=not auto, manual_until=None if auto else now + 1800)
        write_json(path, state)
