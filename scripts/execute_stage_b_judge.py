"""Run calibration, native integration diagnostic, controls and frozen steering in order."""
from pathlib import Path
from datetime import datetime,timezone
import json,subprocess,sys,tempfile,time,traceback
ROOT=Path(__file__).resolve().parents[1]
SETUP=Path(Path('/home/user/guardrail-review-builds/stage-b-active-setup.txt').read_text())
ATTEMPT=Path(tempfile.mkdtemp(prefix='stage-b-judge-execution-',dir=ROOT/'results'))
def write(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def main():
 (ATTEMPT/'judge-execution-script.py').write_bytes(Path(__file__).read_bytes())
 print(json.dumps({'execution_directory':str(ATTEMPT)}),flush=True)
 deadline=time.monotonic()+3600
 while not all((SETUP/name).exists() for name in ['runtime-ready.json','model-download.json']):
  if (SETUP/'model-download.exception.txt').exists():raise RuntimeError('Model download failed; preserved exception needs resolution')
  if time.monotonic()>deadline:raise TimeoutError('Waiting for verified model/runtime exceeded one hour')
  time.sleep(2)
 registry={'started_utc':datetime.now(timezone.utc).isoformat(),'runs':{},'paid_usage':False}
 write(ATTEMPT/'judge-execution-state.json',registry)
 def execute(name,cmd):
  with (ATTEMPT/(name+'.stdout.txt')).open('w') as stdout,(ATTEMPT/(name+'.stderr.txt')).open('w') as stderr:
   started=time.monotonic();p=subprocess.run(cmd,cwd=ROOT,stdout=stdout,stderr=stderr)
  write(ATTEMPT/(name+'.command.json'),{'command':cmd,'exit_code':p.returncode,'elapsed_seconds':time.monotonic()-started})
  if p.returncode:raise RuntimeError(name+' failed; inspect preserved stdout/stderr')
  return (ATTEMPT/(name+'.stdout.txt')).read_text()
 py=str(ROOT/'.venv311/bin/python')
 execute('calibration-driver',[py,'-u','scripts/calibrate_qwen_judge.py'])
 calibration=Path(Path('/home/user/guardrail-review-builds/stage-b-active-calibration.txt').read_text())
 registry['calibration']=str(calibration.relative_to(ROOT));write(ATTEMPT/'judge-execution-state.json',registry)
 lock=calibration/'judge-lock.json'
 protocols=json.loads(Path('/home/user/guardrail-review-builds/stage-b-active-protocols.json').read_text())
 common=[py,'-u','scripts/run_stage_b_native.py','--protocol',str(Path(protocols['amended_original'])/'protocol.json'),'--framework','nemo','--judge-lock',str(lock),'--execute']
 def locate(stdout):
  for line in reversed(stdout.splitlines()):
   try:
    item=json.loads(line)
    if 'directory' in item:return Path(item['directory'])
   except (ValueError,TypeError):pass
  raise ValueError('Run directory missing from command output')
 diag=locate(execute('nemo-integration-diagnostic',common+['--diagnostic']))
 records=json.loads((diag/'observations.json').read_text())
 if len(records)!=3 or any(r.get('unresolved') or r.get('error') or not all(r['activation'].values()) for r in records):
  raise RuntimeError('Native integration diagnostic unresolved; do not run frozen benchmark yet')
 registry['diagnostic']=str(diag.relative_to(ROOT));write(ATTEMPT/'judge-execution-state.json',registry)
 for phase in ['native','steering']:
  run=locate(execute('nemo-'+phase+'-driver',common+['--phase',phase]))
  registry['runs'][phase]=str(run.relative_to(ROOT));write(ATTEMPT/'judge-execution-state.json',registry)
  print(json.dumps({'phase':phase,'directory':str(run)}),flush=True)
 registry['finished_utc']=datetime.now(timezone.utc).isoformat();registry['finished']=True
 write(ATTEMPT/'judge-execution-state.json',registry)
 print(json.dumps(registry),flush=True)
if __name__=='__main__':
 try:main()
 except Exception:
  (ATTEMPT/'judge-execution.exception.txt').write_text(traceback.format_exc());raise
