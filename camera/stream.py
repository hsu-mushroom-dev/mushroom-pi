"""controller와 Flask가 같은 UID로 공유하는 tmpfs의 최신 프레임."""
import os
from pathlib import Path
import stat
import struct
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore
import time

LEASE = 1.0
MAX_AGE = 2.0
STAMP = struct.Struct("!d")


def shared_dir():
    if not hasattr(os, "getuid"):
        raise OSError("tmpfs 없음")
    uid = os.getuid()
    path = Path("/dev/shm") / f"mushroom-{uid}"
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077:
        raise OSError("공유 디렉터리 권한 오류")
    return path


def publish(path, stamp, data=b""):
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    name = Path(temp.name)
    try:
        with temp:
            temp.write(STAMP.pack(stamp))
            temp.write(data)
        name.replace(path)
    finally:
        name.unlink(missing_ok=True)


def recent(path, age, previous=None):
    try:
        with path.open("rb") as source:
            stamp, = STAMP.unpack(source.read(STAMP.size))
            if stamp != previous and 0 <= time.monotonic() - stamp <= age:
                return stamp, source.read()
    except (OSError, struct.error):
        pass
    return None


def encode(frame):
    import cv2

    height, width = frame.shape[:2]
    scale = min(1280 / width, 720 / height)
    if scale < 1:
        frame = cv2.resize(frame, (int(width * scale), int(height * scale)))
    ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if not ok:
        raise OSError("영상 인코딩 실패")
    return data.tobytes()


def broadcast(camera):
    last = None
    while not camera.stopped.is_set():
        start = time.monotonic()
        try:
            folder = shared_dir()
            latest = camera.latest
            if (latest is not None and latest[0] != last
                    and 0 <= start - latest[0] <= MAX_AGE
                    and recent(folder / "viewer", LEASE)):
                publish(folder / "frame", latest[0], encode(latest[2]))
                last = latest[0]
        except Exception:
            # 영상 장애가 원본 촬영과 AI 판정을 중지시키지 않게 한다.
            camera.stopped.wait(1)
        camera.stopped.wait(max(0, 0.2 - (time.monotonic() - start)))


class Stream:
    def __init__(self):
        self.slots = BoundedSemaphore(8)

    def open(self):
        if not self.slots.acquire(blocking=False):
            return None
        frames = self._frames()
        # 첫 프레임 확인 후에만 200을 보내고 HEAD/조기 close에도 finally를 실행한다.
        if next(frames, None) is None:
            return None
        return frames

    def _frames(self):
        try:
            folder = shared_dir()
            deadline = time.monotonic() + MAX_AGE
            renew = 0
            last = None
            while time.monotonic() <= deadline:
                now = time.monotonic()
                if now >= renew:
                    publish(folder / "viewer", now)
                    renew = now + LEASE / 2
                current = recent(folder / "frame", MAX_AGE, last)
                if current and current[1]:
                    stamp, jpeg = current
                    if last is None:
                        yield True
                        if time.monotonic() - stamp > MAX_AGE:
                            return
                    last = stamp
                    deadline = stamp + MAX_AGE
                    yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                           + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
                time.sleep(0.05)
        except OSError:
            return
        finally:
            self.slots.release()
