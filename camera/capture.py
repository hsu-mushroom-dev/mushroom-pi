"""controller 전용 카메라 읽기와 사진 기록."""
from datetime import datetime
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event, Thread
import time

from ai import predictor
from camera.stream import broadcast
import mushroom_db as db

ROOT = Path(__file__).resolve().parents[1]
INTERVAL = 300
MAX_AGE = 2
RETRY = 10
DARK_THRESHOLD = 35  # 0~255 평균 밝기. 실제 재배 사진으로 조정 필요.


def open_camera():
    import cv2

    # Pi에서는 읽기 대기에 제한 시간을 둘 수 있는 V4L2를 우선한다.
    camera = cv2.VideoCapture(0, cv2.CAP_V4L2)
    try:
        if not camera.isOpened():
            raise OSError("카메라 연결 실패")
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return camera
    except Exception:
        camera.release()
        raise


def read_frame(camera):
    import cv2

    # V4L2 waitAny는 준비된 프레임을 grab까지 하므로 retrieve만 한다.
    if hasattr(cv2.VideoCapture, "waitAny"):
        ready, _ = cv2.VideoCapture.waitAny([camera], MAX_AGE * 10**9)
        if not ready:
            raise TimeoutError("카메라 응답 없음")
        return camera.retrieve()
    return camera.read()


def save_jpeg(frame, path):
    import cv2

    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        ok, encoded = cv2.imencode(".jpg", frame)
        if not ok:
            raise OSError("JPEG 인코딩 실패")
        temp.write_bytes(encoded.tobytes())
        # 같은 파일 시스템에서 완성본만 원자적으로 공개한다. 기존 이름이면 실패한다.
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def store(frame, timestamp):
    relative = timestamp.strftime("data/images/%Y-%m-%d/%H%M%S.jpg")
    path = ROOT / relative
    save_jpeg(frame, path)
    dark = frame.mean() < DARK_THRESHOLD
    image_id = None
    try:
        image_id, batch_id = db.record_image(timestamp, relative, dark, with_batch=True)
        predictor.select_batch(batch_id)
    except Exception as exc:
        print(f"[image_log] {relative}: {exc}")

    try:
        result = predictor.predict(str(path))
        if not dark:
            predictor.update_stage(result)
        if image_id is not None:
            ratio = None
            if not dark:
                try:
                    from analysis.area import measure
                    measured = measure(frame)
                    if measured is not None:
                        ratio = measured[0]
                except Exception as exc:
                    print(f"[area] {relative}: {exc}")
            db.record_prediction(image_id, predictor.MODEL_NAME, result, ratio)
    except Exception as exc:
        print(f"[prediction] {relative}: {exc}")


class CameraCapture:
    def __init__(self):
        self.stopped = Event()
        self.latest = None
        self.next_due = None
        self.workers = [Thread(target=target, daemon=True)
                        for target in (self.read_loop, self.save_loop)]
        self.workers.append(Thread(target=broadcast, args=(self,), daemon=True))

    def start(self):
        predictor.restore_stage()
        try:
            for worker in self.workers:
                worker.start()
        except RuntimeError as exc:
            self.stopped.set()
            print(f"[camera] 시작 실패: {exc}")

    def stop(self):
        self.stopped.set()
        for worker in self.workers:
            if worker.is_alive():
                worker.join(timeout=1)

    def read_loop(self):
        while not self.stopped.is_set():
            try:
                camera = open_camera()
                try:
                    while not self.stopped.is_set():
                        start = time.monotonic()
                        ok, frame = read_frame(camera)
                        now = time.monotonic()
                        if not ok or frame is None or now - start >= MAX_AGE:
                            raise OSError("프레임 읽기 실패 또는 지연")
                        self.latest = (now, datetime.now(db.KST), frame)
                        self.stopped.wait(max(0, 0.2 - (now - start)))
                finally:
                    self.latest = None
                    camera.release()
            except Exception as exc:
                print(f"[camera] {exc}")
                self.stopped.wait(RETRY)

    def save_due(self):
        latest = self.latest
        now = time.monotonic()
        if latest is None or now - latest[0] >= MAX_AGE:
            return
        if self.next_due is None:
            self.next_due = now
        if now >= self.next_due:
            self.next_due += (1 + (now - self.next_due) // INTERVAL) * INTERVAL
            store(latest[2], latest[1])

    def save_loop(self):
        while not self.stopped.is_set():
            try:
                self.save_due()
            except Exception as exc:
                print(f"[camera] 저장 실패: {exc}")
            self.stopped.wait(0.2)
