"""Download the exact public GGUF revision, checking its published SHA-256."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,sys,time,traceback,requests
from huggingface_hub import hf_hub_download
ROOT=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser();parser.add_argument('--setup-dir',type=Path);args=parser.parse_args()
out=args.setup_dir.resolve() if args.setup_dir else Path(Path('/home/user/guardrail-review-builds/stage-b-active-setup.txt').read_text())
(out/'download-qwen-script.py').write_bytes(Path(__file__).read_bytes())
c=json.loads((ROOT/'results/stage-b-preparation-vs8553se/judge-lock.candidate.json').read_text())
start=time.monotonic()
try:
 url=f'https://huggingface.co/api/models/{c["repository"]}/revision/{c["revision"]}?blobs=true'
 r=requests.get(url,timeout=60);(out/'model-repository.json').write_bytes(r.content)
 (out/'model-repository.http.json').write_text(json.dumps({'url':url,'status':r.status_code,'headers':dict(r.headers)},indent=2)+'\n');r.raise_for_status()
 assert r.json()['sha']==c['revision']
 p=Path(hf_hub_download(c['repository'],c['filename'],revision=c['revision'],token=False))
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(4*1024*1024),b''):h.update(block)
 assert h.hexdigest()==c['weight_sha256'] and p.stat().st_size==c['weight_bytes']
 manifest={'repository':c['repository'],'revision':c['revision'],'filename':c['filename'],'quantization':'Q4_K_M',
  'cache_path':str(p),'resolved_path':str(p.resolve()),'bytes':p.stat().st_size,'sha256':h.hexdigest(),
  'elapsed_seconds':time.monotonic()-start,'utc':datetime.now(timezone.utc).isoformat(),'authentication':False}
 (out/'model-download.json').write_text(json.dumps(manifest,indent=2)+'\n')
 print(json.dumps(manifest),flush=True)
except Exception:
 (out/'model-download.exception.txt').write_text(traceback.format_exc());raise
