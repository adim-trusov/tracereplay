# tracereplay

Replay failed HTTP traces from a JSONL log, retrying each request up to a fixed budget. Results are printed as one line per trace and can be written to a local sqlite ledger with `--db`.

## Quick start

```console
$ python src/tracereplay.py failures.jsonl --max-retries 2
ok checkout attempts=1 status=200
fail invoice attempts=3 status=503 expected 200, got 503
summary total=2 passed=1 failed=1
```

## Input format

Each line is one JSON object describing the original request and the status it should return:

```json
{"id": "checkout", "method": "POST", "url": "https://api.local/checkout", "expect_status": 201}
{"id": "invoice", "method": "GET", "url": "https://api.local/invoices/42", "headers": {"accept": "application/json"}}
```

Blank lines and lines starting with `#` are skipped. A duplicate `id` stops the run before any request is sent.

## Flags

| flag | default | meaning |
| --- | --- | --- |
| `logfile` | required | path to the JSONL trace log |
| `--max-retries` | `2` | extra attempts per trace after the first one |
| `--dry-run` | off | print the replay plan without sending requests |
| `--db PATH` | off | write results to the sqlite file at `PATH` |
| `-h`, `--help` | - | show usage and exit |

## Exit codes

| code | meaning |
| --- | --- |
| `0` | every trace matched its expected status |
| `1` | at least one trace still failed after the retry budget |
| `2` | the log could not be read or held invalid records |

## Dry run

```console
$ python src/tracereplay.py failures.jsonl --max-retries 0 --dry-run
plan checkout POST https://api.local/checkout retries=0
plan invoice GET https://api.local/invoices/42 retries=0
```

## Development

```console
$ python -m unittest discover -s tests
```

The ledger lives in `src/trace_store.py` and keeps one row per trace id, so repeated runs update instead of duplicating. Replay is sequential and request bodies must be text, which keeps the tool usable against small staging environments.
