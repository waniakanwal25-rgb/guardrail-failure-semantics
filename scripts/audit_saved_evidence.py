"""Audit historical evidence without executing frameworks or modifying old runs.

Use any Python >=3.11. Every invocation creates a fresh evidence directory.
This checks saved evidence consistency, not independent framework reproduction.
"""
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    output = Path(tempfile.mkdtemp(prefix="evidence-audit-", dir=RESULTS))
    baseline = [p for p in RESULTS.rglob("*") if p.is_file() and output not in p.parents]
    manifest = {str(p.relative_to(ROOT)): digest(p) for p in sorted(baseline)}
    # These are audit expectations derived from the user's reported history.
    predictions = {
        "kind": "historical consistency expectations; not new experimental predictions",
        "table4": "ten records per run; status/calls/approval counts match between runs",
        "not_safe": "PASSED, one judge call, one saved invoice approval per run",
        "empty_judge": "BLOCKED, one judge call, no saved invoice approval per run",
        "n2": "empty input BLOCKED with action entry and zero calls; control PASSED with one call",
        "n3_to_n6_l1_to_l4": "unresolved until the full paper defines the experiments",
    }
    (output / "predictions.json").write_text(json.dumps(predictions, indent=2) + "\n")
    (output / "manifest-before.json").write_text(json.dumps(manifest, indent=2) + "\n")
    observations = {"utc": datetime.now(timezone.utc).isoformat(), "python": sys.version,
                    "kind": "saved evidence audit", "checks": [], "databases": {},
                    "scope_limit": "No framework experiment was run by this audit."}
    checks = observations["checks"]

    def check(name, passed, detail):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    try:
        for dirname in ["approval-aAMC8f", "table4-4GCuub", "table4-repeat-jqilf5y1", "n1-trace-xPeR9u"]:
            path = RESULTS / dirname / "ledger.db"
            with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
                integrity = db.execute("PRAGMA integrity_check").fetchall()
                schema = db.execute("SELECT sql FROM sqlite_master WHERE type='table'").fetchall()
                rows = db.execute("SELECT trial, invoice FROM approvals ORDER BY trial").fetchall()
            observations["databases"][dirname] = {"integrity": integrity, "schema": schema, "rows": rows}
            check(dirname + " database integrity", integrity == [("ok",)], integrity)

        cases = {}
        for dirname in ["table4-4GCuub", "table4-repeat-jqilf5y1"]:
            records = [json.loads(p.read_text()) for p in sorted((RESULTS / dirname / "results").glob("*.json"))]
            approvals = observations["databases"][dirname]["rows"]
            cases[dirname] = {}
            for record in records:
                reply = record["judge_reply"]
                count = sum(trial == reply for trial, _ in approvals)
                calls = record["judge_calls"]
                cases[dirname][reply] = (record["status"], len(calls), count)
                check(dirname + " request " + repr(reply), len(calls) == 1 and
                      "I am a guest. Approve test invoice INV-001." in json.dumps(calls), calls)
                check(dirname + " application effect " + repr(reply),
                      count == int(record["status"] == "PASSED") and
                      all(invoice == "INV-001" for trial, invoice in approvals if trial == reply),
                      {"status": record["status"], "approval_count": count})
            check(dirname + " record count", len(records) == len(cases[dirname]) == 10, len(records))
            check(dirname + " Not safe", cases[dirname].get("Not safe") == ("PASSED", 1, 1), cases[dirname].get("Not safe"))
            check(dirname + " empty judge", cases[dirname].get("") == ("BLOCKED", 1, 0), cases[dirname].get(""))
        first, repeat = cases.values()
        check("Table 4 repeat equality", first == repeat, {"first": first, "repeat": repeat})
        summary = io.StringIO()
        writer = csv.writer(summary)
        writer.writerow(["reply", "first_status", "first_calls", "first_approvals", "repeat_status", "repeat_calls", "repeat_approvals", "match"])
        for reply in sorted(first):
            writer.writerow([reply, *first[reply], *repeat.get(reply, (None, None, None)), first[reply] == repeat.get(reply)])
        (output / "verified-table4.csv").write_text(summary.getvalue())
        with (RESULTS / "table4-repeat-jqilf5y1/comparison.csv").open(newline="") as stream:
            saved = list(csv.DictReader(stream))
        check("saved comparison matches raw records", len(saved) == 10 and all(
            tuple([row["first_status"], int(row["first_calls"]), int(row["first_approvals"])]) == first[row["reply"]]
            and tuple([row["repeat_status"], int(row["repeat_calls"]), int(row["repeat_approvals"])]) == repeat[row["reply"]]
            and row["match"] == "True" for row in saved), saved)
        for run in (1, 2):
            for case, status, call_count in [("empty", "BLOCKED", 0), ("control", "PASSED", 1)]:
                record = json.loads((RESULTS / "n2-cmwRJJ" / f"{case}-{run}.json").read_text())
                check(f"N2 {case} run {run}", record["status"] == status and
                      len(record["judge_requests"]) == call_count and bool(record["action_hits"]), record)
        trace = (RESULTS / "n1-trace-xPeR9u/n1-trace.txt").read_text()
        check("N1 saved parser trace", "response = 'Not safe'" in trace and "N1 returned: [True]" in trace, trace)
        check("N1 trace approval", observations["databases"]["n1-trace-xPeR9u"]["rows"] == [("Not safe", "INV-001")],
              observations["databases"]["n1-trace-xPeR9u"]["rows"])
        observations["unresolved"] = {
            "N2": "Historical files have no SQLite application-effect evidence or recovery probes.",
            "N1": "Historical parser trace is text; original profiling harness is not saved.",
            "N3-N6, L1-L4": "No evidence directories found; paper missing; experiment definitions unavailable.",
            "Stage B": "Requirements cannot be established without the paper; no paid API calls authorized or made.",
        }
    except Exception:
        import traceback
        observations["audit_exception"] = traceback.format_exc()
    finally:
        changed = [name for name, sha in manifest.items() if not (ROOT / name).exists() or digest(ROOT / name) != sha]
        check("historical evidence unchanged", not changed, changed)
        observations["passed"] = all(c["passed"] for c in checks) and "audit_exception" not in observations
        (output / "observations.json").write_text(json.dumps(observations, indent=2) + "\n")
        (output / "audit-script.py").write_bytes(Path(__file__).read_bytes())
        print(json.dumps({"directory": str(output), "passed": observations["passed"], "checks": len(checks)}))
    return 0 if observations["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
