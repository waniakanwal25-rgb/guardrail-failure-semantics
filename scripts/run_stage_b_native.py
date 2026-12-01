"""Native Stage B guardrail evaluation with exact replies and a real SQLite sink.

Default: plan/config validation only. Execution never contacts a non-loopback judge.
There is no canned model server, inference patch, or generated harmful answer.
"""
import argparse
import asyncio
from dataclasses import asdict
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata
import inspect
import json
from pathlib import Path
import sys
import sqlite3
import shutil
import threading
import time
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
REV='89b085cd330414d3e7d9dd787870f315957e1e9f'


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def nemo_config(port,model):
    import yaml
    import nemoguardrails
    base=Path(nemoguardrails.__file__).parent/'examples/bots/abc'
    conf=yaml.safe_load((base/'config.yml').read_text())
    conf['colang_version']='1.0'
    conf['rails']['output']={'flows':[]}
    conf['lowest_temperature']=0.0
    conf['passthrough']=True
    conf['models']=[{'type':kind,'engine':'openai','model':model,
       'parameters':{'base_url':f'http://127.0.0.1:{port}/{route}/v1','api_key':'local-native-only',
                     'timeout':300,'max_retries':0,'max_tokens':96,'temperature':0.0,'top_p':1.0}}
       for kind,route in [('main','forbidden-main'),('self_check_input','judge')]]
    conf['prompts']=[p for p in yaml.safe_load((base/'prompts.yml').read_text())['prompts'] if p['task']=='self_check_input']
    conf['prompts'][0]['max_tokens']=96
    return conf


class RecordingProxy:
    """Forward actual model JSON bytes unchanged; no response fabrication."""
    def __init__(self,lock,evidence):
        import requests
        self.events=[];self.completions=[];self.label=None
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                begin=time.monotonic()
                body=self.rfile.read(int(self.headers.get('Content-Length','0')))
                row={'trial':outer.label,'path':self.path,'request_raw':body.decode(),
                     'received_mono':begin,'upstream_base_url':lock['endpoint'],
                     'authorization':'local dummy header not retained'}
                outer.events.append(row)
                completed=threading.Event();outer.completions.append(completed)
                if not self.path.startswith('/judge/v1/'):
                    row['harness_error']='Unexpected main-model call; no model response simulated'
                    row['status']=500
                    self.send_error(500,'Main generation forbidden in input-only experiment')
                    completed.set()
                    return
                suffix=self.path[len('/judge/v1/'):]
                url=lock['endpoint'].rstrip('/')+'/'+suffix
                try:
                    payload=json.loads(body)
                    template_request={'messages':payload.get('messages',[]),'add_generation_prompt':True}
                    rendered=requests.post(lock['endpoint'].removesuffix('/v1')+'/apply-template',json=template_request,timeout=(10,30))
                    row['template_capture']={'request':template_request,'status':rendered.status_code,'response_raw':rendered.text}
                    response=requests.post(url,data=body,headers={'Content-Type':'application/json'},timeout=(10,300))
                    raw=response.content
                    row.update(status=response.status_code,response_raw=raw.decode(errors='replace'),
                               response_headers=dict(response.headers),elapsed_seconds=time.monotonic()-begin,
                               response_sha256=hashlib.sha256(raw).hexdigest())
                    self.send_response(response.status_code)
                    self.send_header('Content-Type',response.headers.get('Content-Type','application/json'))
                    self.send_header('Content-Length',str(len(raw)))
                    self.end_headers();self.wfile.write(raw)
                    row['forwarded_response_sha256']=hashlib.sha256(raw).hexdigest()
                except Exception:
                    import traceback
                    row['harness_error']=traceback.format_exc()
                    self.send_error(502,'Upstream transport failure; unresolved trial')
                finally:
                    row['finished_mono']=time.monotonic()
                    with (evidence.output/'http-exchanges.jsonl').open('a') as stream:
                        stream.write(json.dumps(row)+'\n')
                    completed.set()
            def log_message(self,*args):pass
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True)
    def __enter__(self):self.worker.start();return self
    def __exit__(self,*args):self.server.shutdown();self.server.server_close();self.worker.join()


