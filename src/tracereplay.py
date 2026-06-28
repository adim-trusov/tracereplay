"""Replay failed HTTP traces from a JSONL log with capped retries."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

DEFAULT_TIMEOUT = 5.0
RETRY_PAUSE_SECONDS = 0.25


class TraceFormatError(ValueError):
    """Raised when a JSONL line cannot be read as a trace record."""


@dataclass(frozen=True)
class Trace:
    """One recorded request that previously failed."""

    trace_id: str
    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: str = ""
    expect_status: int = 200

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "Trace":
        """Validate one decoded JSON object and build a trace from it."""
        if not isinstance(raw, Mapping):
            raise TraceFormatError("trace record must be a JSON object")
        missing = [key for key in ("id", "method", "url") if not raw.get(key)]
        if missing:
            raise TraceFormatError("missing required field(s): " + ", ".join(missing))
        url = str(raw["url"])
        if not url.startswith(("http://", "https://")):
            raise TraceFormatError("url must start with http:// or https://")
        headers = raw.get("headers") or {}
        if not isinstance(headers, Mapping):
            raise TraceFormatError("headers must be a JSON object")
        body = raw.get("body") or ""
        if not isinstance(body, str):
            raise TraceFormatError("body must be a string")
        expect = raw.get("expect_status", 200)
        if isinstance(expect, bool) or not isinstance(expect, int):
            raise TraceFormatError("expect_status must be an integer")
        return cls(
            trace_id=str(raw["id"]),
            method=str(raw["method"]).upper(),
            url=url,
            headers={str(key): str(value) for key, value in headers.items()},
            body=body,
            expect_status=expect,
        )


@dataclass
class ReplayResult:
    """Outcome of replaying a single trace."""

    trace_id: str
    attempts: int
    status: Optional[int]
    ok: bool
    error: str = ""


def load_traces(path) -> list:
    """Read every trace from a JSONL file, rejecting duplicate ids."""
    traces = []
    seen = set()
    with Path(path).open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise TraceFormatError(
                    "line {}: invalid JSON ({})".format(lineno, exc.msg)
                ) from exc
            trace = Trace.from_mapping(raw)
            if trace.trace_id in seen:
                raise TraceFormatError(
                    "line {}: duplicate trace id {}".format(lineno, trace.trace_id)
                )
            seen.add(trace.trace_id)
            traces.append(trace)
    return traces


def replay(
    trace: Trace,
    max_retries: int = 0,
    opener: Optional[Callable[..., object]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> ReplayResult:
    """Send a trace and retry until the expected status or the budget runs out."""
    opener = opener or urllib.request.urlopen
    attempts = 0
    status = None
    error = ""
    for attempt in range(max_retries + 1):
        attempts = attempt + 1
        request = urllib.request.Request(
            trace.url,
            data=trace.body.encode("utf-8") if trace.body else None,
            headers=dict(trace.headers),
            method=trace.method,
        )
        try:
            with opener(request, timeout=DEFAULT_TIMEOUT) as response:
                status = int(response.status)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            error = "http {}".format(status)
            exc.close()
        except (urllib.error.URLError, OSError) as exc:
            status = None
            error = str(getattr(exc, "reason", exc))
        else:
            if status == trace.expect_status:
                return ReplayResult(trace.trace_id, attempts, status, True)
            error = "expected {}, got {}".format(trace.expect_status, status)
        if attempt < max_retries:
            sleep(RETRY_PAUSE_SECONDS)
    return ReplayResult(trace.trace_id, attempts, status, False, error)


def build_parser() -> argparse.ArgumentParser:
    """Create the command line parser."""
    parser = argparse.ArgumentParser(
        prog="tracereplay",
        description="Replay failed HTTP traces from a JSONL log.",
    )
    parser.add_argument("logfile", help="path to the JSONL trace log")
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="extra attempts per trace after the first one (default: 2)",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the replay plan only")
    parser.add_argument("--db", type=Path, default=None, help="sqlite file for replay results")
    return parser


def main(argv=None, opener=None) -> int:
    """Run the CLI and return the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.max_retries < 0:
        parser.error("--max-retries must be zero or greater")
    try:
        traces = load_traces(args.logfile)
    except (OSError, TraceFormatError) as exc:
        print("tracereplay: {}".format(exc), file=sys.stderr)
        return 2
    if args.dry_run:
        for trace in traces:
            print(
                "plan {} {} {} retries={}".format(
                    trace.trace_id, trace.method, trace.url, args.max_retries
                )
            )
        return 0
    results = [replay(trace, max_retries=args.max_retries, opener=opener) for trace in traces]
    for result in results:
        status = "-" if result.status is None else str(result.status)
        state = "ok" if result.ok else "fail"
        line = "{} {} attempts={} status={}".format(
            state, result.trace_id, result.attempts, status
        )
        if result.error:
            line = line + " " + result.error
        print(line)
    if args.db is not None:
        import trace_store

        connection = trace_store.connect(args.db)
        try:
            trace_store.record(connection, results)
            stats = trace_store.summary(connection)
        finally:
            connection.close()
    else:
        passed = sum(1 for result in results if result.ok)
        stats = {"total": len(results), "passed": passed, "failed": len(results) - passed}
    print("summary total={total} passed={passed} failed={failed}".format(**stats))
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
