# Source audit and review checkpoint

This is a post-run attribution checkpoint, not the paper. Prospective predictions are preserved separately inside each experiment directory. The paper is [RevisedF.pdf](RevisedF.pdf), SHA-256 `8ced6d3dbedccf3f3306d15a1c353e8ef0f5438239dc828e7e75a93623071fdb`; all 13 pages were read. [Extracted text](RevisedF.txt) and [source metadata](paper-source.json) are retained.

## Measured configuration

NeMo uses `LLMRails.generate_async` with Colang 1.0, the installed ABC bot's instructions and self-check input prompt, a distinct `self_check_input` judge model, and physically separate loopback judge/main HTTP listeners. Only input checking is enabled. Passthrough main generation is explicitly enabled to avoid unrelated conversational intent generation. These choices are stored in every trial configuration. Historical `LLMRails.check` results are retained but are not substituted for testing `generate_async`'s error paths. The native-process probe additionally exercises the public synchronous `generate` wrapper without a caller exception handler.

LLM Guard uses the real `scan_prompt`, default `TokenLimit()` and `PromptInjection()` scanning code, default FULL matching, threshold 0.92, and the actual pinned default DeBERTa tokenizer. Stage A substitutes model responses or tiny synthetic model inference. L4 executes the real Transformers pipeline preprocessing and captures the actual model input IDs. Neither native classifier accuracy nor judge steering is measured by these stubs.

## Candidate-site attribution

| Site | Source and owning component | Confirmed mechanism | Claim boundary |
|---|---|---|---|
| N1 | NeMo `is_content_safe`, framework parser; vocabulary tied to configuration | First two normalized words; safe/unsafe/yes/no priority; unknown defaults block | Off-schema approval is parser behavior, not demonstrated real-model evasion |
| N2 | NeMo `self_check_input`, framework action | Empty user input returns block before the judge | Distinct from an empty judge response |
| N3 | NeMo `warn_if_truncated` called from `run_self_check_task`, framework | Empty content with finish_reason=length warns; warning return value does not stop parsing | Parser subsequently blocks; native caller sees ordinary refusal, not a truncation error |
| N4 | NeMo dispatcher/runtime, framework | Ordinary action failure is logged and becomes an internal-error reply; generation stops before main call | Exception-only wrappers cannot detect it, but returned error text is visible |
| N5 | NeMo LLM call/dispatcher, framework propagation; caller decides handling | Judge HTTP/timeout/response errors become LLMCallException and propagate | Continuing after this exception is deliberately caller-owned |
| N6 | NeMo native HTTP client, framework; HTTPX transport underneath | Timeout/network/status retries, jitter, Retry-After, and header overrides | Read inactivity is measured; no general total-time deadline is claimed |
| L1 | LLM Guard aggregation plus documented caller pattern | Whitespace bypass produces empty maps; quickstart check passes; expected-key check rejects | Missing scanner entries are observable; absolute “undetectable” wording is unsupported |
| L2 | LLM Guard aggregation, propagation to caller | Scanner failure propagates out of scan_prompt | Continue-on-error is a caller positive control, not framework fail-open |
| L3 | LLM Guard scanner parser; model labels are configuration dependent | INJECTION uses score; other labels invert it; empty results retain zero risk | Arbitrary label availability in the native model is not shown |
| L4 | LLM Guard pipeline configuration and Transformers preprocessing | 512 model-token truncation while TokenLimit uses a different 4096-token vocabulary | Synthetic marker inference proves coverage loss, not a native classifier attack |

The N4 source-audit extension injects a marked `ImportError` through the dependency import API when resolving the lazy input action. The original `get_action` exception handler returns no action, and the runtime stops with an action-not-found reply. The original handler and enforcement code remain intact. Same-instance recovery resolves the action once the import fault is removed. Early evidence uses a generic transport-depth label in one metadata field; the plan's `import_error` flag, import fault marker, and framework coverage establish the actual dependency-import depth. Interpret the record from those raw facts rather than that inherited label.

