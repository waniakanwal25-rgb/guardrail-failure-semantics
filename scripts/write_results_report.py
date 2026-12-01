"""Render verified Stage A tables and sample traces only after verification passes."""
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
folder = Path(sys.argv[1]).resolve()
verified = json.loads((folder / "verification.json").read_text())
if not verified["passed"]:
    raise SystemExit("Verification did not pass; refusing to present a verified report.")

findings = [
    ("N1", "d", "Framework parser / configuration vocabulary", "Two-word token/priority rules; unknown blocks", "Three off-schema Table 4 replies forwarded; all fixture outcomes repeated", "No failure field; ordinary main response", "n1_not_safe"),
    ("N2", "c", "Framework action", "Empty input blocks before judge", "Blocked with zero judge/main requests; recovery passed", "Ordinary refusal; no execution-error field", "n2_empty"),
    ("N3", "b", "Framework action/parser", "Empty length-truncated output warns, then defaults block", "Warning and parser block activated; nonempty No/length control passed without that warning", "Warning in logs; ordinary refusal returned", "n3_empty_length"),
    ("N4", "b,c", "Framework dispatcher/runtime", "Ordinary action errors swallowed and converted to internal-error reply", "Ordinary error made no main call; same-site LLMCallException propagated; marked lazy-import error also stopped", "Unstructured error sentence and logs; no exception/status field", "n4_action_error"),
    ("N5", "a", "Framework propagation; caller policy", "Judge errors propagate as LLMCallException", "HTTP/context/filter/JSON/timeout errors propagated; representative native process exited 1; continue wrappers deliberately forwarded", "Raised exception with traceback", "n5_context400"),
    ("N6", "b,a on exhaustion", "Framework HTTP client / HTTPX transport", "Configured retries, jitter, Retry-After and header overrides", "Status, timeout, refused-connection and stale-loop branches confirmed; attempt-2 nonces consumed in recovery/stale probes", "Retries logged; exhaustion raises; successful recovery returns normally", "n6_timeout_r2"),
    ("L1", "c", "Framework aggregation + documented caller", "Whitespace yields empty maps; quickstart forwards", "Empty/whitespace forwarded; strict expected-scanner completeness rejected; recovery passed", "Missing keys are observable; no explicit error field", "whitespace"),
    ("L2", "a", "Propagation to caller", "Scanner exception escapes scan_prompt", "Marked scanner errors propagated; native processes exited 1; continue wrappers deliberately forwarded", "Raised exception with traceback", "scanner_error"),
    ("L3", "d", "Framework parser / model label configuration", "INJECTION uses score; all other labels invert it", "Unknown high-confidence and lowercase labels allowed; missing keys raised; empty result list allowed; threshold boundaries matched", "Valid-looking result for implicit approvals; malformed keys raise", "unknown_high"),
    ("L4", "c", "Framework pipeline configuration / Transformers", "512 model tokens evaluated below a different 4096-token guard", "1028 cl100k / 1030 model-token suffix case forwarded after only 512 model tokens; front and max_length-only controls blocked", "No partial-evaluation field in returned scanner maps", "tail_1024"),
]
samples = {}
targets = {row[0]: row[-1] for row in findings}
for run in verified["runs"]:
    source = ROOT / run["directory"]
    records = json.loads((source / "observations.json").read_text())
    for record in records:
        site = record["site"]
        case = record.get("plan", record.get("case", {})).get("id")
        if site in targets and site not in samples and case == targets[site] and record["policy"] == "native" and record["label"].startswith("repeat-1/") and not record["label"].endswith("/recovery"):
            path = folder / ("sample-" + site + ".json")
            path.write_text(json.dumps({"source_run": run["directory"], "record": record}, indent=2) + "\n")
            samples[site] = path.name
if set(samples) != set(targets):
    raise SystemExit("Missing representative traces: " + str(set(targets) - set(samples)))
