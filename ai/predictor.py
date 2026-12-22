from functools import lru_cache
from pathlib import Path
from datetime import datetime
import sqlite3
from threading import Lock
import time

import mushroom_db as db
from ai.stage import LABELS, StageVote, restore

MODEL_PATH = Path(__file__).with_name("model_fp16.tflite")
MODEL_NAME = MODEL_PATH.name
_vote = StageVote()
_lock = Lock()


@lru_cache(maxsize=1)
def _model():
    import tflite_runtime.interpreter as tflite

    model = tflite.Interpreter(model_path=str(MODEL_PATH))
    model.allocate_tensors()
    return model


def get_current_stage():
    return get_stage_decision()[0]


def get_stage_decision():
    with _lock:
        return _vote.decide(datetime.now(db.KST))


def restore_stage():
    global _vote
    try:
        vote = restore(db.DB_PATH, datetime.now(db.KST))
    except (sqlite3.Error, OSError, ValueError) as exc:
        print(f"[stage] 복원 실패, 발생으로 시작: {exc}")
        vote = StageVote()
    with _lock:
        _vote = vote


def select_batch(batch_id, started_at=None):
    global _vote
    with _lock:
        if (_vote.batch_id, _vote.started_at) != (batch_id, started_at):
            _vote = StageVote(batch_id, started_at)


def update_stage(result, timestamp=None):
    stage = result["stage"]
    with _lock:
        # 저장된 확률(%, 소수 첫째 자리)로 재생할 때도 경계값을 똑같이 처리한다.
        _vote.add(stage, result["all_probs"].get(stage), timestamp or datetime.now(db.KST))


def predict(image_path):
    import numpy as np
    from PIL import Image

    interpreter = _model()
    input_details = interpreter.get_input_details()
    output_details = interpreter.get_output_details()

    # 1. 사진 읽고 전처리
    img = Image.open(image_path).convert('RGB')
    img = img.resize((224, 224))
    img_array = np.array(img, dtype=np.float32) / 255.0
    img_array = np.expand_dims(img_array, axis=0)  # (1, 224, 224, 3)

    # 2. 모델에 넣기
    interpreter.set_tensor(input_details[0]['index'], img_array)

    # 3. 추론 실행 + 시간 측정
    start = time.monotonic()
    interpreter.invoke()
    elapsed_ms = (time.monotonic() - start) * 1000

    # 4. 결과 꺼내기
    output = interpreter.get_tensor(output_details[0]['index'])[0]

    predicted_idx  = np.argmax(output)       # 가장 높은 확률 인덱스
    predicted_label = LABELS[predicted_idx]  # 단계 이름
    confidence      = output[predicted_idx] * 100  # 확률 (%)

    return {
        'stage':      predicted_label,
        'confidence': confidence,
        'elapsed_ms': elapsed_ms,
        'all_probs':  {LABELS[i]: round(float(output[i])*100, 1)
                       for i in range(len(LABELS))}
    }
