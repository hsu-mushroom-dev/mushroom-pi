"""제어와 기록 재생에 공통으로 쓰는 단계 판정."""
from collections import deque
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3

import mushroom_db as db
from config import STAGE_MARGIN_DAYS
from stage_manager import stage_for_day

LABELS = ("발생", "생육", "수확")
WINDOW = 5
MIN_PERCENT = 50
MAX_AGE = timedelta(hours=24)


class StageVote:
    def __init__(self, batch_id=None, started_at=None):
        self.batch_id = batch_id
        self.started_at = started_at
        self.start_date = datetime.fromisoformat(started_at).date() if started_at else None
        self.stage = LABELS[0]
        self.source = "date_limit" if started_at else None
        self.votes = deque(maxlen=WINDOW)

    def decide(self, now, majority=None):
        candidate = majority or (self.stage if self.source == "model" else None)
        if self.start_date:
            now = now or datetime.now(db.KST)
            days = (now.astimezone(db.KST).date() - self.start_date).days + 1
            baseline = stage_for_day(days)
            earliest = stage_for_day(days - STAGE_MARGIN_DAYS)
            latest = stage_for_day(days + STAGE_MARGIN_DAYS)
            # 기권 시에도 이전 제어 단계가 허용 기간을 넘으면 날짜 기준으로 복귀한다.
            if candidate not in (earliest, baseline, latest):
                self.stage = baseline
                self.source = "date_limit"
                return self.stage, self.source
        if majority:
            self.stage = majority
            self.source = "model"
        return self.stage, self.source

    def add(self, stage, percent, now=None):
        valid = (stage in LABELS and isinstance(percent, (int, float))
                 and MIN_PERCENT <= percent <= 100)
        self.votes.append(stage if valid else None)
        majority = stage if valid and self.votes.count(stage) > WINDOW // 2 else None
        return self.decide(now, majority)[0]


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
        SELECT i.batch_id, i.ts, i.id, p.stage, p.p_occur, p.p_grow, p.p_harvest, b.started_at
        FROM image_log i JOIN prediction_log p ON p.image_id = i.id
        LEFT JOIN batch b ON b.id = i.batch_id
        WHERE {where}
        ORDER BY i.batch_id, i.ts, i.id, p.id
    """, params)
    previous = None
    for batch, ts, image, stage, *scores, start in rows:
        if image != previous and stage in LABELS:
            yield batch, start, ts, stage, scores[LABELS.index(stage)]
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
        vote = StageVote(batch, start)
        for _, _, ts, stage, percent in predictions(
                conn, batch_id=batch, since=max(start, since), until=until):
            vote.add(stage, percent, datetime.fromisoformat(ts))
        vote.decide(now)
        return vote
