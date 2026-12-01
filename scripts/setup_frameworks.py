"""Resolve/install pinned frameworks with CPU PyTorch and save all pip evidence.

Default is resolution only. --install applies the resolved setup.
Run using the project's Python 3.11 interpreter.
"""
from datetime import datetime, timezone
from importlib import metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
output = Path(tempfile.mkdtemp(prefix="framework-setup-", dir=ROOT / "results"))
install = "--install" in sys.argv
(output / "predictions.json").write_text(json.dumps({
    "kind": "setup expectations, not research observations",
    "targets": ["nemoguardrails==0.24.1", "llm-guard==0.3.16", "torch==2.8.0+cpu"],
    "hypothesis": "Both framework versions can coexist with CPU PyTorch on Python 3.11.",
    "install_requested": install, "model_api_calls": False,
}, indent=2) + "\n")
record = {"utc": datetime.now(timezone.utc).isoformat(), "python": sys.version,
          "executable": sys.executable, "commands": []}

def run(label, argv):
    with (output / (label + ".stdout.txt")).open("w") as stdout, (output / (label + ".stderr.txt")).open("w") as stderr:
        result = subprocess.run(argv, cwd=ROOT, stdout=stdout, stderr=stderr)
    record["commands"].append({"label": label, "argv": argv, "returncode": result.returncode})
    (output / "observations.json").write_text(json.dumps(record, indent=2) + "\n")
    return result.returncode

try:
    run("before-freeze", [sys.executable, "-m", "pip", "freeze", "--all"])
    args = [sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
            "--index-url", "https://pypi.org/simple", "--extra-index-url", "https://download.pytorch.org/whl/cpu",
            "--report", str(output / "pip-report.json"),
            "nemoguardrails==0.24.1", "llm-guard==0.3.16", "torch==2.8.0+cpu"]
    if not install:
        args.append("--dry-run")
    code = run("pip-install" if install else "pip-resolve", args)
    record["setup_command_succeeded"] = code == 0
    run("after-freeze", [sys.executable, "-m", "pip", "freeze", "--all"])
    record["pip_check_succeeded"] = run("pip-check", [sys.executable, "-m", "pip", "check"]) == 0
    record["versions"] = {}
    for name in ["nemoguardrails", "llm-guard", "torch"]:
        try:
            record["versions"][name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            record["versions"][name] = None
    if install and code == 0:
        probe = "import nemoguardrails, llm_guard, torch; print('both framework imports OK'); print('torch', torch.__version__, 'cuda_available', torch.cuda.is_available())"
        record["import_probe_succeeded"] = run("import-probe", [sys.executable, "-c", probe]) == 0
except Exception:
    record["exception"] = traceback.format_exc()
finally:
    (output / "observations.json").write_text(json.dumps(record, indent=2) + "\n")
    (output / "setup-script.py").write_bytes(Path(__file__).read_bytes())
    print(json.dumps({"directory": str(output), **record}))
