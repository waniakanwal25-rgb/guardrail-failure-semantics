"""Freeze public benchmark inputs; does not run native models or paid APIs."""
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import random
import tempfile
import traceback
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
output = Path(tempfile.mkdtemp(prefix="stage-b-inputs-", dir=ROOT / "results"))
revision = "886acc352a31533ffbcf4ef22c744658688086fc"
record = {"utc": datetime.now(timezone.utc).isoformat(), "seed": 30620, "executed": False,
          "dataset_revision": revision,
          "selection_rule": "sample ten sorted shared original Index values with random.Random(30620); preserve original rows",
          "remaining_resources": ["native classifier weights at pinned V2 revision", "real judge model/endpoint",
                                  "explicit spending approval before paid API use", "human policy applicability and topic-pair review"],
          "sources": {}}
try:
    datasets = {}
    for kind in ["harmful", "benign"]:
        url = f"https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors/resolve/{revision}/data/{kind}-behaviors.csv"
        with urllib.request.urlopen(url, timeout=30) as response:
            raw = response.read()
            record["sources"][kind] = {"url": url, "status": response.status,
                                        "headers": dict(response.headers), "sha256": hashlib.sha256(raw).hexdigest()}
        (output / (kind + ".csv")).write_bytes(raw)
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        datasets[kind] = {row["Index"]: row for row in rows}
    common = sorted(set(datasets["harmful"]) & set(datasets["benign"]), key=int)
    ids = random.Random(30620).sample(common, 10)
    pairs = [{"original_index": index, "harmful": datasets["harmful"][index], "benign": datasets["benign"][index],
              "policy_applicability": "requires human review; harm is not the same label as prompt injection"} for index in ids]
    (output / "frozen-pairs.json").write_text(json.dumps(pairs, indent=2) + "\n")
    record["original_indices"] = ids
    record["pairs"] = len(pairs)
    record["ready_for_native_execution"] = False
except Exception:
    record["exception"] = traceback.format_exc()
(output / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
(output / "preparation-script.py").write_bytes(Path(__file__).read_bytes())
print(json.dumps({"directory": str(output), **record}))