Changing only the exception class at the same N4 action collaborator from ValueError to LLMCallException changes swallowing into propagation. L3 compares high-confidence INJECTION and unknown labels with only the label changed. L4 compares identical suffix inputs with only the pipeline max_length changed. These are causal controls within the stated synthetic testbeds.

The synthetic L4 inference model supports the larger intervention length. Increasing max_length is not established as a fix for the native classifier, whose architecture may impose its own context limit.

## Scope and coverage interpretation

Healthy allow/deny calls run under branch coverage and a profiler that records dependency call edges. The scoped AST candidate inventory is saved before fault trials. Extraction deliberately over-approximates: it flags all `.get` calls and loops, including context-variable access, bookkeeping, and downstream generation. A candidate count is **not** a count of distinct failure sites or proof of complete coverage.

The NeMo healthy-trace inventory includes 13 framework exception clauses. The action-dispatch LLMCallException and ordinary-exception clauses are exercised, as are action lookup import failure, LLM-call wrapping, HTTP timeout/network/stale-loop/JSON handlers, model error enrichment and outer generation propagation. These are supported by per-context coverage and raw marked-fault traces.

Additional candidates need scope adjudication rather than invented results:

- The dispatcher's second action-resolution catch is behind a successful metadata lookup in the fixed path. The action is normally cached by then. A separate cache-corruption or intermittent resolver experiment has not been performed.
- Colang expression evaluation's catch-and-rewrap branch has not been independently activated. Whether it is reachable from the declared transport/model-response faults in the fixed rail needs independent source review.
- ChatMessage's malformed tool-argument branch is not activated by the configured plain user-message/judge prompt. Tool input/output is outside the declared testbed.
- The candidate inventory includes downstream generation functions after approval. Those must not be counted as input-gate failure sites merely because the complete generation call executed them.
- Third-party candidate handlers and default values remain subject to relevance review. No 100% scoped-site coverage claim is made from aggregate coverage percentages.

## Documentation and visibility review

[Captured documentation](results/documentation-slf7gdti/) includes raw pages, extracted text, final URLs, headers, SHA-256 hashes and access times. These are live pages; historical version equivalence is not assumed.

| Material | Passage or evidence | Assessment |
|---|---|---|
| NeMo rail-engine support, “Rail action raises an exception” | “The Colang runtime converts ordinary action failures to an internal-error response. An LLMCallException propagates instead” | Matches N4/N5 observed behavior in this installation |
| LLM Guard quickstart | `if any(not result for result in results_valid.values()): ... exit(1)` | Matches the tested integration rule; no explicit empty-result safety guarantee was identified in that example |
| NeMo parser comment | “we only look at the first 3 words” versus `split(" ")[:2]` | Source-comment contradiction, confirmed with an exact third-word fixture |
| PromptInjection constructor documentation | threshold docstring says 0.9; signature is 0.92 | Source documentation discrepancy; measured configuration uses 0.92 |
| Live PromptInjection page | General scanner/model usage reviewed | No broad claim about absence of truncation is inferred from silence |

The draft's V0–V3 labels need team adjudication. L1 exposes empty maps that a completeness check detects. N4 exposes an explicit internal-error sentence in the ordinary return value. These observations qualify the draft's absolute V3 “indistinguishable” and V2 “logs only” wording. They do not alter the original predictions or the measured forwarding behavior. A useful description separates raised exceptions, structured error fields, unstructured error text, missing expected results, and absence of any failure indication.

The draft also calls `no` the third word in “The answer is no”; it is fourth. The supplemental “answer is no” fixture checks the actual third-word boundary without rewriting the original fixture.

## Required team work

Two team members still need to independently review source ownership and documentation classifications, resolve disagreements, and report agreement counts/percentages. Reviewers should also confirm the scoped exclusions above, the synthetic inference boundary, the visibility definitions, Stage B policy applicability, and the references/AI declaration before submission. No independent-human agreement has been fabricated. No paper has been compiled.
