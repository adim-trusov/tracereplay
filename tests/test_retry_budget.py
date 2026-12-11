import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tracereplay import Trace, replay


class StubResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class RetryBudgetTest(unittest.TestCase):
    def test_zero_retries_calls_once(self):
        calls = []

        def opener(request, timeout=None):
            calls.append(request.full_url)
            return StubResponse(503)

        trace = Trace("t-1", "GET", "https://api.test/items")
        result = replay(trace, max_retries=0, opener=opener, sleep=lambda _: None)
        self.assertEqual(result.attempts, 1)
        self.assertFalse(result.ok)
        self.assertEqual(len(calls), 1)

    def test_retries_stop_at_budget(self):
        calls = []

        def opener(request, timeout=None):
            calls.append(1)
            return StubResponse(500)

        trace = Trace("t-2", "GET", "https://api.test/items")
        result = replay(trace, max_retries=3, opener=opener, sleep=lambda _: None)
        self.assertEqual(result.attempts, 4)
        self.assertEqual(len(calls), 4)
        self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
