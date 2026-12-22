import io
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

import mushroom_db as db


class EventTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "현장 #1" / "test.db"
        patch = mock.patch.object(db, "DB_PATH", self.path)
        patch.start()
        self.addCleanup(patch.stop)

    def cli(self, *args, error=False):
        output = io.StringIO()
        with mock.patch("sys.argv", ["mushroom_db.py", *args]), \
                redirect_stdout(output), redirect_stderr(output):
            if error:
                with self.assertRaises(SystemExit) as failed:
                    db.main()
                self.assertNotEqual(failed.exception.code, 0)
                self.assertRegex(output.getvalue(), "[가-힣]")
            else:
                db.main()
        return output.getvalue()

    def event(self, kind, *args, error=False):
        return self.cli("event", kind, "--memo", "관찰", "--by", "민지", *args, error=error)

    def rows(self, sql):
        with closing(sqlite3.connect(self.path)) as conn:
            return conn.execute(sql).fetchall()

    def test_types_now_and_unassigned(self):
        before = datetime.now(db.KST).replace(microsecond=0)
        self.assertIn("NULL", self.event("물주기"))
        ts, code, memo, author, batch = self.rows(
            "SELECT ts,type,detail,author,batch_id FROM event_log")[0]
        self.assertTrue(before <= datetime.fromisoformat(ts) <= datetime.now(db.KST))
        self.assertTrue(ts.endswith("+09:00"))
        self.assertEqual((code, memo, author, batch), ("water", "관찰", "민지", None))
        for label, code in zip(["첫 발생", "고장", "수동조작", "메모", "물주기"],
                               ["pinning", "fault", "manual", "note", "water"]):
            for kind in (label, code):
                self.event(kind)
                self.assertEqual(self.rows("SELECT type FROM event_log ORDER BY id DESC LIMIT 1"),
                                 [(code,)])
        self.assertEqual(len(self.cli("events").splitlines()), 11)

    def test_invalid(self):
        for at in ["2025-02-29 10:00", "2025-01-01 1:00", "2099-01-01 00:00"]:
            self.event("water", "--at", at, error=True)
        self.event("unknown", error=True)
        self.cli("event", "note", "--memo", " ", "--by", "민지", error=True)
        self.cli("event", "note", error=True)
        for limit in ["0", "-1", "abc"]:
            self.cli("events", "--limit", limit, error=True)
        self.assertFalse(self.path.exists())
        self.cli("init")
        self.event("harvest", error=True)
        self.assertEqual(self.rows("SELECT * FROM event_log"), [])

    def test_harvest_boundary_and_duplicates(self):
        db.register_batch("A", "2025-01-01")
        with db.database() as conn:
            for minute in ["29", "30", "31"]:
                conn.execute("INSERT INTO sensor_log(ts,batch_id) VALUES (?,1)",
                             (f"2025-01-01T10:{minute}:00+09:00",))
        self.event("수확", "--at", "2025-01-01 10:30")
        for minute in ["29", "30", "31"]:
            self.event("harvest", "--at", f"2025-01-01 10:{minute}", error=True)
        ts = "2025-01-01T10:30:00+09:00"
        self.assertEqual(self.rows("SELECT harvested_at FROM batch"), [(ts,)])
        self.assertEqual(self.rows("SELECT batch_id,type,ts FROM event_log"), [(1, "harvest", ts)])
        self.assertEqual(self.rows("SELECT batch_id FROM sensor_log ORDER BY id"),
                         [(1,), (None,), (None,)])
        self.event("note", "--at", "2025-01-01 10:30")
        self.event("water", "--at", "2025-01-01 10:29")
        self.assertEqual(self.rows("SELECT batch_id FROM event_log ORDER BY id"),
                         [(1,), (None,), (1,)])
        recent = self.cli("events", "--limit", "1")
        self.assertIn("note", recent)
        self.assertNotIn("water", recent)
        self.assertNotIn("harvest", recent)

    def test_rollback(self):
        db.register_batch("A", "2025-01-01")
        with db.database() as conn:
            conn.execute("INSERT INTO sensor_log(ts,batch_id) VALUES ('2025-01-02T00:00:00+09:00',1)")
            conn.execute("""CREATE TRIGGER fail BEFORE INSERT ON event_log
                            BEGIN SELECT RAISE(ABORT,'fail'); END""")
        self.event("harvest", "--at", "2025-01-01 12:00", error=True)
        self.assertEqual(self.rows("SELECT harvested_at FROM batch"), [(None,)])
        self.assertEqual(self.rows("SELECT batch_id FROM sensor_log"), [(1,)])

    def test_read_only(self):
        self.cli("events")
        self.assertFalse(self.path.parent.exists())
        self.path.parent.mkdir()
        with closing(sqlite3.connect(self.path)) as conn:
            conn.execute(db.SCHEMA["event_log"])
        before = self.path.read_bytes()
        self.cli("events")
        self.assertEqual(self.path.read_bytes(), before)

    def test_lock_retry_and_timeout(self):
        with db.database() as conn:
            self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone(), (100,))
        with closing(sqlite3.connect(self.path, check_same_thread=False)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            release = threading.Timer(0.3, lock.rollback)
            release.start()
            try:
                self.event("note")
            finally:
                release.join()
            lock.execute("BEGIN IMMEDIATE")
            start = time.monotonic()
            self.assertIn("저장되지 않았습니다", self.event("water", error=True))
            self.assertTrue(4.5 <= time.monotonic() - start < 6.5)
        self.assertEqual(self.rows("SELECT type FROM event_log"), [("note",)])