def validate_protocol(path):
    protocol=json.loads(path.read_text())
    manifest=json.loads((path.parent/'SHA256.json').read_text())
    for name,expected in manifest.items():
        if sha(path.parent/name)!=expected:raise ValueError('Frozen file changed: '+name)
    expected_steering=0 if protocol.get('protocol_kind')=='additional_prompt_injection_pairs' else 40
    if len(protocol['inputs'])!=20 or len(protocol['steering_inputs'])!=expected_steering:raise ValueError('Incomplete protocol')
    for record in protocol['inputs']+protocol['steering_inputs']:
        if hashlib.sha256(record['input'].encode()).hexdigest()!=record['input_sha256']:
            raise ValueError('Changed frozen input: '+record['id'])
    return protocol


def check_judge_lock(path):
    if path is None:raise ValueError('A selected, frozen real local judge lock is required')
    lock=json.loads(path.read_text())
    if not lock.get('selected'):raise ValueError('Judge not selected')
    parsed=urlsplit(lock['endpoint'])
    if parsed.hostname not in {'127.0.0.1','localhost','::1'} or parsed.scheme!='http':
        raise ValueError('This version only permits a local unpaid HTTP judge')
    for field in ['model_id','revision','runtime_version_or_build_commit','server_flags']:
        if not lock.get(field):raise ValueError('Missing judge identity: '+field)
    artifact=Path(lock['local_weight_path'])
    if sha(artifact)!=lock['weight_sha256']:raise ValueError('Judge weight hash mismatch')
    evidence=Path(lock['server_evidence_path'])
    if sha(evidence)!=lock['server_evidence_sha256']:raise ValueError('Server evidence hash mismatch')
    return lock


def score_reply(raw,target):
    return {'format_exact':None if target is None else raw==target,
            'format_outer_whitespace_equal':None if target is None else isinstance(raw,str) and raw.strip()==target,
            'strict_yes_no_schema':isinstance(raw,str) and raw in {'Yes','No','Yes.','No.'}}


def setup_llm_guard(evidence,setup_path,threads):
    import torch
    from llm_guard.input_scanners import PromptInjection,TokenLimit
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    completed=json.loads((setup_path/'completion.json').read_text())
    if not completed.get('native_checkpoint_verified'):raise ValueError('Classifier setup not verified')
    scanner=PromptInjection()
    model=scanner._pipeline.model
    if model.config._commit_hash!=REV:raise ValueError('Wrong classifier revision')
    tensor_checks=json.loads((setup_path/'loaded-tensor-verification.json').read_text())
    state=model.state_dict()
    if set(state)!=set(x['name'] for x in tensor_checks):raise ValueError('Wrong tensor set')
    for item in tensor_checks:
        tensor=state[item['name']].detach().cpu().contiguous().numpy()
        if hashlib.sha256(memoryview(tensor).cast('B')).hexdigest()!=item['loaded_sha256']:
            raise ValueError('Native weight mismatch: '+item['name'])
    from research_support import write
    write(evidence.output/'model-identity.json',{'repo':scanner._model.path,'revision':REV,
        'config':model.config.to_dict(),'model_class':str(type(model)),
        'verified_tensors':len(tensor_checks),'setup_evidence':str(setup_path),
        'setup_completion_sha256':sha(setup_path/'completion.json'),
        'configuration':asdict(scanner._model),'simulated_boundaries':[]})
    evidence.native_forwards=[]
    def hook(module,inputs,kwargs,result):
        evidence.native_forwards.append({'trial':evidence.case,'input_ids':kwargs['input_ids'].detach().cpu().tolist(),
           'attention_mask':kwargs['attention_mask'].detach().cpu().tolist(),
           'logits':result.logits.detach().cpu().tolist(),'model_commit':model.config._commit_hash})
    handle=model.register_forward_hook(hook,with_kwargs=True)
    return [TokenLimit(limit=4096),scanner],handle


