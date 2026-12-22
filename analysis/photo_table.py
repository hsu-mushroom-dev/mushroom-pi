"""KST 기준 시작일 포함, 종료일 제외로 사진별 센서와 최초 판정을 CSV로 저장한다."""
import argparse
from contextlib import closing
import csv
from datetime import datetime
import sqlite3

from ai.stage import read_only
from mushroom_db import KST


# 판정은 사진마다 다시 검색하지 않고 한 번만 묶는다.
# SQLite의 하위 쿼리 ORDER BY에서 촬영 시각을 쓰기 위해 사진을 PK로 다시 찾는다.
PHOTO_SQL = """
    WITH first_prediction AS (
        SELECT image_id, min(id) AS prediction_id FROM prediction_log GROUP BY image_id
    )
    SELECT i.id AS image_id, i.path, i.ts, i.is_dark, i.batch_id, b.name AS batch_name,
           s.id AS sensor_log_id, s.ts AS sensor_ts,
           s.temperature, s.humidity, s.co2, s.lux, s.lux_raw,
           p.stage, p.p_occur, p.p_grow, p.p_harvest
    FROM image_log i
    LEFT JOIN batch b ON b.id = i.batch_id
    LEFT JOIN sensor_log linked ON linked.id = i.sensor_log_id
    LEFT JOIN sensor_log s ON s.id = coalesce(linked.id, (
        SELECT candidate.id
        FROM image_log photo JOIN sensor_log candidate
          ON candidate.ts BETWEEN strftime('%Y-%m-%dT%H:%M:%S+09:00', photo.ts, '+9 hours', '-60 seconds')
                              AND strftime('%Y-%m-%dT%H:%M:%S+09:00', photo.ts, '+9 hours', '+60 seconds')
        WHERE photo.id = i.id
        ORDER BY abs(strftime('%s', candidate.ts) - strftime('%s', photo.ts)), candidate.id
        LIMIT 1
    ))
    LEFT JOIN first_prediction f ON f.image_id = i.id
    LEFT JOIN prediction_log p ON p.id = f.prediction_id
    WHERE i.ts >= ? AND i.ts < ? AND (? OR i.is_dark = 0)
    ORDER BY i.ts, i.id
"""


def _kst(value):
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=KST)
    return instant.astimezone(KST).isoformat()


def photo_table(path, start, end, *, include_dark=True):
    """ISO 날짜 또는 시각 [start, end)의 열 이름과 sqlite3.Row 목록을 반환한다."""
    start, end = _kst(start), _kst(end)
    if start >= end:
        raise ValueError("from은 to보다 빨라야 합니다")
    with closing(read_only(path)) as db:
        db.row_factory = sqlite3.Row
        cursor = db.execute(PHOTO_SQL, (start, end, include_dark))
        return [column[0] for column in cursor.description], cursor.fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db")
    parser.add_argument("--from", dest="start", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--to", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--csv", required=True, help="새로 만들 CSV 경로")
    parser.add_argument("--all", action="store_true", help="어두운 사진 포함")
    args = parser.parse_args()
    try:
        columns, rows = photo_table(args.db, args.start, args.to, include_dark=args.all)
        # 엑셀에서 한글이 깨지지 않게 BOM을 넣는다.
        with open(args.csv, "x", encoding="utf-8-sig", newline="") as output:
            writer = csv.writer(output, lineterminator="\n")
            writer.writerow(columns)
            writer.writerows(rows)
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
