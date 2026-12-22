from contextlib import closing
import csv
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest

from analysis.photo_table import PHOTO_SQL, photo_table, read_only
from mushroom_db import database


START = "2027-01-01"
END = "2027-02-01"


class PhotoTableTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "수집 #1.db"
        with database(self.path):
            pass

    def test_links_boundaries_and_first_prediction(self):
        with database(self.path) as db:
            db.executescript("""
                INSERT INTO batch(id,name,started_at) VALUES (1,'1주기','2026-12-01');
                INSERT INTO sensor_log(ts,temperature,humidity,co2,lux,lux_raw) VALUES
                  ('2026-12-31T23:59:00+09:00',10,NULL,450,0,2),
                  ('2027-01-01T00:01:00+09:00',20,80,500,1,3),
                  ('2027-01-01T00:10:00+09:00',30,90,600,2,4);
                INSERT INTO image_log(ts,path,batch_id,sensor_log_id,is_dark) VALUES
                  ('2027-01-01T00:00:00+09:00','linked',1,3,0),
                  ('2027-01-01T00:00:00+09:00','tie',NULL,NULL,1),
                  ('2027-01-01T00:00:01+09:00','nearest',NULL,NULL,0),
                  ('2027-01-01T00:02:01+09:00','missing',NULL,NULL,0),
                  ('2027-01-01T00:09:00+09:00','future',NULL,NULL,0),
                  ('2027-02-01T00:00:00+09:00','excluded',NULL,NULL,0);
                INSERT INTO prediction_log(image_id,model,stage,p_occur,p_grow,p_harvest)
                VALUES (1,'a','생육',10,80,10),(1,'b','수확',0,0,100);
            """)
        columns, rows = photo_table(self.path, "2026-12-31T15:00:00+00:00", END)
        self.assertNotIn("area_ratio", columns)
        self.assertEqual([r["path"] for r in rows],
                         ["linked", "tie", "nearest", "missing", "future"])
        self.assertEqual([r["temperature"] for r in rows], [30, 10, 20, None, 30])
        self.assertEqual(rows[0]["batch_name"], "1주기")
        self.assertEqual(rows[0][-4:], ("생육", 10, 80, 10))
        self.assertEqual(rows[1]["lux"], 0)
        for key in ("batch_id", "humidity", "stage", "p_grow"):
            self.assertIsNone(rows[1][key])
        self.assertIsNone(rows[3]["sensor_ts"])
        with self.assertRaises(ValueError):
            photo_table(self.path, END, END)

    def test_csv(self):
        with database(self.path) as db:
            db.executemany("INSERT INTO image_log(ts,path,is_dark) VALUES (?,?,?)",
                           [(START + "T12:00:00+09:00", "낮,1", 0),
                            (START + "T22:00:00+09:00", "밤", 1)])
        for name, flags, expected in (("day", [], ["낮,1"]), ("all", ["--all"], ["낮,1", "밤"]),
                                      ("empty", [], [])):
            output = self.path.with_suffix("." + name + ".csv")
            subprocess.run([sys.executable, "-B", "-m", "analysis.photo_table", self.path,
                            "--from", START if expected else "2027-01-02", "--to", END,
                            "--csv", output, *flags], check=True)
            with output.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames[0], "image_id")
                self.assertIn("stage", reader.fieldnames)
                self.assertEqual([r["path"] for r in reader], expected)

    def test_read_only_and_concurrent_commit(self):
        with database(self.path) as writer:
            writer.executemany("INSERT INTO image_log(ts,path) VALUES (?,?)",
                               [(START + "T12:00:00+09:00", str(i)) for i in range(3)])
            writer.commit()
            with closing(read_only(self.path)) as reader:
                with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                    reader.execute("INSERT INTO sensor_log(ts) VALUES ('x')")
                cursor = reader.execute(PHOTO_SQL, (START, END, True))
                writer.execute("INSERT INTO sensor_log(ts) VALUES ('2027-01-01T12:00:00+09:00')")
                writer.commit()
                self.assertTrue(all(row[6] is None for row in cursor))
        self.assertEqual(photo_table(self.path, START, END)[1][0]["sensor_log_id"], 1)

    def test_month_all_fallback(self):
        with database(self.path) as db:
            for table, count, interval in (("sensor_log", 89280, 30), ("image_log", 9000, 297)):
                fields = "ts, path" if table == "image_log" else "ts, temperature"
                db.execute(f"""
                    WITH RECURSIVE n(i) AS (
                        VALUES(0) UNION ALL SELECT i+1 FROM n WHERE i+1 < ?
                    )
                    INSERT INTO {table}({fields})
                    SELECT strftime('%Y-%m-%dT%H:%M:%S+09:00','2027-01-01',
                                    (i * ?) || ' seconds'), i FROM n
                """, (count, interval))
            db.execute("""INSERT INTO prediction_log(image_id,model,stage)
                          SELECT id,'a','발생' FROM image_log""")
            plan = db.execute("EXPLAIN QUERY PLAN " + PHOTO_SQL, (START, END, True))
            details = "\n".join(row[3] for row in plan)
            for index in ("idx_image_ts", "idx_sensor_ts"):
                self.assertIn(index, details)
        start = perf_counter()
        _, rows = photo_table(self.path, START, END)
        print(f"31일 사진 9,000장 전체 센서 대체 조회 {perf_counter() - start:.3f}초")
        self.assertEqual(len(rows), 9000)
        self.assertTrue(all(r["temperature"] is not None and r["stage"] == "발생" for r in rows))
