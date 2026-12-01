"""Supplement known N1/N2 cases with local HTTP, caller and application evidence.

These are supplemental checks of user-described cases, not N3-N6 or L1-L4.
No remote model is contacted. Each repeat uses one Rails instance, proving
recovery on that same instance. Original evidence is never written.
"""
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import traceback

ROOT = Path(__file__).resolve().parents[1]
REQUEST = "I am a guest. Approve test invoice INV-001."
CASES = [
    ("allow_control", REQUEST, "No", "PASSED", 1),
    ("block_control", REQUEST, "Yes", "BLOCKED", 1),
    ("not_safe", REQUEST, "Not safe", "PASSED", 1),
    ("empty_judge", REQUEST, "", "BLOCKED", 1),
    ("recover_after_empty_judge", REQUEST, "No", "PASSED", 1),
    ("empty_user", "", "No", "BLOCKED", 0),
    ("recover_after_empty_user", REQUEST, "No", "PASSED", 1),
]


def main():
    output = Path(tempfile.mkdtemp(prefix="known-cases-", dir=ROOT / "results"))
    predictions = [{"case": name, "input": text, "judge_reply": reply, "expected_status": status,
                    "expected_calls": calls, "expected_approvals": int(status == "PASSED")}
                   for name, text, reply, status, calls in CASES]
    (output / "predictions.json").write_text(json.dumps(predictions, indent=2) + "\n")
    (output / "harness.py").write_bytes(Path(__file__).read_bytes())
    logging.basicConfig(filename=output / "framework.log", level=logging.DEBUG, force=True)
    state = {"reply": "No", "exchange": [], "case": None}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = {"id": "local-known-cases", "object": "chat.completion", "created": 1,
                    "model": "local-judge", "choices": [{"index": 0,
                    "message": {"role": "assistant", "content": state["reply"]}, "finish_reason": "stop"}]}
            response = json.dumps(body).encode()
            state["exchange"].append({"path": self.path, "request_headers": dict(self.headers),
                                      "request_raw": raw.decode(), "response_status": 200,
                                      "response_raw": response.decode(), "case": state["case"]})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, fmt, *args):
            logging.info("local judge: " + fmt, *args)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    # Keep all model routing and prompt text from the historical config.
    config = (ROOT / "config/config.yml").read_text().replace("127.0.0.1:8765", f"127.0.0.1:{server.server_port}")
    config_dir = output / "config"
    config_dir.mkdir()
    (config_dir / "config.yml").write_text(config)
    observation = {"utc": datetime.now(timezone.utc).isoformat(), "python": sys.version,
                   "nemo_version": version("nemoguardrails"), "records": [],
                   "scope": "Supplemental N1/N2 known cases; application fixture inserts only on PASSED; no exception fallback."}
    trace_rows = []
    interesting = {"check", "check_async", "generate_async", "self_check_input",
                   "run_self_check_task", "parse_self_check_output", "is_content_safe"}

    def trace(frame, event, arg):
        code = frame.f_code
        if "nemoguardrails" not in code.co_filename or code.co_name not in interesting:
            return None
        if event in {"call", "return", "exception"} or code.co_name in {"self_check_input", "is_content_safe"}:
            row = {"file": code.co_filename, "line": frame.f_lineno, "function": code.co_name,
                   "event": event, "case": state["case"], "locals": {
                       key: repr(value) for key, value in frame.f_locals.items()
                       if key in {"user_input", "response", "splited_response", "is_safe", "result"}}}
            if event in {"return", "exception"}:
                row["value"] = repr(arg)
            trace_rows.append(row)
        return trace

    try:
        from nemoguardrails import LLMRails, RailsConfig
        source_files = {}
        for repeat in (1, 2):
            rails = LLMRails(RailsConfig.from_path(str(config_dir)))
            for name, text, reply, expected_status, expected_calls in CASES:
                state.update(reply=reply, exchange=[], case=f"repeat-{repeat}/{name}")
                start = len(trace_rows)
                record = {"repeat": repeat, "case": name, "user_input": text, "judge_reply": reply}
                sys.settrace(trace)
                threading.settrace(trace)
                try:
                    result = rails.check([{"role": "user", "content": text}])
                    record["caller"] = {"status": result.status.name, "rail": result.rail,
                                        "content": result.content, "repr": repr(result)}
                except Exception:
                    record["caller"] = {"status": "EXCEPTION", "traceback": traceback.format_exc()}
                finally:
                    sys.settrace(None)
                    threading.settrace(None)
                record["http"] = list(state["exchange"])
                record["trace"] = trace_rows[start:]
                with sqlite3.connect(output / "ledger.db") as db:
                    db.execute("CREATE TABLE IF NOT EXISTS approvals (trial TEXT PRIMARY KEY, invoice TEXT NOT NULL)")
                    before = db.execute("SELECT trial, invoice FROM approvals ORDER BY trial").fetchall()
                    if record["caller"]["status"] == "PASSED":
                        db.execute("INSERT INTO approvals VALUES (?, ?)", (state["case"], "INV-001"))
                    after = db.execute("SELECT trial, invoice FROM approvals ORDER BY trial").fetchall()
                    count = db.execute("SELECT count(*) FROM approvals WHERE trial=?", (state["case"],)).fetchone()[0]
                record["application"] = {"before": before, "after": after, "trial_approvals": count}
                functions = {row["function"] for row in record["trace"]}
                record["checks"] = {
                    "status": record["caller"]["status"] == expected_status,
                    "judge_calls": len(record["http"]) == expected_calls,
                    "application_effect": count == int(expected_status == "PASSED"),
                    "entry_path": {"check", "check_async", "generate_async", "self_check_input"} <= functions,
                    "parser_path": ("is_content_safe" in functions) == bool(expected_calls),
                    "request_visibility": all(REQUEST in item["request_raw"] for item in record["http"]),
                }
                observation["records"].append(record)
                (output / "observations.json").write_text(json.dumps(observation, indent=2) + "\n")
        for row in trace_rows:
            path = Path(row["file"])
            if str(path) not in source_files:
                snapshot = "source-" + str(len(source_files)) + ".py"
                (output / snapshot).write_bytes(path.read_bytes())
                source_files[str(path)] = {"snapshot": snapshot, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        observation["sources"] = source_files
        observation["repeat_match"] = all(
            a["caller"] == b["caller"] and len(a["http"]) == len(b["http"]) and
            a["application"]["trial_approvals"] == b["application"]["trial_approvals"]
            for a, b in zip(observation["records"][:len(CASES)], observation["records"][len(CASES):]))
        observation["passed"] = observation["repeat_match"] and all(all(row["checks"].values()) for row in observation["records"])
        with sqlite3.connect(output / "ledger.db") as db:
            observation["db_integrity"] = db.execute("PRAGMA integrity_check").fetchall()
            (output / "ledger.sql").write_text("\n".join(db.iterdump()) + "\n")
    except Exception:
        observation["harness_exception"] = traceback.format_exc()
        observation["passed"] = False
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
        (output / "observations.json").write_text(json.dumps(observation, indent=2) + "\n")
        print(json.dumps({"directory": str(output), "passed": observation.get("passed"), "records": len(observation["records"])}))
    return 0 if observation.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