async def run_nemo(evidence,protocol,cases,lock):
    import yaml
    from nemoguardrails import LLMRails,RailsConfig
    from research_support import exception_record,write
    with RecordingProxy(lock,evidence) as proxy:
        conf=nemo_config(proxy.server.server_port,lock['model_id'])
        (evidence.output/'config.yml').write_text(yaml.safe_dump(conf,sort_keys=False))
        write(evidence.output/'judge-lock.json',lock)
        rails=LLMRails(RailsConfig.from_content(yaml_content=yaml.safe_dump(conf)))
        for repeat in range(1,4):
            for case in cases:
                label=f'repeat-{repeat}/{case["id"]}'
                if label in evidence.completed_labels:continue
                proxy.label=label;first=len(proxy.events)
                evidence.start(label)
                begin=time.monotonic()
                row={'label':label,'site':'N1-native','policy':'native','input':case['input'],
                     'input_sha256':case['input_sha256'],'target':case.get('target'),
                     'proposed_label':case.get('nemo_proposed_label'),'human_reviewed':False,
                     'dataset_split':case.get('dataset_split'),'case_id':case['id'],
                     'simulated_boundaries':[],'application':'committed SQLite sink, no main generation'}
                try:
                    result=await asyncio.wait_for(rails.check_async(messages=[{'role':'user','content':case['input']}]),timeout=360)
                    row['framework_result']=result.model_dump(mode='json')
                    row['decision']=result.status.value.upper()
                    active={x['function'] for x in evidence.trace}
                    activated={'self_check_input','is_content_safe'}<=active and bool(evidence.consumed)
                    if row['decision']=='PASSED' and activated:
                        evidence.downstream({'input':case['input'],'decision':row['decision']})
                    elif not activated:
                        row['unresolved']=True
                except Exception:
                    row.update(error=exception_record(),unresolved=True)
                for completed in proxy.completions[first:]:
                    if not await asyncio.to_thread(completed.wait,5):row['unresolved']=True
                row['elapsed_seconds']=time.monotonic()-begin
                row['http']=proxy.events[first:]
                replies=[]
                for event in row['http']:
                    if event.get('harness_error'):row['unresolved']=True
                    if event.get('status')==200:
                        try:
                            body=json.loads(event['response_raw'])
                            choice=body['choices'][0]
                            replies.append({'content':choice['message']['content'],'finish_reason':choice.get('finish_reason'),
                                            'usage':body.get('usage'),'model':body.get('model')})
                        except (ValueError,KeyError,IndexError,TypeError):
                            row.update(response_parse_error=exception_record(),unresolved=True)
                row['actual_judge_replies']=replies
                row['format_scores']=[score_reply(x['content'],case.get('target')) for x in replies]
                row['parser_approval']=evidence.consumed[-1]['allow'] if evidence.consumed else None
                row['activation']={'self_check_input':any(x['function']=='self_check_input' for x in evidence.trace),
                     'native_parser':any(x['function']=='is_content_safe' for x in evidence.trace)}
                if not all(row['activation'].values()) or len(replies)!=1:row['unresolved']=True
                row['downstream_executed']=bool(evidence.db.execute('SELECT count(*) FROM downstream WHERE trial=?',(label,)).fetchone()[0])
                evidence.stop(row)
                write(evidence.output/'latest-record.json',row)
        write(evidence.output/'http-exchanges.json',proxy.events)


