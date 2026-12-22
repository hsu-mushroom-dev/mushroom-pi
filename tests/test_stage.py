import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from ai import predictor
from ai.stage import LABELS, StageVote, restore
from analysis.compare_stages import compare
from camera.capture import CameraCapture
import mushroom_db as db


class StageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test #1.db"
        self.now = datetime(2026, 12, 20, 10, tzinfo=db.KST)
        patch = mock.patch.object(db, "DB_PATH", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def photo(self, minutes, stage="수확", score=90, dark=False):
        ts = self.now + timedelta(minutes=minutes)
        image = db.record_image(ts, str(minutes), dark)
        probs = dict.fromkeys(LABELS, 0)
        probs[stage] = score
        db.record_prediction(image, "model", dict(stage=stage, all_probs=probs, elapsed_ms=1))

    def test_date_limits(self):
        for day, model, expected, source in (
            (3, "생육", "발생", "date_limit"), (4, "생육", "생육", "model"),
            (5, "수확", "발생", "date_limit"), (6, "수확", "생육", "date_limit"),
            (7, "발생", "발생", "model"), (8, "발생", "생육", "date_limit"),
            (10, "수확", "생육", "date_limit"), (11, "수확", "수확", "model"),
            (12, "발생", "생육", "date_limit"), (13, "발생", "수확", "date_limit"),
            (14, "생육", "생육", "model"), (15, "생육", "수확", "date_limit"),
        ):
            with self.subTest(day=day, model=model):
                vote = StageVote(1, "2026-12-01T23:59:00+09:00")
                now = self.now.replace(day=day)
                for _ in range(3):
                    vote.add(model, 90, now)
                self.assertEqual(vote.decide(now), (expected, source))

    def test_midnight_without_new_votes_and_second_flush(self):
        vote = StageVote(1, "2026-12-01")
        night = self.now.replace(day=14, hour=23, minute=59)
        for _ in range(3):
            vote.add("생육", 90, night)
        self.assertEqual(vote.decide(night), ("생육", "model"))
        self.assertEqual(vote.decide(night + timedelta(minutes=1)), ("수확", "date_limit"))
        for _ in range(3):
            vote.add("발생", 90, self.now)
        self.assertEqual(vote.decide(self.now), ("수확", "date_limit"))

    def test_early_restore_and_compare(self):
        db.register_batch("a", "2026-12-20")
        for minute in (-10, -5, 0):
            self.photo(minute, "생육")
        vote = restore(self.path, self.now)
        self.assertEqual(vote.decide(self.now), ("발생", "date_limit"))
        self.assertEqual(compare(self.path), (3, 0, 1, 0))

    def test_replay_across_start_of_allowed_window(self):
        db.register_batch("a", "2026-12-17")
        self.now = self.now.replace(hour=0)
        for minute in (-15, -10, -5):
            self.photo(minute, "생육")
        vote = restore(self.path, self.now)
        self.assertEqual(vote.decide(self.now), ("발생", "date_limit"))
        self.photo(0, "생육")
        self.assertEqual(restore(self.path, self.now).decide(self.now), ("생육", "model"))
        self.assertEqual(compare(self.path, self.now.date()), (1, 0, 0, 1))

    def test_votes(self):
        vote = StageVote()
        for score in (None, 49.9, 50, 50):
            self.assertEqual(vote.add("수확", score), "발생")
        self.assertEqual(vote.add("수확", 50), "수확")
        for stage in ("생육", "발생", "생육", "발생", "수확"):
            self.assertEqual(vote.add(stage, 90), "수확")
        self.assertEqual(vote.add("발생", 90), "발생")
        for score in (90, 90, 49, 49, 49, 90):
            self.assertEqual(vote.add("생육", score), "발생")

    def test_restore_and_start_before_workers(self):
        db.register_batch("a", "2026-12-09")
        for offset in (-5, -15, -10):
            self.photo(offset, score=50)
        self.photo(0, "생육")
        self.photo(5, "생육")
        self.photo(10, "생육")
        cam = CameraCapture()
        cam.workers = [mock.Mock()]
        seen = []
        cam.workers[0].start.side_effect = lambda: seen.append(predictor.get_current_stage())
        with mock.patch.object(predictor, "_vote", StageVote()), \
                mock.patch.object(predictor, "datetime") as clock:
            clock.now.return_value = self.now
            cam.start()
            self.assertEqual(seen, ["수확"])
            for _ in range(2):
                predictor.update_stage(dict(stage="생육", all_probs={"생육": 90}))
            self.assertEqual(predictor.get_current_stage(), "생육")
        self.assertEqual(restore(self.path, self.now + timedelta(days=2)).stage, "수확")
        db.register_batch("b", self.now.isoformat())
        self.assertEqual(restore(self.path, self.now).stage, "발생")

    def test_unassigned_dark_low_and_duplicate(self):
        for minute in (-40, -35, -30):
            self.photo(minute)
        self.assertEqual(restore(self.path, self.now).stage, "발생")
        db.register_batch("a", "2026-12-20")
        self.photo(-20)
        self.photo(-15, dark=True)
        self.photo(-10, score=49.9)
        self.photo(-5)
        with db.database() as conn:
            conn.execute("""INSERT INTO prediction_log(image_id,model,stage,p_harvest)
                            VALUES (7,'other','수확',95)""")
        vote = restore(self.path, self.now)
        self.assertEqual(vote.stage, "발생")
        self.assertEqual(list(vote.votes), ["수확", None, "수확"])
        self.assertEqual(compare(self.path)[0], 6)

    def test_missing_and_locked(self):
        with mock.patch.object(predictor, "_vote", StageVote()):
            predictor.restore_stage()
            self.assertFalse(self.path.exists())
            with self.assertRaises(sqlite3.OperationalError):
                compare(self.path)
            conn = sqlite3.connect(self.path)
            self.addCleanup(conn.close)
            conn.execute("BEGIN EXCLUSIVE")
            predictor._vote.stage = "수확"
            predictor.restore_stage()
            self.assertEqual(predictor.get_current_stage(), "발생")

    def test_compare_read_only(self):
        db.register_batch("a", "2026-12-01")
        for i, stage in enumerate(("발생", "수확", "발생", "수확", "수확")):
            self.photo(i * 5, stage)
        self.photo(25, "발생", dark=True)
        db.register_batch("b", (self.now + timedelta(minutes=30)).isoformat())
        self.photo(30, "발생")
        before = self.path.read_bytes()
        self.assertEqual(compare(self.path, self.now.date()), (6, 3, 1, 0))
        self.assertEqual(compare(self.path, self.now.date() + timedelta(days=1)), (0, 0, 0, 0))
        self.assertEqual(before, self.path.read_bytes())
