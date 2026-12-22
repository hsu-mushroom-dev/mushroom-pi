"""수집 DB 초기화와 재배 주기 등록. python mushroom_db.py --help"""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import sqlite3
import time


DB_PATH = Path(__file__).resolve().parent / "data" / "mushroom.db"
KST = timezone(timedelta(hours=9))
INTERVAL = 30

SCHEMA = {
    "batch": """CREATE TABLE batch (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, started_at TEXT NOT NULL,
        harvested_at TEXT, note TEXT
    )""",
    "sensor_log": """CREATE TABLE sensor_log (
        id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES batch(id),
        ts TEXT NOT NULL, temperature REAL, humidity REAL, co2 INTEGER,
        lux REAL, lux_raw INTEGER, fan INTEGER, led INTEGER, humidifier INTEGER,
        stage TEXT, control_status TEXT, manual_mode INTEGER
    )""",
    "image_log": """CREATE TABLE image_log (
        id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES batch(id),
        ts TEXT NOT NULL, path TEXT NOT NULL UNIQUE,
        sensor_log_id INTEGER REFERENCES sensor_log(id), is_dark INTEGER DEFAULT 0
    )""",
    "prediction_log": """CREATE TABLE prediction_log (
        id INTEGER PRIMARY KEY, image_id INTEGER REFERENCES image_log(id),
        model TEXT NOT NULL, stage TEXT NOT NULL,
        p_occur REAL, p_grow REAL, p_harvest REAL, area_ratio REAL, elapsed_ms INTEGER
    )""",
    "event_log": """CREATE TABLE event_log (
        id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES batch(id),
        ts TEXT NOT NULL, type TEXT NOT NULL, detail TEXT, author TEXT
    )""",
    "alert_log": """CREATE TABLE alert_log (
        id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES batch(id),
        ts TEXT NOT NULL, level TEXT NOT NULL, type TEXT NOT NULL,
        message TEXT NOT NULL, action TEXT NOT NULL, resolved_at TEXT
    )""",
    "idx_sensor_ts": "CREATE INDEX idx_sensor_ts ON sensor_log(ts)",
    "idx_image_ts": "CREATE INDEX idx_image_ts ON image_log(ts)",
}


def _tokens(sql):
    # 초안의 줄 주석, 대소문자와 공백 차이만 허용하고 제약 조건까지 비교한다.
    return re.findall(r"\w+|[^\w\s]", re.sub(r"--[^\n]*", "", sql).lower())


def _missing(db):
    existing = dict(db.execute(
        "SELECT lower(name), sql FROM sqlite_master WHERE type != 'trigger'"
    ))
    for name, sql in SCHEMA.items():
        if name in existing and _tokens(existing[name] or "") != _tokens(sql):
            raise sqlite3.DatabaseError(f"{name} 구조 불일치. 기존 DB를 변경하지 않습니다.")
    return [sql for name, sql in SCHEMA.items() if name not in existing]


@contextmanager
def database(path=None):
    path = DB_PATH if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=0.1)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        # 호환되지 않는 DB는 저널 모드도 바꾸지 않는다.
        missing = _missing(db)
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise sqlite3.OperationalError("WAL 모드 설정 실패")
        if missing:
            db.execute("BEGIN IMMEDIATE")
            for sql in _missing(db):
                db.execute(sql)
        yield db


def register_batch(name, started_at, note=None, path=None):
    start = datetime.fromisoformat(started_at)
    if start.tzinfo is None:
        start = start.replace(tzinfo=KST)
    ts = start.astimezone(KST).isoformat()
    with database(path) as db:
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id FROM batch WHERE name=? AND started_at=?",
                         (name, ts)).fetchone()
        if row:
            return row[0]
        return db.execute("INSERT INTO batch(name, started_at, note) VALUES (?, ?, ?)",
                          (name, ts, note)).lastrowid


ACTIVE_BATCH = """(SELECT id FROM batch WHERE started_at <= ?
                   AND (harvested_at IS NULL OR harvested_at > ?)
                   ORDER BY started_at DESC, id DESC LIMIT 1)"""


def record_image(timestamp, relative_path, dark, *, with_batch=False):
    ts = timestamp.isoformat(timespec="seconds")
    window = timedelta(seconds=60)
    lower = (timestamp - window).isoformat(timespec="seconds")
    upper = (timestamp + window).isoformat(timespec="seconds")
    with database() as db:
        image_id = db.execute(f"""
            INSERT INTO image_log(batch_id, ts, path, is_dark, sensor_log_id)
            VALUES ({ACTIVE_BATCH}, ?, ?, ?, (
                SELECT id FROM sensor_log WHERE ts BETWEEN ? AND ?
                ORDER BY abs(strftime('%s', ts) - strftime('%s', ?)), id LIMIT 1
            ))
        """, (ts, ts, ts, relative_path, int(dark), lower, upper, ts)).lastrowid
        if with_batch:
            batch_id, start = db.execute("""
                SELECT i.batch_id, b.started_at FROM image_log i
                LEFT JOIN batch b ON b.id = i.batch_id WHERE i.id=?
            """, (image_id,)).fetchone()
            return image_id, batch_id, start
        return image_id


def record_prediction(image_id, model, result):
    probs = result["all_probs"]
    with database() as db:
        db.execute("""
            INSERT INTO prediction_log(
                image_id, model, stage, p_occur, p_grow, p_harvest, area_ratio, elapsed_ms
            ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
        """, (image_id, model, result["stage"], probs["발생"], probs["생육"],
              probs["수확"], round(result["elapsed_ms"])))


class SensorLogger:
    def __init__(self, path=None):
        self.path = path
        self.next_due = time.monotonic()

    def record(self, data, result, fan, led, humidifier):
        now = time.monotonic()
        if now < self.next_due:
            return
        # 지연은 다음 마감에 더하지 않고, 놓친 구간을 같은 측정값으로 채우지 않는다.
        self.next_due += (1 + (now - self.next_due) // INTERVAL) * INTERVAL
        ts = datetime.fromtimestamp(data.timestamp, KST).isoformat(timespec="seconds")
        try:
            with database(self.path) as db:
                db.execute(f"""
                    INSERT INTO sensor_log (
                        batch_id, ts, temperature, humidity, co2, lux, lux_raw,
                        fan, led, humidifier, stage, control_status, manual_mode
                    ) VALUES (
                        {ACTIVE_BATCH},
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                """, (ts, ts, ts, data.temperature, data.humidity, data.co2,
                      data.lux, data.lux_raw, fan, led, humidifier, result.stage,
                      result.status.value, result.manual_mode))
        except (sqlite3.Error, OSError, OverflowError) as exc:
            print(f"[sensor_log] 기록 실패: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="DB 초기화 및 구조 확인")
    batch = commands.add_parser("batch", help="재배 주기 등록")
    batch.add_argument("name")
    batch.add_argument("started_at", help="입상일 YYYY-MM-DD 또는 ISO 8601 시각 (기본 KST)")
    batch.add_argument("--note")
    args = parser.parse_args()
    try:
        if args.command == "init":
            with database():
                print(DB_PATH)
        else:
            print("batch_id =", register_batch(args.name, args.started_at, args.note))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
