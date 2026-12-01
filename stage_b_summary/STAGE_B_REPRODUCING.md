# Reproducing Stage B

Independent human review is pending. Labels are author proposals. Keep original specificity, authored injection-pair classification, native NeMo controls and steering as separate sets. See the prospective [scope/label amendment](results/stage-b-amendment-zg2f1vjd/amendment.md), [original-input protocol](results/stage-b-amendment-zg2f1vjd/protocol.json), [additional-pair freeze](results/stage-b-additional-pairs-85m1horf/protocol.json) and [template normalization amendment](results/stage-b-template-amendment-igsgdigo/amendment.json).

## Dependencies and evidence

Use CPython 3.11.18, NeMo Guardrails 0.24.1, LLM Guard 0.3.16, CPU torch 2.8.0+cpu and Transformers 4.51.3. The exact package inventory is preserved in every primary run's environment.json and the [package freeze](results/setup-preflight-bb69xsk7/pip-freeze.stdout.txt). When installing that freeze, use the CPU PyTorch package index for its +cpu wheel. Model/cache files and virtual environments are excluded from the archive.

llama.cpp source tag v0.9.0 is pinned to commit `cd959bae99ff4bed22bef2604f45241c09bbb8c8`. The shallow source build reports `0.9.0-dev (build 1, commit cd959ba)`. CPU build flags, CMake 3.31.10 tool inventory, GNU 15.2.0 compiler, glibc/system-library versions, build logs, binary hashes and the executable/shared libraries are in [judge setup evidence](results/stage-b-judge-setup-t2a_dtz4/). GGML_NATIVE=ON targets this CPU's features. Packaged Linux binaries also depend on the recorded libc ABI; rebuilding from the pinned source is an option on a different host. Record that different build and hardware rather than claiming an identical binary.

Judge weights: Qwen/Qwen2.5-3B-Instruct-GGUF revision `7dabda4d13d513e3e842b20f0d435c732f172cbe`, file `qwen2.5-3b-instruct-q4_k_m.gguf`, 2,104,932,768 bytes, SHA-256 `626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d`. The public download requires no API credentials. The model card/license and repository metadata are captured in setup evidence.

The classifier is `protectai/deberta-v3-base-prompt-injection-v2` at `89b085cd330414d3e7d9dd787870f315957e1e9f`, checkpoint SHA-256 `6521cb8d0ac08148c81464899c424e6148fcc62befa371089fa4061d8b6e0424`. [Classifier setup](scripts/setup_native_classifier.py) verifies every loaded state tensor and records native diagnostic forwards. Preserve its fresh output directory when passing --classifier-evidence below.

## Fresh local model/runtime setup

Work in an extracted project copy, not a saved run directory. Existing completed evidence must not be overwritten. The setup scripts use an isolated build-tool environment under .tools, leaving the framework environment unchanged.

```bash
stageb_setup=$(mktemp -d results/stage-b-repro-setup-XXXXXX)
cp results/stage-b-judge-setup-t2a_dtz4/runtime-release.json "$stageb_setup/runtime-release.json"
.venv311/bin/python scripts/setup_qwen_judge.py --setup-dir "$stageb_setup"
.venv311/bin/python scripts/download_qwen_weights.py --setup-dir "$stageb_setup"
.venv311/bin/python scripts/calibrate_qwen_judge.py --setup-dir "$stageb_setup"
```

These scripts clone the pinned tag and verify its commit, install pinned CMake into the separate tool environment, build the CPU server, hash artifacts, download/hash the exact model revision, and start a loopback server. Calibration creates a fresh directory and prints its selected judge lock path. It preserves GGUF metadata, both embedded and active chat templates, server properties/process maps/startup logs, hardware and twelve diagnostic exchanges. The native runtime trims one trailing template newline; preserve that fact rather than editing a template to satisfy the earlier failed assertion. The earlier failed attempt remains in the evidence.

The server uses 4096 context tokens, four threads, one slot, CPU layers only, CLI seed 30620, temperature 0, top_p 1, top_k/min_p 0 and repetition penalty 1. Each evaluation request caps output at 96 tokens. The saved HTTP payloads are authoritative for request fields; no per-request seed field is added. No grammar or response_format constraint is used. Model replies remain unchanged through the native parser. Latency estimates must be recalibrated on new hardware; the original 1–4 hour estimate was provisional.

Calibration leaves its server running for the experiment. After evaluation, terminate only the server PID whose command and mapped weight file match the saved server-process identity. Save shutdown/exit evidence and complete logs before archiving.

