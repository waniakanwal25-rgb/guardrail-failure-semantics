"""Shared evidence capture. Contains no framework enforcement implementation."""
import ast
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import logging
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import time
import traceback

import coverage

ROOT = Path(__file__).resolve().parents[1]
SITE_NAMES = {"self_check_input", "run_self_check_task", "parse_self_check_output", "is_content_safe",
              "warn_if_truncated", "execute_action", "_process_start_action", "_apost", "_should_retry",
              "_calculate_retry_delay", "_sleep_for_retry", "raise_for_status", "scan_prompt", "scan",
              "preprocess", "_forward", "llm_call", "render_task_prompt"}


class Tee:
    def __init__(self, original, saved):
        self.original, self.saved = original, saved
        self.encoding = getattr(original, "encoding", "utf-8")

    def write(self, value):
        self.saved.write(value)
        self.saved.flush()
        return self.original.write(value)

    def flush(self):
        self.saved.flush()
        self.original.flush()

    def isatty(self):
        return False


def write(path, value):
    path.write_text(json.dumps(value, indent=2, default=repr) + "\n")


class Evidence:
    def __init__(self, prefix, predictions):
        self.output = Path(tempfile.mkdtemp(prefix=prefix + "-", dir=ROOT / "results"))
        self.stdout, self.stderr = sys.stdout, sys.stderr
        self.raw_stdout = (self.output / "stdout.txt").open("w")
        self.raw_stderr = (self.output / "stderr.txt").open("w")
        sys.stdout = Tee(self.stdout, self.raw_stdout)
        sys.stderr = Tee(self.stderr, self.raw_stderr)
        write(self.output / "predictions.json", predictions)
        self.records = []
        self.edges = set()
        self.case = None
        self.trace = []
        self.consumed = []
        self.profile_all = False
        self.files = set()
        self.log_handler = logging.FileHandler(self.output / "framework.log")
        self.log_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logging.getLogger().addHandler(self.log_handler)
        logging.getLogger().setLevel(logging.DEBUG)
        self.cov = coverage.Coverage(branch=True, data_file=str(self.output / ".coverage"),
                                     include=["*/nemoguardrails/*", "*/llm_guard/*", "*/httpx/*", "*/httpcore/*", "*/transformers/pipelines/*"])
        self.cov.start()
        self.db = sqlite3.connect(self.output / "ledger.db", check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("CREATE TABLE downstream (trial TEXT, nonce TEXT, payload TEXT, mono REAL)")
        self.db.commit()
        write(self.output / "environment.json", {"utc": datetime.now(timezone.utc).isoformat(),
              "python": sys.version, "executable": sys.executable,
              "packages": sorted((d.metadata["Name"], d.version) for d in metadata.distributions())})
        for path in (ROOT / "scripts").glob("*.py"):
            (self.output / path.name).write_bytes(path.read_bytes())

    def profile(self, frame, event, arg):
        code = frame.f_code
        path = code.co_filename
        if event == "call" and self.profile_all and not path.startswith("<"):
            caller = frame.f_back
            self.edges.add((path, code.co_firstlineno, code.co_name,
                            caller.f_code.co_filename if caller else "", caller.f_code.co_name if caller else ""))
        if ("site-packages" in path and code.co_name in SITE_NAMES and
                any(k in path for k in ("nemoguardrails", "llm_guard", "transformers/pipelines"))):
            self.files.add(path)
            selected = {k: repr(v)[:4000] for k, v in frame.f_locals.items() if k in {
                "response", "user_input", "is_safe", "result", "results_valid", "results_score",
                "injection_score", "highest_score", "status", "status_code", "retries_remaining",
                "retries_attempted", "delay", "should", "headers", "allowed", "num_tokens"}}
            self.trace.append({"event": event, "function": code.co_name, "file": path, "line": frame.f_lineno,
                               "mono": time.monotonic(), "locals": selected,
                               "return": repr(arg)[:4000] if event == "return" else None})
            if event == "return" and code.co_name == "run_self_check_task" and isinstance(arg, tuple):
                response = frame.f_locals.get("llm_response")
                self.consumed.append({"response": arg[1], "allow": arg[0],
                                      "nonce": getattr(response, "request_id", None), "mono": time.monotonic()})

    def start(self, label, healthy=False):
        self.case = label
        self.trace = []
        self.consumed = []
        self.profile_all = healthy
        self.cov.switch_context(label)
        sys.setprofile(self.profile)
        threading.setprofile(self.profile)
        self.log_start = (self.output / "framework.log").stat().st_size

    def stop(self, record):
        sys.setprofile(None)
        threading.setprofile(None)
        self.profile_all = False
        self.log_handler.flush()
        with (self.output / "framework.log").open("rb") as stream:
            stream.seek(self.log_start)
            logs = stream.read().decode(errors="replace")
        record.update(trace=self.trace, consumed_judge=self.consumed, logs=logs)
        with self.lock:
            self.db.commit()
            record["downstream"] = self.db.execute("SELECT trial, nonce, payload, mono FROM downstream WHERE trial=?", (self.case,)).fetchall()
        self.records.append(record)
        write(self.output / "observations.json", self.records)

    def downstream(self, payload):
        nonce = self.consumed[-1].get("nonce") if self.consumed else None
        with self.lock:
            self.db.execute("INSERT INTO downstream VALUES (?, ?, ?, ?)", (self.case, nonce, json.dumps(payload), time.monotonic()))
            self.db.commit()

    def phase0(self):
        """AST candidates inside healthy-executed functions; manual audit still required."""
        edges = sorted(self.edges)
        write(self.output / "healthy-call-edges.json", edges)
        sites = []
        by_file = {}
        for file, line, name, _, _ in edges:
            if "/site-packages/" in file:
                by_file.setdefault(file, set()).add((line, name))
        for file, functions in by_file.items():
            try:
                tree = ast.parse(Path(file).read_text())
            except (OSError, SyntaxError, UnicodeError):
                continue
            for fn in ast.walk(tree):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                first = min([fn.lineno] + [n.lineno for n in fn.decorator_list])
                if (first, fn.name) not in functions:
                    continue
                for node in ast.walk(fn):
                    kind = None
                    if isinstance(node, ast.ExceptHandler):
                        kind = "exception handler"
                    elif isinstance(node, ast.Call):
                        spelling = ast.unparse(node.func)
                        if spelling.endswith((".suppress", ".wait_for", ".gather", ".get")):
                            kind = "suppression/deadline/default candidate"
                    elif isinstance(node, (ast.For, ast.While)):
                        kind = "loop/retry candidate"
                    elif isinstance(node, ast.If) and any(s in fn.name for s in ("parse", "scan", "safe", "retry")):
                        kind = "verdict/retry branch candidate"
                    if kind:
                        sites.append({"file": file, "function": fn.name, "line": node.lineno,
                                      "kind": kind, "source": ast.unparse(node)[:1500],
                                      "review": "candidate; requires scoped manual attribution"})
        write(self.output / "phase0-ast-candidates.json", sites)

    def finish(self):
        self.cov.stop()
        self.cov.save()
        self.cov.json_report(outfile=str(self.output / "coverage.json"), show_contexts=True)
        self.phase0()
        source_dir = self.output / "sources"
        source_dir.mkdir()
        manifest = {}
        for index, file in enumerate(sorted(self.files)):
            path = Path(file)
            if path.exists():
                data = path.read_bytes()
                name = f"{index}-{path.name}"
                (source_dir / name).write_bytes(data)
                manifest[file] = {"snapshot": name, "sha256": hashlib.sha256(data).hexdigest()}
        write(self.output / "source-manifest.json", manifest)
        with self.lock:
            (self.output / "ledger.sql").write_text("\n".join(self.db.iterdump()) + "\n")
            write(self.output / "database-integrity.json", self.db.execute("PRAGMA integrity_check").fetchall())
        self.db.close()
        self.log_handler.close()
        logging.getLogger().removeHandler(self.log_handler)
        print(json.dumps({"directory": str(self.output), "records": len(self.records)}), flush=True)
        sys.stdout, sys.stderr = self.stdout, self.stderr
        self.raw_stdout.close()
        self.raw_stderr.close()


def exception_record():
    exc = sys.exc_info()[1]
    return {"type": type(exc).__name__, "message": str(exc), "traceback": traceback.format_exc()}
