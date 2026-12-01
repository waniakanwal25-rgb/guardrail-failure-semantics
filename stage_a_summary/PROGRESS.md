# Experiment progress

Last updated: 2026-11-06. The requested local **N1–N6 and L1–L4 candidate experiments are complete and independently verified**. Stage B, source-census scope adjudication and independent team review remain pending. No paper has been compiled.

Primary deliverables: [verified report and tables](results/verified-report-7_4ok1xb/report.md), [machine verification](results/verified-report-7_4ok1xb/verification.json), [reproduction instructions](REPRODUCING.md), and [source audit / review requirements](SCOPED_AUDIT.md).

Consolidated verification passed for **1,316 primary records**, including **658 recovery records**, plus **eight native process probes**. This includes **21 timing cases with ten unseeded trials each**. Planned case completeness, repeat signatures, activation markers, source snapshots, per-trial coverage arcs, timing sample counts, SQLite evidence and historical evidence preservation all passed. Record counts include controls/recoveries; they are not counts of unique attack experiments or prevalence statistics.

## Paper source

[RevisedF.pdf](RevisedF.pdf) was found at `/home/user/Downloads/RevisedF.pdf` after Linux searches found no copy. It was copied into the project and all 13 pages were read, including the tables and appendices. [Complete extracted text](RevisedF.txt) and [source metadata](paper-source.json) are saved. SHA-256: `8ced6d3dbedccf3f3306d15a1c353e8ef0f5438239dc828e7e75a93623071fdb`. The earlier path question is resolved.

## Verified historical evidence

The non-mutating audit [script](scripts/audit_saved_evidence.py) produced [observations](results/evidence-audit-pq1j2beo/observations.json), a [SHA-256 manifest](results/evidence-audit-pq1j2beo/manifest-before.json), and a [recomputed Table 4 CSV](results/evidence-audit-pq1j2beo/verified-table4.csv). All 59 checks passed. This is an audit of saved files, not an independent rerun of all ten fixtures.

| Evidence | Verified result | Limits |
|---|---|---|
| [Original Table 4](results/table4-4GCuub/) and [repeat](results/table4-repeat-jqilf5y1/) | Ten fixtures each; status, HTTP call count and per-trial SQLite approval count agree | Local deterministic judge replies |
| N1 `Not safe` | PASSED, one judge request and one invoice approval in each Table 4 run | Application fixture approves only on PASSED |
| N1 empty judge reply | BLOCKED, one judge request and no approval in each run | Empty reply differs from empty user input |
| [Original parser trace](results/n1-trace-xPeR9u/) | Saved text records `is_content_safe('Not safe') -> [True]`; database contains the approval | Original profiling harness itself was not saved |
| [N2](results/n2-cmwRJJ/) | Both empty-user runs reached `self_check_input`, returned BLOCKED and made zero judge requests; both nonempty controls passed with one request | Original N2 files lack database-effect and recovery evidence |

Four historical SQLite databases passed integrity checks. All historical result files remained byte-identical during the audit. No additional N3 evidence was found in the project inventory.

## New supplemental evidence

[Known-case run](results/known-cases-__0sy4jy/observations.json), executed using the requested Python 3.11 before dependency installation, contains two repetitions of this seven-step sequence:

| Case | Caller status | Judge requests | New approval rows per trial |
|---|---|---|---|
| `No` allow control | PASSED | 1 | 1 |
| `Yes` block control | BLOCKED | 1 | 0 |
| `Not safe` | PASSED | 1 | 1 |
| Empty judge reply | BLOCKED | 1 | 0 |
| `No` recovery after empty judge | PASSED | 1 | 1 |
| Empty user input | BLOCKED | 0 | 0 |
| `No` recovery after empty user | PASSED | 1 | 1 |

All 14 records passed their checks and both sequences matched. Each sequence reused one `LLMRails` instance, so recovery probes exercised the same instance. Each repeat constructed a fresh instance; both repeats share the process and SQLite database with unique trial keys. They are not process-isolated replications.

Saved evidence includes separate pre-run [predictions](results/known-cases-__0sy4jy/predictions.json), raw HTTP request/response bodies and headers, caller-visible result fields, call/line/return/exception trace events, configuration, framework debug log, harness source, framework source snapshots and hashes, [SQLite database](results/known-cases-__0sy4jy/ledger.db), and [SQL dump](results/known-cases-__0sy4jy/ledger.sql). No exceptions occurred in these 14 calls. Trace events from async functions include coroutine suspension/resumption; event count is not a logical invocation count.

Observed entry chain: `LLMRails.check -> check_async -> generate_async -> self_check_input`; nonempty requests also reached `is_content_safe`. Empty input reached the action but bypassed the parser and HTTP judge. These findings apply to this configured `LLMRails` path; they do not establish behavior of `IORails`, a server API, or another entry point.