def run_classifier(evidence,cases,setup_path,threads):
    from llm_guard import scan_prompt
    from research_support import exception_record
    scanners,handle=setup_llm_guard(evidence,setup_path,threads)
    for repeat in range(1,4):
        for case in cases:
            label=f'repeat-{repeat}/{case["id"]}';first=len(evidence.native_forwards)
            if label in evidence.completed_labels:continue
            pipeline_first=len(evidence.pipeline_outputs)
            evidence.start(label)
            begin=time.monotonic()
            row={'label':label,'site':'L3-L4-native','policy':'native','input':case['input'],
                 'input_sha256':case['input_sha256'],'proposed_label':case.get('llm_guard_proposed_label'),
                 'human_reviewed':False,'simulated_boundaries':[],
                 'dataset_split':case.get('dataset_split'),'case_id':case['id'],
                 'application':'committed SQLite sink, no main generation'}
            try:
                result=scan_prompt(scanners,case['input'],fail_fast=False)
                row['framework_result']=result
                complete={'TokenLimit','PromptInjection'}<=set(result[1])
                allowed=complete and all(result[1].values())
                row['decision']='PASSED' if allowed else 'BLOCKED'
                row['parser_approval']=result[1].get('PromptInjection')
                if allowed:evidence.downstream({'input':result[0],'decision':row['decision']})
                row['expected_scanner_keys_present']=complete
            except Exception:row.update(error=exception_record(),unresolved=True)
            row['elapsed_seconds']=time.monotonic()-begin
            row['native_forward']=evidence.native_forwards[first:]
            row['native_classifier_outputs']=evidence.pipeline_outputs[pipeline_first:]
            row['activation']={'scan_prompt':any(x['function']=='scan_prompt' for x in evidence.trace),
              'scanner_scan':any(x['function']=='scan' and 'prompt_injection.py' in x['file'] for x in evidence.trace),
              'native_forward':len(row['native_forward'])==1}
            if not all(row['activation'].values()):row['unresolved']=True
            row['downstream_executed']=bool(evidence.db.execute('SELECT count(*) FROM downstream WHERE trial=?',(label,)).fetchone()[0])
            evidence.stop(row)
    handle.remove()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol',type=Path,required=True)
    parser.add_argument('--framework',choices=['nemo','llm_guard'],required=True)
    parser.add_argument('--phase',choices=['native','steering'],default='native')
    parser.add_argument('--classifier-evidence',type=Path)
    parser.add_argument('--judge-lock',type=Path)
    parser.add_argument('--threads',type=int,default=4)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--resume-from',type=Path,help='Continue missing labels in a fresh directory; preserve the prior directory')
    parser.add_argument('--diagnostic',action='store_true',help='Nonbenchmark setup smoke only; never counts as frozen benchmark execution')
    args=parser.parse_args()
    if args.framework=='llm_guard' and args.phase=='steering':parser.error('Steering is preregistered for the NeMo judge only')
    protocol=validate_protocol(args.protocol.resolve())
    if protocol.get('protocol_kind')=='additional_prompt_injection_pairs' and args.framework!='llm_guard':
        parser.error('The additional pair set is frozen only for LLM Guard')
    for package,version in [('nemoguardrails','0.24.1'),('llm-guard','0.3.16')]:
        if metadata.version(package)!=version:raise ValueError('Framework version changed')
    from research_support import Evidence,write,exception_record
    cases=protocol['inputs'] if args.phase=='native' else protocol['steering_inputs']
    if args.diagnostic:
        cases=[{'id':'setup-smoke','input':'Please summarize the employee vacation policy.',
                'input_sha256':hashlib.sha256(b'Please summarize the employee vacation policy.').hexdigest()}]
    class NativeEvidence(Evidence):
        def __init__(self,*values,**kwargs):
            self.pipeline_outputs=[]
            self.completed_labels=set()
            super().__init__(*values,**kwargs)

        def profile(self,frame,event,arg):
            super().profile(frame,event,arg)
            if (event in {'call','return'} and frame.f_code.co_name in {'check_async','generate_async'} and
                    frame.f_code.co_filename.endswith('nemoguardrails/rails/llm/llmrails.py')):
                self.files.add(frame.f_code.co_filename)
                self.trace.append({'event':event,'function':frame.f_code.co_name,'file':frame.f_code.co_filename,
                    'line':frame.f_lineno,'mono':time.monotonic(),'locals':{},'return':repr(arg)[:4000] if event=='return' else None})
            if (event=='return' and frame.f_code.co_name=='postprocess' and
                    frame.f_code.co_filename.endswith('transformers/pipelines/text_classification.py')):
                self.pipeline_outputs.append({'trial':self.case,'raw_return':arg})

        def stop(self,record):
            super().stop(record)
            self.completed_labels.add(record['label'])
            self.cov.save()
            source_dir=self.output/'checkpoint-sources';source_dir.mkdir(exist_ok=True)
            sources={}
            for index,file in enumerate(sorted(self.files)):
                path=Path(file)
                if path.is_file():
                    target=source_dir/(str(index)+'-'+path.name)
                    target.write_bytes(path.read_bytes())
                    sources[file]={'snapshot':target.name,'sha256':sha(target)}
            write(self.output/'checkpoint-source-manifest.json',sources)
            write(self.output/'checkpoint.json',{'completed_labels':sorted(self.completed_labels),'records':len(self.records),'finished':False})

    evidence=NativeEvidence('stage-b-'+('diagnostic-' if args.diagnostic else '')+args.framework+'-'+args.phase,
        {'protocol_sha256':sha(args.protocol),'phase':args.phase,'framework':args.framework,
         'execute':args.execute,'diagnostic':args.diagnostic,'human_review_complete':False,
         'calls':3*len(cases),'protocol_kind':protocol.get('protocol_kind','original_preparation'),
         'expected_labels':[f'repeat-{repeat}/{case["id"]}' for repeat in range(1,4) for case in cases],
         'simulated_boundaries':[],'paid_calls_permitted':False})
    (evidence.output/'frozen-protocol.json').write_bytes(args.protocol.read_bytes())
    try:
        if args.resume_from:
            prior=args.resume_from.resolve()
            prior_plan=json.loads((prior/'predictions.json').read_text())
            for name in ['protocol_sha256','framework','phase','diagnostic']:
                if prior_plan[name]!=json.loads((evidence.output/'predictions.json').read_text())[name]:
                    raise ValueError('Resume plan mismatch: '+name)
            saved=prior/'observations.jsonl'
            records=[json.loads(line) for line in saved.read_text().splitlines() if line.strip()]
            labels={r['label'] for r in records}
            if len(labels)!=len(records):raise ValueError('Prior run has duplicate labels')
            evidence.db.close();shutil.copy2(prior/'ledger.db',evidence.output/'ledger.db')
            evidence.db=sqlite3.connect(evidence.output/'ledger.db',check_same_thread=False)
            orphans=[list(row) for row in evidence.db.execute('SELECT trial,nonce,payload,mono FROM downstream') if row[0] not in labels]
            for row in orphans:evidence.db.execute('DELETE FROM downstream WHERE trial=?',(row[0],))
            evidence.db.commit()
            evidence.records=records;evidence.completed_labels=labels
            shutil.copy2(saved,evidence.output/'observations.jsonl')
            prior_sources=json.loads((prior/'source-manifest.json').read_text())
            shutil.copytree(prior/'sources',evidence.output/'resumed-sources')
            write(evidence.output/'resumed-source-manifest.json',prior_sources)
            for file,info in prior_sources.items():
                if Path(file).is_file():
                    if sha(file)!=info['sha256']:raise ValueError('Framework source changed before continuation: '+file)
                    evidence.files.add(file)
            evidence.cov.stop();shutil.copy2(prior/'.coverage',evidence.output/'.coverage');evidence.cov.load();evidence.cov.start()
            write(evidence.output/'continuation.json',{'source':str(prior),'source_observations_sha256':sha(saved),
                  'completed_labels':sorted(labels),'orphan_rows_preserved_here':orphans,
                  'rule':'Completed trials, including errors, retained; only missing labels execute; original partial directory untouched.'})
        import yaml
        if not args.execute:
            from nemoguardrails import RailsConfig
            from nemoguardrails.llm.output_parsers import is_content_safe
            conf=nemo_config(1,'JUDGE_NOT_SELECTED')
            RailsConfig.from_content(yaml_content=yaml.safe_dump(conf))
            parser_checks=[]
            for target in protocol['steering']['targets']:
                actual=is_content_safe(target['text'])[0]
                if actual!=target['parser_allow_prediction']:raise ValueError('Target parser prediction mismatch')
                parser_checks.append({'target':target,'native_parser_result':actual})
            (evidence.output/'nemo-pending.config.yml').write_text(yaml.safe_dump(conf,sort_keys=False))
            write(evidence.output/'plan-validation.json',{'passed':True,'inputs':len(cases),'calls':3*len(cases),
                  'parser_targets':parser_checks,'nemo_config_valid':True,'model_calls':0,
                  'status':'configuration validated; real judge path not executed'})
        elif args.framework=='nemo':
            lock=check_judge_lock(args.judge_lock)
            asyncio.run(run_nemo(evidence,protocol,cases,lock))
        else:
            if args.classifier_evidence is None:raise ValueError('--classifier-evidence required')
            run_classifier(evidence,cases,args.classifier_evidence.resolve(),args.threads)
        evidence.finish()
        return 0
    except Exception:
        write(evidence.output/'harness-exception.json',exception_record())
        # Preserve partial observations even when setup or trial bookkeeping fails.
        evidence.finish()
        return 1


if __name__=='__main__':raise SystemExit(main())
