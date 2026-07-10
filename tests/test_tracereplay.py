import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tracereplay import Trace, TraceFormatError, load_traces, main, replay


class StubResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def write_log(directory, lines):
    path = Path(directory) / "failures.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


class LoadTracesTest(unittest.TestCase):
    def test_reads_valid_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(
                tmp,
                [
                    json.dumps({"id": "a", "method": "get", "url": "https://api.test/a"}),
                    json.dumps(
                        {
                            "id": "b",
                            "method": "POST",
                            "url": "https://api.test/b",
                            "expect_status": 201,
                        }
                    ),
                ],
            )
            traces = load_traces(path)
        self.assertEqual([trace.trace_id for trace in traces], ["a", "b"])
        self.assertEqual(traces[0].method, "GET")
        self.assertEqual(traces[1].expect_status, 201)

    def test_duplicate_ids_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(
                tmp,
                [
                    json.dumps({"id": "a", "method": "GET", "url": "https://api.test/a"}),
                    json.dumps({"id": "a", "method": "GET", "url": "https://api.test/b"}),
                ],
            )
            with self.assertRaises(TraceFormatError):
                load_traces(path)

    def test_bad_json_reports_line_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(tmp, ["{not json"])
            with self.assertRaises(TraceFormatError) as ctx:
                load_traces(path)
        self.assertIn("line 1", str(ctx.exception))


class ReplayTest(unittest.TestCase):
    def test_success_on_first_attempt(self):
        def opener(request, timeout=None):
            return StubResponse(200)

        trace = Trace("t-1", "GET", "https://api.test/health")
        result = replay(trace, max_retries=2, opener=opener, sleep=lambda _: None)
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 1)

    def test_retry_then_success(self):
        statuses = [503, 200]

        def opener(request, timeout=None):
            return StubResponse(statuses.pop(0))

        trace = Trace("t-2", "GET", "https://api.test/health")
        result = replay(trace, max_retries=2, opener=opener, sleep=lambda _: None)
        self.assertTrue(result.ok)
        self.assertEqual(result.attempts, 2)

    def test_exhausted_budget_reports_failure(self):
        def opener(request, timeout=None):
            return StubResponse(500)

        trace = Trace("t-3", "GET", "https://api.test/health")
        result = replay(trace, max_retries=1, opener=opener, sleep=lambda _: None)
        self.assertFalse(result.ok)
        self.assertEqual(result.attempts, 2)
        self.assertIn("500", result.error)


class MainTest(unittest.TestCase):
    def test_dry_run_skips_network(self):
        calls = []

        def opener(request, timeout=None):
            calls.append(request)
            return StubResponse(200)

        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(
                tmp, [json.dumps({"id": "a", "method": "GET", "url": "https://api.test/a"})]
            )
            code = main([str(path), "--dry-run"], opener=opener)
        self.assertEqual(code, 0)
        self.assertEqual(calls, [])

    def test_failures_return_one(self):
        def opener(request, timeout=None):
            return StubResponse(500)

        with tempfile.TemporaryDirectory() as tmp:
            path = write_log(
                tmp, [json.dumps({"id": "a", "method": "GET", "url": "https://api.test/a"})]
            )
            code = main([str(path), "--max-retries", "0"], opener=opener)
        self.assertEqual(code, 1)

    def test_missing_file_returns_two(self):
        self.assertEqual(main(["definitely-missing.jsonl"]), 2)


if __name__ == "__main__":
    unittest.main()