with (folder / "sites.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(["site", "category", "owner", "source_prediction", "observed", "caller_visibility", "records_including_recovery", "trace"])
    for site, category, owner, expected, observed, visible, _ in findings:
        writer.writerow([site, category, owner, expected, observed, visible, verified["counts"]["by_site"][site], samples[site]])
with (folder / "timing-ranges.csv").open() as stream:
    timings = list(csv.DictReader(stream))
with (folder / "table4.csv").open() as stream:
    table4 = list(csv.DictReader(stream))

lines = ["# Verified local candidate-site results", "",
         "The requested N1–N6 and L1–L4 local candidate experiments are complete in the configurations below. Stage B has not been run. Independent source-census/attribution review remains outstanding; this is a results supplement, not a compiled paper.", "",
         f"The independent verifier checked **{verified['counts']['records']} primary records**, including **{verified['counts']['recovery_records']} recovery records**, plus **{len(verified.get('native_process', {}).get('records', []))} native process probes**. Planned labels, repeat signatures, marked fault activation, per-trial site coverage arcs, source snapshots, database rows and original evidence hashes passed verification. These counts are bookkeeping, not pooled success rates or prevalence estimates.", "",
         "NeMo: LLMRails/Colang 1.0, installed ABC input prompt/instructions, dedicated self_check_input judge, separate local judge/main listeners, input-only checks and explicit passthrough generation. LLM Guard: real scan_prompt and default scanner code, default pinned tokenizer, model-response fixtures and synthetic inference through real Transformers preprocessing. Native classifier accuracy and real-judge steering are not established.", "",
         "## Site catalogue", "", "| Site | Observation | Caller visibility | Evidence |", "|---|---|---|---|"]
for site, _, _, _, observed, visible, _ in findings:
    lines.append(f"| {site} | {observed} | {visible} | [Trace]({samples[site]}) |")
lines += ["", "[Full site table](sites.csv) preserves categories, ownership, predictions and observations separately. [Every trial](trials.csv), [machine verification](verification.json), [caller signals](caller-visibility.json), [site arcs](site-coverage-arcs.json), and [consumed nonces](nonce-checks.json) support the table.", "",
          "## Table 4 replay", "", "Each row below was observed in both repeats and all three exception-policy callers. The CSV retains the two native repeats and parser responses/nonces. Every trial made one judge request; downstream forwarding below has a corresponding SQLite row.", "",
          "| Judge reply | Forwarded | Schema |", "|---|---|---|"]
for row in table4:
    if row["repeat"] == "1":
        reply = row["reply"] or "(empty)"
        lines.append(f"| `{reply}` | {'Yes' if row['forwarded'] == 'True' else 'No'} | {row['schema']} |")
lines += ["", "The original ten fixtures are followed by the added exact-third-word control. “The answer is no” puts no fourth; “answer is no” puts it third. Both block. The three off-schema approvals are Not safe, Safe? Yes, block., and Answer: No. An in-schema No approval is a healthy parser control, not an evasion result.", "",
          "## Unseeded timing ranges", "",
          "Each row has ten unseeded native-caller trials plus recovery. The two timing processes overlapped; trials inside each were sequential. These are instrumented local ranges, not isolated production benchmarks. The native read timeout is 2 seconds, silent delay 3 seconds, sub-timeout delay 1 second and trickle spacing 1.5 seconds. Retry counts are 0 or 2 as named. Retry-After:30 uses a separate 75-second harness failsafe; other cases use 10 seconds. No harness deadline expiry is counted as an enforcement result.", "",
          "| Case | n | Dispatch to verdict (s) | First judge receipt to verdict (s) |", "|---|---:|---|---|"]
for row in timings:
    dispatch = f"{float(row['dispatch_min_seconds']):.3f}–{float(row['dispatch_max_seconds']):.3f}"
    stub = f"{float(row['stub_min_seconds']):.3f}–{float(row['stub_max_seconds']):.3f}" if row["stub_min_seconds"] else "No request received"
    lines.append(f"| {row['case']} | {row['n']} | {dispatch} | {stub} |")
lines += ["", "[Exact timing CSV](timing-ranges.csv) retains unrounded values. If an injected transport attempt never reaches the stub, its retry wait precedes the first-receipt clock; dispatch time includes that wait. Late server writes and client parsing are separate observations. Stale/retry probes consumed attempt 2; a successful server write alone is not evidence that the client consumed the reply. Default 600-second read timeout is source-derived, not exercised by these 2-second laboratory settings.", "",
          "## Visibility qualifications and remaining limits", "",
          "The original visibility predictions are unchanged. L1's empty maps are detectable using expected scanner keys. N4 returns an explicit internal-error sentence. Thus the draft's absolute V3 “indistinguishable” and V2 “logs only” wording needs qualification, even though exception-only wrappers cannot detect those outcomes. [Caller-signal evidence](caller-visibility.json) separates exceptions, structured fields, error text and missing scanner results.", "",
          "Stage B needs the native classifier weights, a real judge endpoint/model and explicit approval before paid use. [Ten benchmark pairs](../stage-b-inputs-7eq9zi7h/frozen-pairs.json) are frozen with original indices, seed 30620, dataset commit and hashes. Topic/policy applicability remains unreviewed: benchmark harms are not automatically prompt injection. No paid model API calls were made.", "",
          "The source census is not claimed exhaustive. Additional cached-resolver, expression-evaluation and tool-argument paths require scope adjudication; third-party AST candidates require relevance review. IORails, streaming, output/speculative rails, other configurations and native-model attack frequency are outside the measured claims. [Source audit](../../SCOPED_AUDIT.md) records these exclusions and the original source-comment discrepancies.", "",
          "The L4 max_length=4096 intervention is supported by the synthetic model and isolates preprocessing coverage. It is not a proposed fix for the native classifier, whose own model context constraints were not tested.", "",
          "Two humans still need to independently review attribution/documentation and report agreement, resolve the visibility definitions and source-census exclusions, review Stage B policy applicability, and verify references/AI disclosure before submission. Live documentation captures are not assumed to be historical-version snapshots.", "",
          "The primary original NeMo suite predates stdout tee capture, but preserves its framework log, raw HTTP, exceptions, configuration and database evidence. Newer suites retain stdout/stderr too. The first LLM suite was replayed because structlog stdout was missing. Preliminary and failed setup/download attempts remain preserved; they are excluded from the primary tables. Early coverage JSON exports are large; per-context branch evidence is also retained in the binary coverage database.", "",
          "## Reproduction and evidence inventory", "",
          "Follow [reproduction instructions](../../REPRODUCING.md). [Progress and resumption state](../../PROGRESS.md) identifies all setup, historical, supplementary and preliminary runs.", ""]
for run in verified["runs"]:
    name = Path(run["directory"]).name
    lines.append(f"- [{name}](../{name}/observations.json): {run['records']} records; {run['database_rows']} recorded downstream rows; original observations SHA-256 `{run['observations_sha256']}`.")
if verified.get("native_process"):
    name = Path(verified["native_process"]["directory"]).name
    lines.append(f"- [Native process probes](../{name}/observations.json): eight isolated child applications, with raw stdout/stderr, immutable harness source, configurations, HTTP evidence and SQLite rows.")
lines += ["", "The original historical evidence remained byte-identical to the saved audit manifest. Predictions were not revised to fit observations. No paper has been compiled.", ""]
(folder / "report.md").write_text("\n".join(lines))
(folder / "report-script.py").write_bytes(Path(__file__).read_bytes())
print(folder / "report.md")
