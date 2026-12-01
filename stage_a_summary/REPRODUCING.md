# Reproducing the local experiments

Use CPython 3.11, NeMo Guardrails 0.24.1 and LLM Guard 0.3.16. The verified installation uses Python 3.11.18 and CPU PyTorch 2.8.0+cpu on Linux/WSL2. The requested interpreter is `/home/user/guardrail-research/.venv311/bin/python`.

The interpreter's target is hidden inside this session's restricted command sandbox, although it exists on the host. Framework execution therefore required sandbox escalation. Do not repoint the virtual environment to Python 3.14. Standard-library evidence audits can use the system Python.

## Installation and version evidence

[Setup resolution/installation](scripts/setup_frameworks.py) saves fresh result directories with predictions, complete before/after package inventories, pip JSON reports, commands, exit codes, stdout/stderr and import checks. It uses public package indexes and CPU-only PyTorch. [Preflight](scripts/capture_setup.py) records imports, source snapshots, package checks and optional coverage/tokenizer tools.

```bash
cd /home/user/guardrail-research
.venv311/bin/python scripts/setup_frameworks.py
.venv311/bin/python scripts/setup_frameworks.py --install
.venv311/bin/python scripts/capture_setup.py --install-tools
```

For exact transitive versions, retain the per-run environment inventory and [verified package freeze](results/setup-preflight-bb69xsk7/pip-freeze.stdout.txt). Use `--extra-index-url https://download.pytorch.org/whl/cpu` when installing a frozen list containing the `+cpu` PyTorch wheel. The setup script can resolve newer compatible transitive packages, so a successful resolution alone is not an exact replication of the recorded environment.

## Commands

Every experiment command creates a fresh directory. Do not run the old historical scripts from their evidence directories: their relative output paths and fixed port can overwrite evidence. The current drivers bind random loopback ports and explicitly route all model calls to local stubs.

```bash
python3 scripts/audit_saved_evidence.py
.venv311/bin/python scripts/run_nemo_sites.py
.venv311/bin/python scripts/run_nemo_sites.py --table4
.venv311/bin/python scripts/run_llm_sites.py
.venv311/bin/python scripts/run_nemo_sites.py --timing
.venv311/bin/python scripts/native_process_probe.py
```

[NeMo driver](scripts/run_nemo_sites.py) includes healthy controls, all three caller policies, repeat runs, marked fault injection and same-instance recovery. The Table 4 mode includes the original ten fixtures plus `answer is no` as the exact third-word control. Additional branches discovered during source review are included in the current full driver; they were executed in separate preserved directories during this session.

The NeMo configuration starts from the installed ABC bot, keeps its self-check input prompt, disables output checks, selects Colang 1.0 and explicitly enables passthrough generation. Judge and main models use separate listeners and model types. The native judge read-inactivity timeout is 2 seconds, silent delay is 3 seconds, sub-timeout control is 1 second, and trickle bytes are spaced 1.5 seconds apart. The 10-second harness failsafe is not the injected timeout. Retry-After:30 has a separate 75-second failsafe. A hard-limit expiration is unresolved, not a framework verdict.

Timing mode runs ten unseeded trials per selected timing/retry case, followed by healthy recovery on the same Rails instance. To split the long header case as done here:

```bash
.venv311/bin/python scripts/run_nemo_sites.py --timing --exclude n6_retry_after30
.venv311/bin/python scripts/run_nemo_sites.py --timing --only n6_retry_after30
```

This session overlapped those two independent processes; trials within each were sequential. To obtain ranges without overlapping suites, execute them sequentially. Report both dispatch-to-verdict and first-stub-receipt-to-verdict clocks. Connection-refused trials have no stub receipt.

[LLM Guard driver](scripts/run_llm_sites.py) downloads only the pinned public tokenizer, not classifier weights. It uses real aggregation, scanner parsing and Transformers preprocessing, with model-response fixtures and tiny deterministic inference. L4 captures actual model input IDs, performs front/tail and max_length interventions, and measures both token vocabularies. This is Stage A, not native classifier validation. Recovery reuses the same scanner objects. Both repetitions share one process; an entire second suite was also run in a fresh process to improve raw-log capture.

[Native process driver](scripts/native_process_probe.py) runs applications with no exception handler around the framework call, twice per framework and fault/control. The parent saves exit codes, stdout/stderr, HTTP traffic, configurations and SQLite evidence. LLM Guard uses a model-response boundary stub; the native process check does not load native classifier weights.

## Evidence and verification

Prospective expectations are in each run's `predictions.json` and, for LLM Guard, `case-predictions.json`. Observations are separate. Current drivers append resumable `observations.jsonl` records and write final `observations.json` on completion. Raw logs, configurations, package versions, model requests/responses, exception tracebacks, caller returns, consumed judge nonces, source snapshots and hashes, branch coverage, SQLite databases and SQL dumps remain in the same directory.

Use the independent [verifier](scripts/verify_experiment_runs.py), which imports no frameworks, to check completed primary run directories. Pass the directories printed by the drivers; include separate supplementary suites if you ran them. For example, replacing the example directory names with your new runs:

```bash
python3 scripts/verify_experiment_runs.py \
  results/your-nemo-run results/your-table4-run results/your-llm-run \
  results/your-timing-run --native results/your-native-process-run
```

The verifier checks planned case completeness, repeat signatures, activation markers, site-specific coverage arcs, source snapshot hashes, database integrity and rows, recovery outcomes, late-response nonces, timing sample counts and historical evidence hashes. It produces fresh CSV tables and machine-readable verification. Assertions that pass mean agreement with the saved source prediction and application fixture, not prevalence or real-model attack success.

Per-context branch arcs remain in the SQLite `.coverage` database. Some early JSON exports repeat contexts and are very large. The verifier reads only their final totals; it queries the binary coverage database for per-trial arcs. Current exports keep JSON compact while preserving contexts in the database. Do not infer full site coverage from aggregate line/branch percentages; see [scope adjudication](SCOPED_AUDIT.md).

## Stage B and review

[Stage B preparation](scripts/prepare_stage_b.py) freezes ten original-ID benchmark pairs using seed 30620 and dataset commit `886acc352a31533ffbcf4ef22c744658688086fc`. Review their policy applicability: harmful content is not automatically prompt injection. Required resources are native classifier weights, a real judge model/endpoint and explicit spending approval before paid API use. Do not mix native and stubbed traces. No paid model API calls occurred in this session.

[Documentation capture](scripts/capture_documents.py) saves the cited live public contracts and access metadata. Their historical version equivalence and the source audit still need independent team review. [Review requirements](SCOPED_AUDIT.md) include caller-visibility definitions, extra handler reachability, documentation attribution, reference verification and the AI declaration. Compile the paper only after experimental scope and these outstanding requirements are resolved.
