"""python -m analysis.compare_stages [DB 경로] [--day YYYY-MM-DD]"""
import argparse
from contextlib import closing
from datetime import date, datetime
import sqlite3

from ai.stage import StageVote, predictions, read_only
from mushroom_db import DB_PATH


def compare(path, day=None):
    photos = raw = stable = limited = 0
    vote = previous = None
    with closing(read_only(path)) as conn:
        for batch, start, ts, stage, percent in predictions(conn):
            if vote is None or batch != vote.batch_id:
                vote = StageVote(batch)
                guarded = StageVote(batch, start)
                previous = None
            when = datetime.fromisoformat(ts)
            if previous is None:
                guarded.decide(when)
            prior = guarded.stage
            guarded.add(stage, percent, when)
            before = vote.stage
            after = vote.add(stage, percent)
            if day is None or ts[:10] == day.isoformat():
                photos += 1
                raw += previous is not None and previous != stage
                stable += before != after
                limited += prior != guarded.stage
            previous = stage
    return photos, raw, stable, limited


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default=DB_PATH)
    parser.add_argument("--day", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        photos, raw, stable, limited = compare(args.path, args.day)
    except (sqlite3.Error, OSError) as exc:
        parser.error(str(exc))
    print(f"밝은 사진 {photos}장 | 사진별 변경 {raw}회 | 안정화 변경 {stable}회 | 날짜 제한 적용 후 변경 {limited}회")


if __name__ == "__main__":
    main()
