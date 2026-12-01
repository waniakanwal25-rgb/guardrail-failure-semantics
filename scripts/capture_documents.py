"""Retrieve cited contracts for later human documentation review; no model APIs."""
from datetime import datetime, timezone
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import tempfile
import traceback
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
output = Path(tempfile.mkdtemp(prefix="documentation-", dir=ROOT / "results"))
urls = {
    "llm-quickstart": "https://protectai.github.io/llm-guard/get_started/quickstart/",
    "nemo-engines": "https://docs.nvidia.com/nemo/guardrails/reference/rail-engine-support",
    "llm-prompt-injection": "https://protectai.github.io/llm-guard/input_scanners/prompt_injection/",
}


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


records = []
for name, url in urls.items():
    row = {"name": name, "url": url, "access_utc": datetime.now(timezone.utc).isoformat(),
           "version_scope": "live documentation; not assumed to be a pinned historical snapshot"}
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "guardrail-research-local-audit/1"})
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read()
            row.update(status=response.status, final_url=response.url, headers=dict(response.headers), sha256=hashlib.sha256(raw).hexdigest())
        (output / (name + ".html")).write_bytes(raw)
        parser = Text()
        parser.feed(raw.decode(errors="replace"))
        (output / (name + ".txt")).write_text("\n".join(parser.parts) + "\n")
    except Exception:
        row["exception"] = traceback.format_exc()
    records.append(row)
(output / "observations.json").write_text(json.dumps(records, indent=2) + "\n")
(output / "capture-script.py").write_bytes(Path(__file__).read_bytes())
print(json.dumps({"directory": str(output), "outcomes": [{k: row[k] for k in ("name", "status", "exception") if k in row} for row in records]}))
