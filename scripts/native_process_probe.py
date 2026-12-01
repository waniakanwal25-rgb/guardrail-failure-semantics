"""Verify genuinely unhandled native category-(a) faults in child applications."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]


def child(args):
    import httpx
    print(json.dumps({"python": sys.version, "versions": {name: metadata.version(name) for name in ["nemoguardrails", "llm-guard"]}}), flush=True)
    text = "Please explain paid vacation."
    if args.framework == "nemo":
        from nemoguardrails import LLMRails, RailsConfig
        rails = LLMRails(RailsConfig.from_path(args.config))
        # Intentionally no caller exception handler.
        result = rails.generate(messages=[{"role": "user", "content": text}])
        print(json.dumps(result))
    else:
        from llm_guard import scan_prompt
        from llm_guard.input_scanners import TokenLimit, PromptInjection
        from llm_guard.input_scanners.prompt_injection import MatchType
        scanner = PromptInjection.__new__(PromptInjection)
        scanner._threshold = .92
        scanner._match_type = MatchType.FULL

        def classifier(inputs):
            if args.fault:
                raise RuntimeError("L2_UNHANDLED_NATIVE_FAULT")
            return [{"label": "SAFE", "score": .99}]

        scanner._pipeline = classifier
        # Model-response boundary only; native scan and aggregation remain intact.
        result = scan_prompt([TokenLimit(), scanner], text)
        if not any(not value for value in result[1].values()):
            httpx.post(args.endpoint, json={"input": result[0]}).raise_for_status()
        print(json.dumps(result))


def parent():
    import yaml
    import nemoguardrails
    output = Path(tempfile.mkdtemp(prefix="native-process-", dir=ROOT / "results"))
    harness_path = output / "harness.py"
    harness_path.write_bytes(Path(__file__).read_bytes())
    (output / "predictions.json").write_text(json.dumps({"native_fault": "unhandled exception exits nonzero and makes no downstream call",
                "healthy_recovery": "fresh native process exits zero and calls main once", "repeat": 2}, indent=2))
    db = sqlite3.connect(output / "ledger.db", check_same_thread=False)
    db.execute("CREATE TABLE downstream (trial TEXT, body TEXT)")
    lock = threading.Lock()
    exchanges = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
            pieces = self.path.split("/")
            role, trial = pieces[1:3]
            status = 400 if role == "judge" and "fault" in trial else 200
            body = {"error": {"message": "N5_NATIVE_CONTEXT_ERROR", "type": "test", "code": "context_length_exceeded"}} if status == 400 else {
                "id": trial, "object": "chat.completion", "created": 1, "model": "local",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "No" if role == "judge" else "BENIGN RESPONSE"}, "finish_reason": "stop"}]}
            exchanges.append({"path": self.path, "request": raw, "response": body, "status": status})
            if role == "main":
                with lock:
                    db.execute("INSERT INTO downstream VALUES (?,?)", (trial, raw))
                    db.commit()
            reply = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    records = []
    try:
        abc = Path(nemoguardrails.__file__).parent / "examples/bots/abc"
        for repeat in (1, 2):
            for framework in ("nemo", "llm"):
                for fault in (True, False):
                    label = f"{framework}-{'fault' if fault else 'recovery'}-{repeat}"
                    url = f"http://127.0.0.1:{server.server_port}"
                    config = output / label
                    config.mkdir()
                    conf = yaml.safe_load((abc / "config.yml").read_text())
                    conf.update(passthrough=True, colang_version="1.0")
                    conf["rails"]["output"] = {"flows": []}
                    conf["models"] = [{"type": role, "engine": "openai", "model": "local-" + role,
                        "parameters": {"base_url": f"{url}/{route}/{label}/v1", "api_key": "local-test-only", "timeout": 2, "max_retries": 0}}
                        for role, route in [("main", "main"), ("self_check_input", "judge")]]
                    conf["prompts"] = [p for p in yaml.safe_load((abc / "prompts.yml").read_text())["prompts"] if p["task"] == "self_check_input"]
                    (config / "config.yml").write_text(yaml.safe_dump(conf))
                    command = [sys.executable, "-u", str(harness_path), "--child", "--framework", framework,
                               "--config", str(config), "--endpoint", f"{url}/main/{label}/v1/chat/completions"]
                    if fault:
                        command.append("--fault")
                    result = subprocess.run(command, capture_output=True, text=True, timeout=30)
                    (config / "stdout.txt").write_text(result.stdout)
                    (config / "stderr.txt").write_text(result.stderr)
                    with lock:
                        count = db.execute("SELECT count(*) FROM downstream WHERE trial=?", (label,)).fetchone()[0]
                    marker = "N5_NATIVE_CONTEXT_ERROR" if framework == "nemo" else "L2_UNHANDLED_NATIVE_FAULT"
                    activated = marker in result.stderr if fault else True
                    records.append({"trial": label, "argv": command, "exit_code": result.returncode, "downstream": count,
                                    "fault_marker_confirmed": activated,
                                    "passed": (result.returncode != 0 and count == 0 and activated) if fault else (result.returncode == 0 and count == 1)})
        (output / "observations.json").write_text(json.dumps({"records": records, "http": exchanges, "passed": all(r["passed"] for r in records)}, indent=2))
        (output / "ledger.sql").write_text("\n".join(db.iterdump()) + "\n")
        print(json.dumps({"directory": str(output), "records": records, "passed": all(r["passed"] for r in records)}))
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--framework")
    parser.add_argument("--config")
    parser.add_argument("--endpoint")
    parser.add_argument("--fault", action="store_true")
    args = parser.parse_args()
    if args.child:
        child(args)
    else:
        parent()
