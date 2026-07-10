import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import trace_store
from tracereplay import ReplayResult


class StoreTest(unittest.TestCase):
    def test_record_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = trace_store.connect(Path(tmp) / "nested" / "replay.db")
            trace_store.record(
                connection,
                [
                    ReplayResult("a", 1, 200, True),
                    ReplayResult("b", 3, 503, False, "http 503"),
                ],
            )
            stats = trace_store.summary(connection)
            connection.close()
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["passed"], 1)
        self.assertEqual(stats["failed"], 1)

    def test_record_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            connection = trace_store.connect(Path(tmp) / "replay.db")
            trace_store.record(connection, [ReplayResult("a", 1, 500, False, "http 500")])
            trace_store.record(connection, [ReplayResult("a", 2, 200, True)])
            row = connection.execute(
                "SELECT attempts, ok FROM replay_results WHERE trace_id = 'a'"
            ).fetchone()
            stats = trace_store.summary(connection)
            connection.close()
        self.assertEqual(row["attempts"], 2)
        self.assertEqual(row["ok"], 1)
        self.assertEqual(stats["total"], 1)


if __name__ == "__main__":
    unittest.main()