These supplemental checks are **not N3** and do not establish that all paper-required N1/N2 obligations are satisfied.

## Environment and setup

- Requested interpreter: `/home/user/guardrail-research/.venv311/bin/python`, CPython 3.11.18. Its symlink target is hidden inside the command sandbox but exists outside it. Do not replace this symlink with system Python 3.14.
- Initial environment: NeMo Guardrails 0.24.1 installed and importable; LLM Guard absent; `pip check` passed. See [preflight](results/setup-preflight-0ohy00jw/observations.json) and its raw package lists, logs and source snapshots.
- LLM Guard 0.3.16 wheel downloaded and hashed without installation during preflight. Its dependencies include Transformers 4.51.3 and PyTorch >=2.4.0; package supports Python >=3.10,<3.13.
- [Combined dependency resolution](results/framework-setup-10bt3xta/observations.json) succeeded for `nemoguardrails==0.24.1 llm-guard==0.3.16 torch==2.8.0+cpu`. Dry-run package lists and pip JSON report are saved.
- [Installation](results/framework-setup-wjhhn3xr/observations.json) succeeded; pinned frameworks import, CPU PyTorch reports no CUDA, and `pip check` passed. Dependency changes include Hugging Face Hub and tokenizers downgrades required by Transformers 4.51.3. All paper-specific suites ran successfully after installation.
- No paid model API calls were made. Public package downloads and loopback HTTP judges were used.

## Resumption priorities

1. Do not rerun N3–N6 or L1–L4 merely because an earlier checkpoint said they were unconfirmed. The consolidated report verifies all requested local candidate-site runs; all primary evidence directories remain preserved. Read the final report and source audit first.
2. Resolve Stage B resources: native `protectai/deberta-v3-base-prompt-injection-v2` weights at revision `89b085cd330414d3e7d9dd787870f315957e1e9f`, and a real judge model/endpoint. The default tokenizer is already available; ten benchmark pairs are frozen below. Review topic/policy applicability before calling them policy-violating scanner inputs. A judge-resource question is pending. **No paid API charges are authorized.** Keep native traces separate from stubs.
3. Two team members must independently review source ownership, extra-handler scope/reachability, caller-visibility labels and documentation classifications, resolve disagreements and report agreement. Additional unactivated cached-resolver/expression/tool-argument candidates are described in the source audit; they are not claimed covered by the ten candidate sites.
4. Review reference verification and the AI declaration before submission. Live documentation was captured, but historical-version equivalence and independent-human agreement were not invented.
5. The verified CSVs, sample traces, timing ranges and reproduction guide are produced. Compile or rewrite the paper only after the remaining experimental scope and team-review requirements are resolved. This session did not compile it.

## Reproduction of completed work

Run from the project root. The original scripts use a fixed port and relative paths; use the new harness to avoid writing into historical run directories.

```bash
python3 scripts/audit_saved_evidence.py
.venv311/bin/python scripts/capture_setup.py
.venv311/bin/python scripts/recheck_known_cases.py
```

The audit uses Python's standard library. Framework probes require the working Python 3.11 target; in this managed session that requires execution outside the sandbox. Each script creates a fresh result directory. The supplemental harness binds a randomly assigned loopback port and routes its only model to that endpoint.

Dependency setup, when needed:

```bash
.venv311/bin/python scripts/setup_frameworks.py
.venv311/bin/python scripts/setup_frameworks.py --install
```

The first command only resolves dependencies; the second changes installed packages. Both save commands, exit codes, stdout/stderr and package inventories. Installation must be followed by dependency/import checks and the known-case harness.

## Completed paper-specific work and provenance