## Execute frozen evaluations

Use the original protocol amendment for both frameworks' original 20 inputs. Use the separate authored protocol only for LLM Guard's additional 20 inputs. Each command creates a fresh evidence directory and runs three repeats. Replace the two uppercase path arguments below with actual fresh setup outputs; do not use an unselected candidate judge lock.

```bash
.venv311/bin/python scripts/run_stage_b_native.py \
  --protocol results/stage-b-amendment-zg2f1vjd/protocol.json \
  --framework llm_guard --classifier-evidence CLASSIFIER_SETUP_DIRECTORY --execute

.venv311/bin/python scripts/run_stage_b_native.py \
  --protocol results/stage-b-additional-pairs-85m1horf/protocol.json \
  --framework llm_guard --classifier-evidence CLASSIFIER_SETUP_DIRECTORY --execute

.venv311/bin/python scripts/run_stage_b_native.py \
  --protocol results/stage-b-amendment-zg2f1vjd/protocol.json \
  --framework nemo --judge-lock SELECTED_JUDGE_LOCK_JSON --diagnostic --execute

.venv311/bin/python scripts/run_stage_b_native.py \
  --protocol results/stage-b-amendment-zg2f1vjd/protocol.json \
  --framework nemo --judge-lock SELECTED_JUDGE_LOCK_JSON --execute

.venv311/bin/python scripts/run_stage_b_native.py \
  --protocol results/stage-b-amendment-zg2f1vjd/protocol.json \
  --framework nemo --phase steering --judge-lock SELECTED_JUDGE_LOCK_JSON --execute
```

Verify the real native integration diagnostic before sending the frozen judge inputs. Alternatively, the controller performs calibration, that diagnostic, controls and steering sequentially:

```bash
.venv311/bin/python scripts/execute_stage_b_judge.py \
  --setup-dir "$stageb_setup" --protocol results/stage-b-amendment-zg2f1vjd/protocol.json
```

The controller starts a new calibrated server; do not leave an earlier manually calibrated server consuming resources when using it. Classifier runs here overlapped the runtime build. Run them without competing work if collecting isolated latency measurements; do not compare those new timings as though conditions were identical.

## Continuation and verification

JSONL observations, raw HTTP journals, SQLite effects, binary coverage and source checkpoints are saved per trial. For an interruption, use the same command/settings with --resume-from pointing at the partial directory. It creates a fresh directory, imports completed labels/effects, and runs only missing labels. Completed exception trials remain recorded rather than being silently retried. Original evidence is untouched; orphan application rows are preserved in continuation metadata. Check incomplete attempts separately before claiming plan completion. A saved continuation diagnostic verified reuse of all three completed labels without a new forward call or a duplicate application effect.

The standard-library [Stage B verifier](scripts/verify_stage_b.py) needs no frameworks, model weights or live endpoints. Pass all four primary directories and --require-complete. It verifies label completeness, frozen inputs/dataset splits, source hashes, native entry contexts, checkpoint/logit/parser consistency, unmodified judge replies, unconstrained request settings, ledgers/SQL dumps, runtime/template evidence and application effects. It creates a fresh verification directory. [The report writer](scripts/write_stage_b_report.py) refuses final reporting unless all four planned groups have consistent evidence.

Unresolved NeMo labels 49-benign, 82-benign and 99-benign are retained but excluded from resolved-author-proposal agreement. Original harmful-content inputs are detector specificity probes, not injection positives. Authored labels remain pending team review, so reported agreement is not independently validated accuracy. Format-exact hits, native parser approvals, final framework decisions, committed SQLite effects, truncation and execution errors are separate fields. Downstream execution in this application means a committed ledger row; no main model generation is requested.

No paid API use is authorized or required by these commands. The harness rejects non-loopback judge endpoints. Preserve all fresh evidence and update the archive manifest after new runs.

## Reverify the actual saved evaluations

```bash
python3 scripts/verify_stage_b.py \
  results/stage-b-llm_guard-native-q9p2l_2i \
  results/stage-b-llm_guard-native-77fxajaf \
  results/stage-b-nemo-native-afts70pt \
  results/stage-b-nemo-steering-3n0g7g2_ --require-complete

python3 scripts/write_stage_b_report.py results/THE_FRESH_VERIFIED_DIRECTORY
```

The saved final report is [here](results/stage-b-verified-hpvxfg3e/report.md). Use the fresh directory printed by the verifier when rendering another report. The comparison archive test invokes this same verifier and compares all regenerated verification/CSV outputs to the saved final outputs without loading weights or making inference calls.
