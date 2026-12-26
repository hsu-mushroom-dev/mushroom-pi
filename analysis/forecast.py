"""예상 수확일. 버섯 면적 곡선과 입상 후 경과 일수를 함께 쓴다.

면적에 로지스틱 곡선을 맞춰 최대 면적의 90%에 닿는 날을 구하고, 기준 수확일과 평균한다.
곡선을 믿기 어려우면 기준 수확일만 쓴다. 날짜는 입상일을 1일째로 센다.
"""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import math
import sqlite3

import numpy as np

from analysis.growth import daily_areas, load_areas
from config import HARVEST_DAY, HARVEST_MARGIN_DAYS, MUSHROOM_PROFILES
import mushroom_db

MIN_DAYS = 4
MIN_GROWTH = 1.1
MIN_R2 = 0.9
MAX_DIFFERENCE = 8
SAMPLE_MINUTES = mushroom_db.INTERVAL / 60


def curve_day(points):
    """최대 면적의 90%에 닿는 날. 곡선이 맞지 않으면 None."""
    x, y = np.array([point for point in points if point[1] > 0], dtype=float).T
    if len(x) < MIN_DAYS:
        return None
    limits = max(y) * np.linspace(1.05, 3, 40)
    fits = []
    for limit in limits:
        slope, base = np.polyfit(x, np.log(y / (limit - y)), 1)
        fitted = limit / (1 + np.exp(-(base + slope * x)))
        fits.append((float(((y - fitted) ** 2).sum()), limit, slope, base))
    error, limit, slope, base = min(fits)
    r2 = 1 - error / ((y - y.mean()) ** 2).sum()
    # 상한에 걸리면 아직 성장이 느려지는 시점이 보이지 않는 것이다.
    if slope <= 0 or limit == limits[-1] or r2 < MIN_R2:
        return None
    return float((math.log(9) - base) / slope)


def estimate(areas, start, as_of):
    """as_of까지의 면적만으로 예상한다. 자료가 부족하면 None."""
    points = [((day - start).days + 1, area) for day, area in areas
              if area is not None and day <= as_of]
    if len(points) < MIN_DAYS or points[-1][1] <= points[0][1] * MIN_GROWTH:
        return None
    center, margin = HARVEST_DAY, HARVEST_MARGIN_DAYS
    curve = curve_day(points)
    if curve is not None and abs(curve - HARVEST_DAY) <= MAX_DIFFERENCE:
        center = (curve + HARVEST_DAY) / 2
        margin = max(1, abs(curve - HARVEST_DAY) / 2)
    first = start - timedelta(days=1)
    return {"center": center,
            "from": first + timedelta(days=math.floor(center - margin)),
            "to": first + timedelta(days=math.ceil(center + margin))}


def environment(db, batch_id, start, until):
    """기간 평균과 목표 범위를 벗어난 시간(분), 최신 단계. 값이 없으면 None."""
    where = "FROM sensor_log WHERE batch_id=? AND ts>=? AND ts<=?"
    period = (batch_id, start.isoformat(), until.isoformat())
    averages = db.execute(f"SELECT avg(temperature), avg(humidity), avg(co2) {where}",
                          period).fetchone()
    stage = db.execute(f"SELECT stage {where} AND stage IS NOT NULL ORDER BY ts DESC, id DESC LIMIT 1",
                       period).fetchone()
    if None in averages or stage is None:
        return None
    # 기록된 행만 세므로 기록이 없던 시간은 들어가지 않는다.
    outside = sum(db.execute(
        f"""SELECT count(*) {where} AND stage=? AND (temperature<? OR temperature>?
            OR humidity<? OR humidity>? OR co2>?)""",
        (*period, name, p["temp_min"], p["temp_max"], p["humi_min"], p["humi_max"], p["co2_max"])
    ).fetchone()[0] for name, p in MUSHROOM_PROFILES["느타리"].items())
    temperature, humidity, co2 = averages
    return dict(stage=stage[0], avg_temperature=round(temperature, 1),
                avg_humidity=round(humidity, 1), avg_co2=round(co2),
                out_of_range_minutes=round(outside * SAMPLE_MINUTES))


def evaluate(db, batch_id=None):
    """수확 3일 전, 1일 전까지의 자료로 예측해 실제 수확일과 비교한다."""
    rows = db.execute("""SELECT id, name, started_at, harvested_at FROM batch
                         WHERE harvested_at IS NOT NULL AND (? IS NULL OR id=?) ORDER BY id""",
                      (batch_id, batch_id)).fetchall()
    for key, name, *times in rows:
        start, harvested = map(datetime.fromisoformat, times)
        actual = (harvested.date() - start.date()).days + 1
        for before in (3, 1):
            until = harvested - timedelta(days=before)
            areas = daily_areas(load_areas(db, key, start, until), start.date())
            result = estimate(areas, start.date(), until.date())
            center = result and result["center"]
            yield name, before, center, actual, result and center - actual


def main():
    parser = argparse.ArgumentParser(description="수확이 끝난 주기의 예측 오차를 계산한다")
    parser.add_argument("command", choices=["evaluate"])
    parser.add_argument("batch_id", nargs="?", type=int, help="주기 번호 (기본: 전체)")
    args = parser.parse_args()
    if not mushroom_db.DB_PATH.is_file():
        parser.exit(1, "DB가 없습니다.\n")
    uri = mushroom_db.DB_PATH.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        rows = list(evaluate(db, args.batch_id))
    if not rows:
        parser.exit(1, "수확이 기록된 주기가 없습니다.\n")
    print("주기 | 예측 시점 | 예상(일째) | 실제(일째) | 오차(일)")
    for name, before, center, actual, error in rows:
        guess = "자료 부족 | {} | -" if center is None else f"{center:.1f} | {{}} | {error:+.1f}"
        print(f"{name} | 수확 {before}일 전 | {guess.format(actual)}")


if __name__ == "__main__":
    main()