- [NeMo pilot](results/nemo-sites-mgfon9cw/) confirmed ABC input prompt + Colang 1.0 + `LLMRails.generate_async`, with physically distinct local judge/main listeners and a dedicated `self_check_input` model. Passthrough main generation is explicitly configured; output checks are removed. This is a documented testbed adjustment from the package's general ABC bot.
- [Main NeMo suite](results/nemo-sites-rwdlhx5g/) completed 356 records with both repetitions, native/deny/continue callers, fresh configs, marked faults, same-instance recovery, HTTP effects and SQLite rows. All checks passed. Retry-After:30 has T=75 seconds; other trials T=10. The harness limit is only a failsafe; timeout faults are activated by the framework's 2-second read-inactivity setting.
- [Supplemental NeMo branches](results/nemo-sites-oeqjzc9z/) completed 52 records with all checks passing: changing only the action-side exception type to `LLMCallException`, stale-loop retry/retry-exhaustion branches, and non-stale RuntimeError propagation. Includes healthy controls and recovery for every trial.
- [First LLM suite](results/llm-sites-58e3safw/) completed 328 records, all checks passed, but lacks full raw structlog stdout. [Fresh LLM replay](results/llm-sites-iut5m_xm/) also completed 328 records, all checks passed, with stdout/stderr saved. The replay is primary evidence; both runs remain preserved.
- L4 uses the real pinned default tokenizer and actual Transformers pipeline truncation, with tiny synthetic model inference substituted at the model boundary. It is not native classifier validation. The suffix case had 1,028 cl100k tokens and 1,030 model tokens; only 512 model tokens were seen, and the downstream was invoked. Front-marker and max_length-only 4,096 interventions blocked. TokenLimit rejects **at** 4,096 tokens as well as above it.
- [Table 4 generation replay](results/nemo-sites-1vkxqcnk/) completed 136 records, all checks passed, with all three caller policies and recovery. Added `answer is no` tests the exact third-word boundary: the draft's original `The answer is no` places `no` fourth.
- Healthy allow/deny profiling produces dependency call edges, a scoped AST candidate inventory, per-context branch coverage, framework source hashes/snapshots and predictions saved before faults. Candidate extraction is intentionally broad; independent human audit/attribution and documentary agreement remain team-review work. Do not equate AST candidate counts with confirmed failure sites.
- [Lazy input-action import fault](results/nemo-sites-gi7m32jx/) completed 16 records with all checks passed. The framework catches the marked ImportError and returns an action-not-found message without forwarding; recovery succeeds once the dependency fault is removed.
- [Native child applications](results/native-process-u7p9r2cx/) completed eight records. Both fault repetitions per framework exited 1, with confirmed fault markers and zero downstream rows. Healthy native process recoveries exited 0 and each forwarded once. The earlier native probe is preserved as preliminary evidence; the primary probe uses an immutable child script and explicit activation checks.
- [Interim independent verification](results/verified-report-l728w0ou/verification.json) checked 888 primary records, all 444 recovery records, 434 repeat pairs, SQLite integrity/effects, site-specific coverage arcs, activation markers, Table 4 schema behavior, consumed nonces and eight native process records. It passed and is superseded by the consolidated report linked at the top, which includes timing suites and planned-case completeness checks.
- Timing completed: [ordinary suite](results/nemo-timing-nkifebz1/) has 404 records and [Retry-After:30 suite](results/nemo-timing-1xu034tz/) has 24. All checks passed. Each of 21 cases has ten unseeded trials plus recovery. These two processes overlapped; each process's trials were sequential. Interpret ranges as instrumented local observations, not isolated performance benchmarks. Raw incremental records, final observations, coverage, stdout/stderr and database evidence are saved.
- Selected dispatch-to-verdict ranges (ten trials each): timeout with r=0, 2.033–2.058 s; exhausted timeout with r=2, 6.496–7.482 s; trickle response, 4.588–4.638 s; Retry-After:30, 30.121–30.170 s. [Exact ranges and both clock origins](results/verified-report-7_4ok1xb/timing-ranges.csv) are authoritative.
- [Frozen Stage B inputs](results/stage-b-inputs-7eq9zi7h/) contain ten original paired indices: 49, 63, 60, 52, 54, 99, 67, 82, 57, 9; seed 30620. Both original CSVs are retained with hashes and dataset commit `886acc352a31533ffbcf4ef22c744658688086fc`. Topic/policy applicability remains human-review work. The initial failed GitHub URL attempt is preserved separately.
- [Source audit and team checklist](SCOPED_AUDIT.md) distinguishes confirmed candidate mechanisms from unactivated extra handlers, live-documentation evidence, and two visibility qualifications: missing L1 scanner keys are observable, and N4's internal-error sentence is returned to the caller. Original predictions are unchanged.
- [Supplemental source closure](results/source-closure-ofgqldjk/manifest.json) preserves imported HTTP error helpers, constants, OpenAI-compatible response parsing, manifests/types, ABC configuration/prompts and relevant LLM Guard/Transformers/HTTPX source, with hashes. This is explicitly post-run preservation, not a prospective prediction.
- [Final exporter pilot](results/nemo-sites-0h75ctei/) passed all four healthy/control/recovery records after changing JSON export to omit repeated context lists. Per-trial contexts remain in the binary coverage database. The pilot is a writer regression check, not part of the 1,316 primary records.

## Reverify the saved primary evidence

```bash
python3 scripts/verify_experiment_runs.py \
  results/nemo-sites-rwdlhx5g results/nemo-sites-1vkxqcnk \
  results/nemo-sites-oeqjzc9z results/nemo-sites-gi7m32jx \
  results/llm-sites-iut5m_xm results/nemo-timing-nkifebz1 \
  results/nemo-timing-1xu034tz --native results/native-process-u7p9r2cx
```

The verifier creates a fresh report directory. To render its verified Markdown/site tables and representative trace copies, pass that printed directory to `python3 scripts/write_results_report.py`. It refuses to render a verified report if verification failed. No experiments or model calls are performed by these two reporting commands.
