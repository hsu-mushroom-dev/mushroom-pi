"""일별 면적과 성장률을 계산합니다."""
from collections import defaultdict
from datetime import date, timedelta
from statistics import median


def load_areas(db, batch_id, start, until):
    """주기와 기간에 맞는 유효 면적 측정만 읽습니다."""
    return db.execute("""
        SELECT i.ts, p.area_ratio
        FROM image_log AS i
        JOIN prediction_log AS p ON p.image_id = i.id
        WHERE i.batch_id = ? AND i.is_dark = 0
          AND i.ts >= ? AND i.ts <= ? AND p.area_ratio IS NOT NULL
        ORDER BY i.ts
    """, (batch_id, start.isoformat(), until.isoformat())).fetchall()


def daily_areas(rows, start_date):
    """하루 여섯 장 이상 측정된 날짜별 중앙값을 반환합니다."""
    measurements = defaultdict(list)
    last_date = None

    for timestamp, area in rows:
        if area is None:
            continue
        measured_date = date.fromisoformat(timestamp[:10])
        if measured_date < start_date:
            continue
        measurements[measured_date].append(area)
        if last_date is None or measured_date > last_date:
            last_date = measured_date

    if last_date is None:
        return []

    result = []
    current_date = start_date
    while current_date <= last_date:
        values = measurements[current_date]
        value = median(values) if len(values) >= 6 else None
        result.append((current_date, value))
        current_date += timedelta(days=1)
    return result


def points(areas):
    """계산된 일별 면적을 표시 면적과 증가율로 바꿉니다."""
    result = []
    measurements = []

    for measured_date, raw_area in areas:
        measurements.append(raw_area)
        window = measurements[-3:]
        shown_area = None
        if raw_area is not None:
            available = [value for value in window if value is not None]
            shown_area = sum(available) / len(available)

        previous = result[-1]["area_ratio"] if result else None
        growth_rate = None
        if shown_area is not None and previous is not None:
            growth_rate = round(shown_area - previous, 2)

        result.append({
            "date": measured_date.isoformat(),
            "area_ratio": round(shown_area, 2) if shown_area is not None else None,
            "growth_rate": growth_rate,
        })

    return result
