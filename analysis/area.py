"""ROI 안의 버섯 면적을 HSV 마스크로 계산한다."""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

import cv2
import numpy as np

import config

ROOT = Path(__file__).resolve().parents[1]


def _roi_pixels(image, roi):
    if roi is None:
        return None
    if not isinstance(roi, (tuple, list)) or len(roi) != 4:
        raise ValueError("ROI는 숫자 4개여야 합니다")
    if any(isinstance(v, bool) or not isinstance(v, (int, float))
           or not np.isfinite(v) for v in roi):
        raise ValueError("ROI는 유한한 숫자여야 합니다")
    x, y, width, height = roi
    epsilon = 1e-9
    if (x < 0 or y < 0 or width <= 0 or height <= 0
            or x + width > 1 + epsilon or y + height > 1 + epsilon):
        raise ValueError("ROI는 사진 안의 양수 크기여야 합니다")
    image_height, image_width = image.shape[:2]
    x0 = round(x * image_width)
    y0 = round(y * image_height)
    x1 = round(min(1, x + width) * image_width)
    y1 = round(min(1, y + height) * image_height)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("ROI가 너무 작습니다")
    return x0, y0, x1, y1


def measure(image, roi=None):
    """비율, ROI 마스크, 이미지 좌표를 반환한다."""
    if roi is None:
        roi = config.AREA_ROI
    if roi is None:
        return None
    x0, y0, x1, y1 = _roi_pixels(image, roi)
    crop = image[y0:y1, x0:x1]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array(config.AREA_HSV_LOW),
                       np.array(config.AREA_HSV_HIGH))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                            np.ones((3, 3), np.uint8))
    ratio = round(100 * cv2.countNonZero(mask) / mask.size, 2)
    return ratio, mask, (x0, y0, x1, y1)


def _read_image(path):
    data = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def _write_image(path, image):
    ok, encoded = cv2.imencode(path.suffix or ".jpg", image)
    if not ok:
        raise OSError("사진 인코딩 실패")
    encoded.tofile(path)


def _preview(names, output):
    output.mkdir(parents=True, exist_ok=True)
    for name in names:
        source = Path(name)
        try:
            image = _read_image(source)
            if image is None:
                print(f"{name}: 읽기 실패")
                continue
            measured = measure(image)
            if measured is None:
                print("config.py의 AREA_ROI(재배 칸 위치)를 먼저 정하세요")
                return 1
            ratio, mask, (x0, y0, x1, y1) = measured
            overlay = image[y0:y1, x0:x1]
            green = np.zeros_like(overlay)
            green[:] = (0, 255, 0)
            overlay[mask > 0] = (overlay[mask > 0] * 0.5
                                 + green[mask > 0] * 0.5).astype(np.uint8)
            cv2.rectangle(image, (x0, y0), (x1 - 1, y1 - 1), (255, 0, 0), 2)
            destination = output / source.name
            if destination.exists():
                print(f"{destination}: 이미 있어 건너뜀")
                continue
            _write_image(destination, image)
            print(f"{name}: {ratio}%")
        except Exception as exc:
            print(f"{name}: {exc}")
    return 0


def _backfill(all_rows):
    if config.AREA_ROI is None:
        print("config.py의 AREA_ROI(재배 칸 위치)를 먼저 정하세요")
        return 1
    from mushroom_db import DB_PATH

    if not DB_PATH.is_file():
        print("DB가 없습니다")
        return 1
    with closing(sqlite3.connect(DB_PATH)) as db:
        query = """SELECT DISTINCT i.id, i.path FROM image_log i
                   JOIN prediction_log p ON p.image_id=i.id WHERE i.is_dark=0"""
        if not all_rows:
            query += " AND p.area_ratio IS NULL"
        rows = db.execute(query + " ORDER BY i.id").fetchall()
    counted = skipped = 0
    image_root = (ROOT / "data/images").resolve()
    for image_id, relative in rows:
        path = (ROOT / relative).resolve()
        if image_root not in path.parents or not path.is_file():
            skipped += 1
            continue
        try:
            image = _read_image(path)
            if image is None:
                skipped += 1
                continue
            ratio = measure(image)[0]
            with closing(sqlite3.connect(DB_PATH, timeout=5)) as db, db:
                db.execute("UPDATE prediction_log SET area_ratio=? WHERE image_id=?",
                           (ratio, image_id))
            counted += 1
        except (OSError, ValueError, cv2.error, sqlite3.Error) as exc:
            print(f"{relative}: {exc}")
            skipped += 1
    print(f"계산 {counted}장, 건너뜀 {skipped}장")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview")
    preview.add_argument("photos", nargs="+")
    preview.add_argument("--out", required=True)
    backfill = commands.add_parser("backfill")
    backfill.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "preview":
        if config.AREA_ROI is None:
            print("config.py의 AREA_ROI(재배 칸 위치)를 먼저 정하세요")
            return 1
        return _preview(args.photos, Path(args.out))
    return _backfill(args.all)


if __name__ == "__main__":
    raise SystemExit(main())
