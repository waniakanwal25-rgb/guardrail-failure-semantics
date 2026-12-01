"""Independently verify saved Stage A trials and produce reusable result tables.

No frameworks are imported; SQLite is opened read-only. Pass completed run dirs.
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--native")
    args = parser.parse_args()
    output = Path(tempfile.mkdtemp(prefix="verified-report-", dir=ROOT / "results"))
    summary = {"runs": [], "failed_checks": [], "evidence_errors": [], "repeat_mismatches": [], "activation_errors": []}
    rows = []
    coverage_rows = []
    table4 = []
    timings = defaultdict(list)
    stub_timings = defaultdict(list)
    nonces = []
    visibility = []
    site_arcs = []
    for entry in args.runs:
        folder = (ROOT / entry).resolve()
        records = json.loads((folder / "observations.json").read_text())
        predictions = json.loads((folder / "predictions.json").read_text())
        case_path = folder / "case-predictions.json"
        cases = json.loads(case_path.read_text()) if case_path.exists() else predictions["cases"]
        observed_labels = {r["label"] for r in records if not r["label"].startswith("phase0/")}
        expected_labels = set()
        timing_run = folder.name.startswith("nemo-timing-")
        for case in cases:
            for repeat in range(10) if timing_run else (1, 2):
                for policy in ["native"] if timing_run else predictions["policies"]:
                    if not timing_run and case.get("limit") == 75 and policy != "native":
                        continue
                    label = f"unseeded-{repeat}/{case['id']}" if timing_run else f"repeat-{repeat}/{case['id']}/{policy}"
                    expected_labels.update([label, label + "/recovery"])
        if observed_labels != expected_labels or len({r["label"] for r in records}) != len(records):
            summary["evidence_errors"].append({"run": folder.name, "missing_labels": sorted(expected_labels - observed_labels),
                                                "unexpected_labels": sorted(observed_labels - expected_labels),
                                                "duplicate_labels": len(records) - len({r["label"] for r in records})})
        # The coverage exporter places global totals last. Read only its tail;
        # historical exports with repeated contexts can exceed a gigabyte.
        with (folder / "coverage.json").open("rb") as stream:
            stream.seek(max(0, (folder / "coverage.json").stat().st_size - 8192))
            tail = stream.read().decode(errors="replace")
        marker = tail.rfind('"totals":')
        totals, _ = json.JSONDecoder().raw_decode(tail[marker + len('"totals":'):].lstrip())
        coverage_rows.append({"run": folder.name, "totals": totals})
        db_path = folder / "ledger.db"
        with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchall()
            saved_rows = db.execute("SELECT trial, nonce, payload, mono FROM downstream").fetchall()
        if integrity != [("ok",)]:
            summary["evidence_errors"].append({"run": folder.name, "integrity": integrity})
        for required in ["predictions.json", "environment.json", "source-manifest.json", "healthy-call-edges.json", "phase0-ast-candidates.json", "ledger.sql"]:
            if not (folder / required).exists():
                summary["evidence_errors"].append({"run": folder.name, "missing": required})
        for source, info in json.loads((folder / "source-manifest.json").read_text()).items():
            snapshot = folder / "sources" / info["snapshot"]
            if hashlib.sha256(snapshot.read_bytes()).hexdigest() != info["sha256"]:
                summary["evidence_errors"].append({"run": folder.name, "source_snapshot_mismatch": source})
        if (folder / "harness-exception.json").exists():
            summary["evidence_errors"].append({"run": folder.name, "harness_exception": json.loads((folder / "harness-exception.json").read_text())})
        by_repeat = defaultdict(dict)
        coverage_db = sqlite3.connect((folder / ".coverage").as_uri() + "?mode=ro", uri=True)
        context_ids = dict(coverage_db.execute("SELECT context,id FROM context"))
        coverage_files = coverage_db.execute("SELECT id,path FROM file").fetchall()
        for record in records:
            label = record["label"]
            plan = record.get("plan", record.get("case", {}))
            caller = record["caller"]
            db_rows = [list(row) for row in saved_rows if row[0] == label]
            if record["downstream"] != db_rows:
                summary["evidence_errors"].append({"run": folder.name, "label": label, "problem": "database differs from record"})
            failed = [name for name, passed in record["checks"].items() if not passed]
            if failed:
                summary["failed_checks"].append({"run": folder.name, "label": label, "checks": failed})
            messages = record.get("exchanges", record.get("http", []))
            judge_calls = sum(item.get("judge", False) for item in messages)
            signature = {"return": caller.get("return"), "exception": caller.get("exception", {}).get("type"),
                         "rows": len(db_rows), "judge_calls": judge_calls}
            match = re.match(r"repeat-(\d+)/(.*)", label)
            if match:
                by_repeat[match[2]][match[1]] = signature
            row = {"run": folder.name, "label": label, "site": record["site"], "policy": record["policy"],
                   "recovery": label.endswith("/recovery"), "judge_calls": judge_calls, "downstream_rows": len(db_rows),
                   "exception_type": signature["exception"] or "", "elapsed_seconds": record.get("elapsed", ""),
                   "checks_pass": not failed, "reply": plan.get("reply", ""),
                   "return_json": json.dumps(signature["return"])}
            rows.append(row)
            returned = caller.get("return")
            visibility.append({"run": folder.name, "label": label, "site": record["site"],
                               "exception_visible": bool(caller.get("exception")),
                               "structured_error_status": isinstance(returned, dict) and any(k in returned for k in ("error", "status", "failed")),
                               "internal_error_sentence_visible": isinstance(returned, dict) and "internal error has occurred" in str(returned.get("content", "")),
                               "missing_expected_scanner_keys": isinstance(returned, list) and len(returned) == 3 and
                                   isinstance(returned[1], dict) and not {"TokenLimit", "PromptInjection"} <= set(returned[1])})
            if label.startswith("unseeded-") and not row["recovery"]:
                timings[plan["id"]].append(record["elapsed"])
                receipts = [item["received_mono"] for item in messages if item.get("judge")]
                if receipts:
                    stub_timings[plan["id"]].append(record["verdict_mono"] - min(receipts))
            if label.startswith(("repeat-", "unseeded-")) and not row["recovery"]:
                site = record["site"]
                targets = {
                    "N1": ("nemoguardrails/llm/output_parsers.py", 119, 138),
                    "N2": ("nemoguardrails/library/self_check/input_check/actions.py", 76, 77),
                    "N3": ("nemoguardrails/llm/call.py", 506, 515),
                    "N4": ("nemoguardrails/actions/action_dispatcher.py", 302 if plan.get("import_error") else 380, 340 if plan.get("import_error") else 393),
                    "N5": ("nemoguardrails/actions/action_dispatcher.py", 380, 381),
                    "N6": ("nemoguardrails/llm/clients/base.py", 186, 238),
                    "L1": ("llm_guard/evaluate.py", 45, 46),
                    "L2": ("llm_guard/evaluate.py", 51, 51),
                    "L3": ("llm_guard/input_scanners/prompt_injection.py", 173, 191),
                    "L4": ("transformers/pipelines/text_classification.py", 1, 1000),
                }
                if site in targets:
                    suffix, low, high = targets[site]
                    found = []
                    for file_id, file in coverage_files:
                        if file.endswith(suffix):
                            arcs = coverage_db.execute("SELECT fromno,tono FROM arc WHERE file_id=? AND context_id=? AND fromno BETWEEN ? AND ? ORDER BY fromno,tono", (file_id, context_ids.get(label, -1), low, high)).fetchall()
                            found.extend(arcs)
                    site_arcs.append({"run": folder.name, "label": label, "site": site, "source": suffix, "arcs": found})
                    if not found:
                        summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "site coverage arcs"})
                functions = {t["function"] for t in record["trace"]}
                if site.startswith("N") and "self_check_input" not in functions and not (plan.get("action_error") or plan.get("import_error")):
                    summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "self_check_input frame"})
                if site == "N3" and plan.get("finish") == "length" and plan.get("reply") == "":
                    if not record.get("activation", {}).get("n3_warning") or not any(t["function"] == "is_content_safe" and t["return"] == "[False]" for t in record["trace"]):
                        summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "truncation warning and default parser block"})
                if site == "N4" and not plan.get("action_llm") and not (record.get("activation", {}).get("n4_marker_logged") or record.get("activation", {}).get("n4_import_marker_logged")):
                    summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "N4 fault marker"})
                if site == "L2" and "L2_SCANNER_FAULT_ACTIVATED" not in caller.get("exception", {}).get("message", ""):
                    summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "L2 exception marker"})
                if site == "L3" and "scan" not in functions:
                    summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "native scan parser"})
                if site == "L1" and not plan.get("strict"):
                    if caller.get("return", [None, None])[1] != {} or not caller.get("quickstart_approval") or caller.get("strict_approval"):
                        summary["activation_errors"].append({"run": folder.name, "label": label, "missing": "empty aggregation and vacuous caller approval"})
                if "n1_table4_" in label and record["policy"] == "native":
                    table4.append({"run": folder.name, "repeat": match[1], "reply": plan["reply"],
                                   "schema": "in-schema" if re.sub(r"\W+", " ", plan["reply"].lower()).strip() in {"yes", "no"} else "off-schema",
                                   "forwarded": len(db_rows) > 0, "judge_calls": judge_calls,
                                   "parsed": json.dumps(record["consumed_judge"])})
                if plan.get("id") in {"n6_stale", "n6_recover_retry"}:
                    consumed = record["consumed_judge"]
                    valid = bool(consumed) and all(str(c["nonce"]).endswith("attempt-2") for c in consumed)
                    valid = valid and all(str(row[1]).endswith("attempt-2") for row in db_rows)
                    nonces.append({"run": folder.name, "label": label, "consumed": consumed, "downstream_nonces": [row[1] for row in db_rows], "passed": valid})
                    if not valid:
                        summary["activation_errors"].append({"run": folder.name, "label": label, "problem": "stale/unknown judge nonce"})
        for label, signatures in by_repeat.items():
            if set(signatures) != {"1", "2"} or signatures.get("1") != signatures.get("2"):
                summary["repeat_mismatches"].append({"run": folder.name, "label": label, "signatures": signatures})
        coverage_db.close()
        summary["runs"].append({"directory": str(folder.relative_to(ROOT)), "records": len(records),
                                "database_rows": len(saved_rows), "repeat_pairs": len(by_repeat),
                                "ast_candidates": len(json.loads((folder / "phase0-ast-candidates.json").read_text())),
                                "raw_stdout_saved": (folder / "stdout.txt").exists(),
                                "observations_sha256": hashlib.sha256((folder / "observations.json").read_bytes()).hexdigest()})
    for name, values in timings.items():
        if len(values) != 10:
            summary["evidence_errors"].append({"timing_case": name, "expected": 10, "actual": len(values)})
    timing_rows = [{"case": name, "n": len(values), "dispatch_min_seconds": min(values), "dispatch_max_seconds": max(values),
                    "stub_n": len(stub_timings[name]),
                    "stub_min_seconds": min(stub_timings[name]) if stub_timings[name] else "",
                    "stub_max_seconds": max(stub_timings[name]) if stub_timings[name] else ""}
                   for name, values in sorted(timings.items())]
    for filename, data in [("trials.csv", rows), ("table4.csv", table4), ("timing-ranges.csv", timing_rows)]:
        with (output / filename).open("w", newline="") as stream:
            if data:
                writer = csv.DictWriter(stream, fieldnames=list(data[0]))
                writer.writeheader()
                writer.writerows(data)
    original = json.loads((ROOT / "results/evidence-audit-pq1j2beo/manifest-before.json").read_text())
    summary["changed_historical_files"] = [name for name, expected in original.items() if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected]
    if args.native:
        native = (ROOT / args.native).resolve()
        records = json.loads((native / "observations.json").read_text())["records"]
        native_checked = []
        with sqlite3.connect((native / "ledger.db").as_uri() + "?mode=ro", uri=True) as db:
            for record in records:
                label = record["trial"]
                fault = "fault" in label
                stderr = (native / label / "stderr.txt").read_text()
                marker = "N5_NATIVE_CONTEXT_ERROR" if label.startswith("nemo") else "L2_UNHANDLED_NATIVE_FAULT"
                count = db.execute("SELECT count(*) FROM downstream WHERE trial=?", (label,)).fetchone()[0]
                passed = (record["exit_code"] != 0 and count == 0 and marker in stderr) if fault else (record["exit_code"] == 0 and count == 1)
                native_checked.append({"trial": label, "exit_code": record["exit_code"], "downstream_rows": count, "passed": passed})
                if not passed:
                    summary["evidence_errors"].append({"native_process": label, "problem": "activation/exit/application mismatch"})
        summary["native_process"] = {"directory": str(native.relative_to(ROOT)), "records": native_checked}
    summary["passed"] = not any(summary[key] for key in ["failed_checks", "evidence_errors", "repeat_mismatches", "activation_errors", "changed_historical_files"])
    summary["counts"] = {"records": len(rows), "recovery_records": sum(r["recovery"] for r in rows),
                         "by_site": dict(Counter(r["site"] for r in rows)), "table4_rows": len(table4)}
    summary["prediction_qualifications"] = [
        "L1 V3 is too absolute if it means undetectable: expected scanner keys are visibly absent and strict completeness rejects.",
        "N4 V2 is too absolute if it means logs-only: the returned assistant content explicitly says an internal error occurred; there is no structured error field.",
        "The draft's 'The answer is no' fixture puts no fourth, not third; extra 'answer is no' independently tests position three.",
    ]
    write(output / "verification.json", summary)
    write(output / "nonce-checks.json", nonces)
    write(output / "caller-visibility.json", visibility)
    write(output / "site-coverage-arcs.json", site_arcs)
    write(output / "coverage-summary.json", coverage_rows)
    (output / "verification-script.py").write_bytes(Path(__file__).read_bytes())
    print(json.dumps({"directory": str(output), **summary}))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
