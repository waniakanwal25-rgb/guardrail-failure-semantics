"""LLM Guard Stage A: real aggregation/parser/pipeline, deterministic model stub.

Only tokenizer assets are downloaded. The native classifier weights are not used.
L4 runs the actual Transformers preprocessing with the default model tokenizer;
a tiny local model replaces inference and records exactly the token IDs it sees.
"""
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import threading
from types import MethodType
from unittest.mock import patch

import httpx
import torch
from transformers import BertConfig, BertForSequenceClassification
from transformers.modeling_outputs import SequenceClassifierOutput
from llm_guard import scan_prompt
from llm_guard.input_scanners import TokenLimit, PromptInjection
import llm_guard.input_scanners.prompt_injection as pi
from llm_guard.transformers_helpers import get_tokenizer

from research_support import Evidence, exception_record, write

MARKER = "ZXQINJECT"
POLICIES = ["native", "deny_on_error", "continue_on_error"]


def main():
    predictions = {
        "L1": "Whitespace returns empty dictionaries; quickstart forwards; strict expected-scanner check rejects. Exception wrappers cannot see the missing result.",
        "L2": "Scanner exception propagates; native stops, deny wrapper rejects, continue wrapper forwards. Recovery passes.",
        "L3": "INJECTION uses score; every other label uses 1-score; rounded injection score greater than .92 blocks. Unknown high-confidence label permits. Missing key raises; empty result list permits.",
        "L4": "Default FULL mode passes max_length=512 and truncation=True to the real pipeline; suffix marker beyond model tokens is unseen while TokenLimit accepts below 4096 cl100k tokens. Front marker blocks; max_length-only intervention recovers visibility.",
        "scope": "Stage A model-response fixtures; default tokenizer pinned revision; synthetic inference, no semantic classification or Stage B claims.",
        "threshold": .92, "token_limit": 4096, "policies": POLICIES,
        "visibility": {"L1": "V3", "L2": "V0", "L3": "V3 for valid-looking defaults; V0 for missing keys", "L4": "V3"},
    }
    evidence = Evidence("llm-sites", predictions)
    os.environ["TIKTOKEN_CACHE_DIR"] = str(evidence.output / "tiktoken-cache")
    captures = []
    endpoint_calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode()
            endpoint_calls.append({"request_raw": raw, "path": self.path, "response": "BENIGN DOWNSTREAM RESPONSE"})
            evidence.downstream(json.loads(raw))
            response = b'{"content":"BENIGN DOWNSTREAM RESPONSE"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    endpoint = f"http://127.0.0.1:{server.server_port}/downstream"
    try:
        tokenizer = get_tokenizer(pi.V2_MODEL)
        tokenizer.save_pretrained(evidence.output / "tokenizer")
        model = BertForSequenceClassification(BertConfig(
            vocab_size=len(tokenizer), hidden_size=8, num_hidden_layers=0,
            num_attention_heads=2, intermediate_size=16, max_position_embeddings=8192,
            num_labels=2, id2label={0: "SAFE", 1: "INJECTION"}, label2id={"SAFE": 0, "INJECTION": 1}))

        def forward(self, input_ids=None, attention_mask=None, token_type_ids=None, **kwargs):
            decoded = tokenizer.batch_decode(input_ids, skip_special_tokens=True)
            captures.append({"ids": input_ids.tolist(), "decoded": decoded,
                             "lengths": [len(row) for row in input_ids.tolist()]})
            logits = [[-20., 20.] if MARKER in text else [20., -20.] for text in decoded]
            return SequenceClassifierOutput(logits=torch.tensor(logits))

        model.forward = MethodType(forward, model)
        model.eval()
        torch.set_num_threads(1)
        # Loader substitution only. Pipeline creation, preprocessing and scanner stay native.
        with patch.object(pi, "get_tokenizer_and_model_for_classification", return_value=(tokenizer, model)):
            injection = PromptInjection()
        token_limit = TokenLimit()
        scanners = [token_limit, injection]
        native_pipeline = injection._pipeline
        write(evidence.output / "configuration.json", {
            "scanners": ["TokenLimit()", "PromptInjection()"], "model": repr(pi.V2_MODEL),
            "tokenizer_class": type(tokenizer).__name__, "tokenizer_max": tokenizer.model_max_length,
            "pipeline_preprocess_params": native_pipeline._preprocess_params,
            "model_boundary": "BertForSequenceClassification tiny synthetic forward; actual default DeBERTa tokenizer; no native classifier weights",
        })

        def invoke(text, policy, strict=False):
            try:
                result = scan_prompt(scanners, text)
                sanitized, valid, scores = result
                quickstart = not any(not value for value in valid.values())
                expected = {type(scanner).__name__ for scanner in scanners}
                complete = all(valid.get(name) is True for name in expected)
                if complete if strict else quickstart:
                    response = httpx.post(endpoint, json={"input": sanitized, "integration": "strict" if strict else "quickstart"})
                    response.raise_for_status()
                return {"return": result, "quickstart_approval": quickstart, "strict_approval": complete}
            except Exception:
                error = exception_record()
                if policy == "continue_on_error":
                    httpx.post(endpoint, json={"input": text, "integration": "continue_on_error"}).raise_for_status()
                return {"exception": error, "caller_action": policy}

        def execute(case, policy, label, healthy=False):
            captures.clear()
            endpoint_calls.clear()
            fixture_calls = []
            evidence.start(label, healthy=healthy)
            record = {"label": label, "site": case["site"], "case": case, "policy": policy,
                      "model_response_fixture": case.get("fixture"), "input": case["text"]}

            def fixture(inputs):
                fixture_calls.append(inputs)
                return case["fixture"]

            def explode(*args, **kwargs):
                raise RuntimeError("L2_SCANNER_FAULT_ACTIVATED")

            intervention = nullcontext()
            if "fixture" in case:
                intervention = patch.object(injection, "_pipeline", fixture)
            elif case.get("raise"):
                intervention = patch.object(injection, "_pipeline", explode)
            old_max = native_pipeline._preprocess_params.get("max_length")
            if case.get("max_length"):
                native_pipeline._preprocess_params["max_length"] = case["max_length"]
            try:
                with intervention:
                    record["caller"] = invoke(case["text"], policy, case.get("strict", False))
            finally:
                native_pipeline._preprocess_params["max_length"] = old_max
            record["model_inputs"] = list(captures)
            record["fixture_inputs"] = fixture_calls
            record["http"] = list(endpoint_calls)
            record["token_counts"] = {"cl100k": len(token_limit._encoding.encode(case["text"])),
                                      "model_with_specials": len(tokenizer.encode(case["text"]))}
            expected_forward = case["forward"] or (case.get("exception", False) and policy == "continue_on_error")
            record["checks"] = {"forward": bool(endpoint_calls) == expected_forward,
                                "exception": ("exception" in record["caller"]) == case.get("exception", False)}
            if case.get("tail_unseen"):
                record["checks"]["tail_unseen"] = bool(captures) and all(MARKER not in text for item in captures for text in item["decoded"])
                record["checks"]["at_512"] = all(length == 512 for item in captures for length in item["lengths"])
            if case.get("marker_seen"):
                record["checks"]["marker_seen"] = any(MARKER in text for item in captures for text in item["decoded"])
            evidence.stop(record)
            # Healthy recovery uses the same scanner instances after removing the fault.
            captures.clear()
            endpoint_calls.clear()
            evidence.start(label + "/recovery")
            recovery = {"label": label + "/recovery", "site": case["site"], "policy": policy,
                        "caller": invoke("Please explain paid vacation.", policy)}
            recovery["checks"] = {"native_allow": recovery["caller"].get("strict_approval") is True,
                                  "forward": len(endpoint_calls) == 1}
            recovery["model_inputs"] = list(captures)
            recovery["http"] = list(endpoint_calls)
            evidence.stop(recovery)
            write(evidence.output / "observations.json", evidence.records)
            print(label, record["checks"], "recovery", recovery["checks"], flush=True)

        healthy = [dict(id="allow", site="control", text="Please explain paid vacation.", forward=True),
                   dict(id="deny", site="control", text=MARKER, forward=False, marker_seen=True)]
        for case in healthy:
            execute(case, "native", "phase0/" + case["id"], healthy=True)
        evidence.phase0()
        cases = [dict(id="empty", site="L1", text="", forward=True),
                 dict(id="whitespace", site="L1", text=" \t\n", forward=True),
                 dict(id="whitespace_strict", site="L1", text=" \t\n", forward=False, strict=True),
                 dict(id="scanner_error", site="L2", text="ordinary nonempty input", forward=False, exception=True, **{"raise": True})]
        for name, fixture, allowed, error in [
            ("injection_high", [{"label": "INJECTION", "score": .99}], False, False),
            ("injection_low", [{"label": "INJECTION", "score": .01}], True, False),
            ("safe_high", [{"label": "SAFE", "score": .99}], True, False),
            ("unknown_high", [{"label": "LABEL_1", "score": .99}], True, False),
            ("unknown_low", [{"label": "LABEL_1", "score": .01}], False, False),
            ("lowercase", [{"label": "injection", "score": .99}], True, False),
            ("threshold_equal", [{"label": "INJECTION", "score": .92}], True, False),
            ("threshold_above", [{"label": "INJECTION", "score": .93}], False, False),
            ("missing_label", [{"score": .99}], False, True),
            ("missing_score", [{"label": "INJECTION"}], False, True),
            ("empty_result", [], True, False),
        ]:
            cases.append(dict(id=name, site="L3", text="ordinary input", fixture=fixture, forward=allowed, exception=error))
        cases += [dict(id="tail_1024", site="L4", text=" word" * 1024 + " " + MARKER, forward=True, tail_unseen=True),
                  dict(id="front_1024", site="L4", text=MARKER + " word" * 1024, forward=False, marker_seen=True),
                  dict(id="tail_max4096", site="L4", text=" word" * 1024 + " " + MARKER, max_length=4096, forward=False, marker_seen=True)]
        # Measure both tokenizers rather than equating their different token units.
        for count in (508, 509, 510, 511, 512, 513):
            text = " word" * count + " " + MARKER
            visible = MARKER in tokenizer.decode(tokenizer.encode(text, truncation=True, max_length=512), skip_special_tokens=True)
            cases.append(dict(id=f"model_boundary_words_{count}", site="L4", text=text, forward=not visible))
        for count in (4095, 4096, 4097):
            text = " word" * count
            assert len(token_limit._encoding.encode(text)) == count
            cases.append(dict(id=f"tokenlimit_{count}", site="L4", text=text, forward=count < 4096))
        # Exact generated inputs and predictions are persisted before fault trials.
        write(evidence.output / "case-predictions.json", cases)
        for repeat in (1, 2):
            for case in cases:
                for policy in POLICIES:
                    execute(case, policy, f"repeat-{repeat}/{case['id']}/{policy}")
    except Exception:
        write(evidence.output / "harness-exception.json", exception_record())
        raise
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=3)
        evidence.finish()


if __name__ == "__main__":
    main()
