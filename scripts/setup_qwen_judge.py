"""Pin and fetch public Qwen GGUF plus an isolated llama.cpp CPU build.

Never installs packages into the pinned framework environment or contacts a model API.
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,subprocess,sys,time,urllib.request
ROOT=Path(__file__).resolve().parents[1]

def write(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--setup-dir',type=Path);args=parser.parse_args()
 out=args.setup_dir.resolve() if args.setup_dir else Path(Path('/home/user/guardrail-review-builds/stage-b-active-setup.txt').read_text())
 (out/'setup-qwen-script.py').write_bytes(Path(__file__).read_bytes())
 candidate=json.loads((ROOT/'results/stage-b-preparation-vs8553se/judge-lock.candidate.json').read_text())
 release=json.loads((out/'runtime-release.json').read_text())
 commit=release['target_commitish']
 if len(commit)!=40:raise ValueError('Expected exact release commit')
 write(out/'predictions.json',{'utc':datetime.now(timezone.utc).isoformat(),'runtime_tag':release['tag_name'],
  'runtime_commit':commit,'model_revision':candidate['revision'],'model_hash':candidate['weight_sha256'],
  'quantization':'Q4_K_M','purpose':'download/build only; diagnostic calibration precedes evaluation',
  'paid_api_authorized':False,'human_review_complete':False})
 def run(name,cmd):
  start=time.monotonic()
  with (out/(name+'.stdout.txt')).open('w') as stdout,(out/(name+'.stderr.txt')).open('w') as stderr:
   p=subprocess.run(cmd,cwd=ROOT,stdout=stdout,stderr=stderr)
  write(out/(name+'.command.json'),{'command':cmd,'exit_code':p.returncode,'elapsed_seconds':time.monotonic()-start})
  if p.returncode:raise RuntimeError(name+' failed')
  print(json.dumps({'step':name,'exit_code':p.returncode}),flush=True)
 tools=ROOT/'.tools';tools.mkdir(exist_ok=True)
 env=tools/'judge-build'
 if not env.exists():run('create-tool-env',[sys.executable,'-m','venv',str(env)])
 run('install-cmake',[str(env/'bin/python'),'-m','pip','install','cmake==3.31.10'])
 run('tool-freeze',[str(env/'bin/python'),'-m','pip','freeze','--all'])
 source=tools/('llama.cpp-'+commit[:12])
 if not source.exists():run('runtime-clone',['git','clone','--depth','1','--branch',release['tag_name'],'https://github.com/ggml-org/llama.cpp.git',str(source)])
 rev=subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip()
 if rev!=commit:raise ValueError('Runtime commit mismatch')
 write(out/'runtime-source.json',{'path':str(source),'tag':release['tag_name'],'commit':rev,
  'git_status':subprocess.check_output(['git','-C',str(source),'status','--porcelain'],text=True)})
 run('configure',[str(env/'bin/cmake'),'-S',str(source),'-B',str(source/'build'),'-DCMAKE_BUILD_TYPE=Release',
      '-DGGML_CUDA=OFF','-DGGML_NATIVE=ON','-DLLAMA_CURL=OFF','-DLLAMA_BUILD_TESTS=OFF','-DLLAMA_BUILD_EXAMPLES=ON'])
 run('build',[str(env/'bin/cmake'),'--build',str(source/'build'),'--target','llama-server','--parallel','4'])
 binary=source/'build/bin/llama-server'
 run('runtime-version',[str(binary),'--version'])
 run('runtime-help',[str(binary),'--help'])
 run('runtime-linkage',['ldd',str(binary)])
 files=[]
 for p in sorted((source/'build/bin').glob('*')):
  if p.is_file():files.append({'name':p.name,'bytes':p.stat().st_size,'sha256':sha(p)})
 write(out/'runtime-binaries.json',files)
 for name in ['tools/server/README.md','CMakeLists.txt','common/chat.cpp','common/sampling.cpp','src/llama-model-loader.cpp','LICENSE']:
  p=source/name
  if p.is_file():
   target=out/'runtime-sources'/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(p.read_bytes())
 write(out/'runtime-ready.json',{'binary':str(binary),'binary_sha256':sha(binary),'commit':commit,'tag':release['tag_name'],'paid_usage':False})
 print(json.dumps({'runtime_ready':str(binary)}),flush=True)
if __name__=='__main__':main()
