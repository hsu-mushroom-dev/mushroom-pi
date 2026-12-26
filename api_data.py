"""웹 조회 API. Flask와 무관한 조회 함수는 임시 DB에서도 실행할 수 있다."""
from contextlib import closing
from datetime import datetime
from itertools import groupby
import math
from pathlib import Path
import re
import sqlite3

from analysis.forecast import environment, estimate
from analysis.growth import daily_areas, load_areas, points as growth_points
from mushroom_db import ACTIVE_BATCH, KST
from camera.stream import Stream


def sensor_value(value, convert):
    try:
        result = convert(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def number(raw, fractional=False):
    pattern = r"[0-9]{1,10}(\.[0-9]{1,9})?" if fractional else r"[0-9]{1,10}"
    if not re.fullmatch(pattern, raw):
        raise ValueError("잘못된 숫자입니다")
    value = float(raw) if fractional else int(raw)
    if value > 4294967295:
        raise ValueError("조회 범위를 초과했습니다")
    return value


def iso(t):
    return datetime.fromtimestamp(t, KST).isoformat(timespec="seconds")


def seconds(ts):
    return int(datetime.fromisoformat(ts).timestamp())


HISTORY_SQL = """
    SELECT (CAST(strftime('%s', ts) AS INTEGER) - ?) / ? AS bucket,
           avg(temperature), avg(humidity), avg(co2), avg(lux)
    FROM sensor_log WHERE ts >= ? AND ts < ?
    GROUP BY bucket ORDER BY bucket
"""


def point(t, temperature=None, humidity=None, co2=None, light=None):
    return dict(t=t, temperature=temperature, humidity=humidity, co2=co2, light=light)


def history(db, args):
    start = number(args.get("from", ""))
    end = number(args.get("to", ""))
    step = number(args.get("step", "1"))
    if start >= end or not step:
        raise ValueError("from < to, step > 0이어야 합니다")
    if start == 0 and db is not None:
        first = db.execute("SELECT min(ts) FROM sensor_log WHERE ts < ?", (iso(end),)).fetchone()[0]
        if first:
            start = seconds(first)

    step = max(step, (end - start + 999) // 1000)
    points = []
    rows = () if db is None else db.execute(HISTORY_SQL, (start, step, iso(start), iso(end)))
    for bucket, *values in rows:
        t = start + bucket * step
        if points and points[-1]["t"] + step < t:
            points.append(point(points[-1]["t"] + step))
        points.append(point(t, *values))
    return {"from": start, "to": end, "step": step, "points": points}


def images(db, args, url_for_path):
    limit = min(100, number(args.get("limit", "50")))
    if not limit:
        raise ValueError("limit은 양수여야 합니다")
    before = number(args["before"], fractional=True) if "before" in args else None
    if db is None:
        return dict(images=[], next_before=None)
    sql = "SELECT ts, path FROM image_log"
    params = ()
    if before is not None:
        sql += " WHERE ts <= ?"
        params = (iso(int(before)),)
    rows = db.execute(sql + " ORDER BY ts DESC, id DESC", params)
    items = []
    for ts, group in groupby(rows, key=lambda row: row[0]):
        # 파일 유무와 관계없이 같은 초의 가장 오래된 id부터 순번을 매긴다.
        paths = [path for _, path in group]
        base = seconds(ts)
        for index, path in zip(reversed(range(len(paths))), paths):
            t = base + index / 1_000_000 if index else base
            if before is not None and t >= before:
                continue
            url = url_for_path(path)
            if url:
                if len(items) == limit:
                    return dict(images=items, next_before=items[-1]["t"])
                items.append(dict(t=t, url=url))
    return dict(images=items, next_before=None)


def alerts(db, args):
    limit = min(100, number(args.get("limit", "50")))
    if not limit:
        raise ValueError("limit은 양수여야 합니다")
    if db is None or not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='alert_log'"
    ).fetchone():
        return {"alerts": []}
    rows = db.execute("""
        SELECT id, ts, level, type, message, action, resolved_at
        FROM alert_log ORDER BY ts DESC, id DESC LIMIT ?
    """, (limit,))
    return {"alerts": [
        dict(id=key, t=seconds(ts), level=level, type=kind, message=message,
             action=action, resolved_t=seconds(end) if end else None)
        for key, ts, level, kind, message, action, end in rows
    ]}


def growth(db, now):
    ts = now.isoformat()
    row = None
    if db is not None:
        row = db.execute("SELECT id, name, started_at FROM batch WHERE id=" + ACTIVE_BATCH,
                         (ts, ts)).fetchone()
    if not row:
        return {"error": "활성 재배 주기가 없습니다"}, 404
    start = datetime.fromisoformat(row[2])
    rows = load_areas(db, row[0], start, now)
    return dict(batch=dict(id=row[0], name=row[1], start_t=seconds(row[2])),
                points=growth_points(daily_areas(rows, start.date())))


def forecast(db, now):
    if db is None:
        return no_forecast("진행 중인 재배가 없어요")
    ts = now.isoformat()
    row = db.execute("SELECT id, started_at FROM batch WHERE id=" + ACTIVE_BATCH,
                     (ts, ts)).fetchone()
    if not row:
        return no_forecast("진행 중인 재배가 없어요")
    start = datetime.fromisoformat(row[1])
    areas = daily_areas(load_areas(db, row[0], start, now), start.date())
    harvest = estimate(areas, start.date(), now.date())
    if harvest is None:
        return no_forecast("생육 데이터 수집 중")
    basis = environment(db, row[0], start, now)
    if basis is None:
        return no_forecast("센서 자료가 부족해요")
    # 예상일이 지났는데 수확 기록이 없으면 오늘로 표시한다.
    first, last = (max(day, now.date()) for day in (harvest["from"], harvest["to"]))
    return dict(available=True, stage=basis.pop("stage") + "단계",
                harvest_from=first.isoformat(), harvest_to=last.isoformat(),
                days_left=(first - now.date()).days, basis=basis,
                updated_t=int(now.timestamp()))


def no_forecast(reason):
    return {"available": False, "reason": reason}


def register(app, root, image_name):
    from flask import request

    stream = Stream()

    def query(fn, *args):
        path = Path(root()) / "data/mushroom.db"
        try:
            if not path.exists():
                return fn(None, *args)
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as db:
                return fn(db, *args)
        except ValueError as exc:
            return {"error": str(exc)}, 400
        except sqlite3.Error:
            return {"error": "수집 DB를 읽을 수 없습니다"}, 503

    @app.route("/api/history")
    def get_history():
        return query(history, request.args)

    @app.route("/api/images")
    def get_images():
        def url(path):
            name = image_name(path)
            if name:
                return request.host_url + "api/camera/" + name

        return query(images, request.args, url)

    @app.route("/api/alerts")
    def get_alerts():
        return query(alerts, request.args)

    @app.route("/api/growth")
    def get_growth():
        return query(growth, datetime.now(KST))

    @app.route("/api/forecast")
    def get_forecast():
        return query(forecast, datetime.now(KST))

    @app.route("/api/stream")
    def get_stream():
        from flask import Response

        frames = stream.open()
        if frames is None:
            return {"error": "영상을 사용할 수 없습니다"}, 503
        response = Response(frames, content_type="multipart/x-mixed-replace; boundary=frame",
                            headers={"Cache-Control": "no-store"})
        response.call_on_close(frames.close)
        return response
