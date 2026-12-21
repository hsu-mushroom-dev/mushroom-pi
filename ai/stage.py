"""제어와 기록 재생에 공통으로 쓰는 단계 판정."""
from collections import deque
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3

import mushroom_db as db

LABELS = ("발생", "생육", "수확")
WINDOW = 5
MIN_PERCENT = 70
MAX_AGE = timedelta(hours=24)


class StageVote:
    def __init__(self, batch_id=None):
        self.batch_id = batch_id
        self.stage = LABELS[0]
        self.votes = deque(maxlen=WINDOW)

    def add(self, stage, percent):
        valid = (stage in LABELS and isinstance(percent, (int, float))
                 and MIN_PERCENT <= percent <= 100)
        self.votes.append(stage if valid else None)
        if valid and self.votes.count(stage) > WINDOW // 2:
            self.stage = stage
        return self.stage


def read_only(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro",
                           uri=True, timeout=0.1)


def predictions(conn, *, batch_id=None, since=None, until=None):
    # 재평가한 사진도 한 표만 센다. 최초 저장된 판정이 촬영 당시 결과다.
    where = "i.is_dark = 0"
    params = ()
    if batch_id is not None:
        where += " AND i.batch_id = ? AND i.ts BETWEEN ? AND ?"
        params = (batch_id, since, until)
    rows = conn.execute(f"""
        SELECT i.batch_id, i.ts, i.id, p.stage, p.p_occur, p.p_grow, p.p_harvest
        FROM image_log i JOIN prediction_log p ON p.image_id = i.id
        WHERE {where}
        ORDER BY i.batch_id, i.ts, i.id, p.id
    """, params)
    previous = None
    for batch, ts, image, stage, *scores in rows:
        if image != previous and stage in LABELS:
            yield batch, ts, stage, scores[LABELS.index(stage)]
        previous = image


def restore(path, now):
    until = now.astimezone(db.KST).isoformat(timespec="seconds")
    since = (now.astimezone(db.KST) - MAX_AGE).isoformat(timespec="seconds")
    with closing(read_only(path)) as conn:
        conn.execute("BEGIN")
        row = conn.execute("SELECT id, started_at FROM batch WHERE id=" + db.ACTIVE_BATCH,
                           (until, until)).fetchone()
        if not row:
            return StageVote()
        batch, start = row
        vote = StageVote(batch)
        for _, _, stage, percent in predictions(conn, batch_id=batch,
                                                since=max(start, since), until=until):
            vote.add(stage, percent)
        return vote
