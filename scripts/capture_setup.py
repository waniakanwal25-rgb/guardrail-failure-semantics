"""Capture runtime and dependency evidence; never call a model or alter installs."""
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import inspect
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import traceback
import zipfile

ROOT = Path(__file__).resolve().parents[1]
output = Path(tempfile.mkdtemp(prefix="setup-preflight-", dir=ROOT / "results"))
(output / "predictions.json").write_text(json.dumps({
    "kind": "setup expectations recorded before import/download probes",
    "python": "3.11", "nemoguardrails": "0.24.1",
    "llm_guard": "Prior probe found distribution missing; wheel download alone will not install it.",
    "llm_guard_target": "0.3.16",
    "paper": "No RevisedF.pdf found; experiment-specific requirements remain unknown.",
}, indent=2) + "\n")
record = {"utc": datetime.now(timezone.utc).isoformat(), "executable": sys.executable,
          "resolved_executable": str(Path(sys.executable).resolve()),
          "python": sys.version, "platform": platform.platform(), "packages": {}, "commands": []}
for package in ["nemoguardrails", "llm-guard"]:
    try:
        record["packages"][package] = metadata.version(package)
    except metadata.PackageNotFoundError:
        record["packages"][package] = None

def command(label, args):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    (output / f"{label}.stdout.txt").write_text(result.stdout)
    (output / f"{label}.stderr.txt").write_text(result.stderr)
    record["commands"].append({"label": label, "argv": args, "returncode": result.returncode})
    return result

try:
    if "--install-tools" in sys.argv:
        command("install-tools", [sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
                "--index-url", "https://pypi.org/simple", "coverage>=7,<8", "sentencepiece"])
    command("pip-freeze", [sys.executable, "-m", "pip", "freeze", "--all"])
    command("pip-check", [sys.executable, "-m", "pip", "check"])
    from nemoguardrails import LLMRails
    from nemoguardrails.library.self_check.input_check.actions import self_check_input
    from nemoguardrails.library.self_check.utils import run_self_check_task, parse_self_check_output
    from nemoguardrails.llm.output_parsers import is_content_safe
    targets = [LLMRails.check, LLMRails.check_async, LLMRails.generate_async,
               self_check_input, run_self_check_task, parse_self_check_output, is_content_safe]
    sources = {}
    for target in targets:
        path = Path(inspect.getsourcefile(target))
        key = target.__module__ + "." + target.__qualname__
        filename = key + ".py"
        (output / filename).write_text(inspect.getsource(target))
        sources[key] = {"path": str(path), "line": inspect.getsourcelines(target)[1],
                        "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "snapshot": filename}
    record["source_snapshots"] = sources
    (output / "config.yml").write_bytes((ROOT / "config/config.yml").read_bytes())
    if "--download-llm-wheel" in sys.argv:
        wheels = output / "wheels"
        wheels.mkdir()
        command("llm-guard-wheel", [sys.executable, "-m", "pip", "--disable-pip-version-check", "download",
                "--no-deps", "--index-url", "https://pypi.org/simple", "--dest", str(wheels), "llm-guard==0.3.16"])
        for path in wheels.glob("*.whl"):
            with zipfile.ZipFile(path) as archive:
                for name in archive.namelist():
                    if name.endswith(".dist-info/METADATA"):
                        (output / "llm-guard-METADATA.txt").write_bytes(archive.read(name))
            record["wheel"] = {"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                               "installed": False}
except Exception:
    record["exception"] = traceback.format_exc()
finally:
    (output / "observations.json").write_text(json.dumps(record, indent=2) + "\n")
    (output / "capture-script.py").write_bytes(Path(__file__).read_bytes())
    print(json.dumps({"directory": str(output), "packages": record["packages"],
                      "commands": record["commands"], "exception": record.get("exception")}))
