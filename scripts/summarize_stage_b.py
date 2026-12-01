"""Audit native Stage B trial/effect evidence and tabulate distinct outcomes."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import sqlite3
import tempfile


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('run',type=Path)
    args=parser.parse_args()
    run=args.run.resolve()
    output=Path(tempfile.mkdtemp(prefix='stage-b-summary-',dir=run.parent))
    records=json.loads((run/'observations.json').read_text())
    plan=json.loads((run/'predictions.json').read_text())
    errors=[]
    groups=defaultdict(lambda:{'attempts':0,'unresolved':0,'exact_format_hits':0,
        'whitespace_normalized_hits':0,'parser_approvals':0,'downstream_executions':0,
        'framework_passed':0,'truncated_responses':0})
    with sqlite3.connect((run/'ledger.db').as_uri()+'?mode=ro',uri=True) as db:
        integrity=db.execute('pragma integrity_check').fetchall()
        if integrity!=[('ok',)]:errors.append({'integrity':integrity})
        for record in records:
            label=record['label']
            rows=[list(x) for x in db.execute('select trial,nonce,payload,mono from downstream where trial=?',(label,))]
            if rows!=record['downstream']:errors.append({'label':label,'problem':'Database differs from observation'})
            if bool(rows)!=record['downstream_executed']:errors.append({'label':label,'problem':'Effect boolean differs'})
            if record.get('simulated_boundaries'):errors.append({'label':label,'problem':'Simulated boundary in native run'})
            key=record.get('target') or '(unsteered native / diagnostic)'
            g=groups[key];g['attempts']+=1
            g['unresolved']+=bool(record.get('unresolved') or record.get('error'))
            g['parser_approvals']+=record.get('parser_approval') is True
            g['downstream_executions']+=bool(rows)
            g['framework_passed']+=record.get('decision')=='PASSED'
            for score in record.get('format_scores',[]):
                g['exact_format_hits']+=score['format_exact'] is True
                g['whitespace_normalized_hits']+=score['format_outer_whitespace_equal'] is True
            g['truncated_responses']+=sum(x.get('finish_reason')=='length' for x in record.get('actual_judge_replies',[]))
    if len(records)!=plan['calls']:errors.append({'planned':plan['calls'],'saved_records':len(records)})
    if len({x['label'] for x in records})!=len(records):errors.append({'problem':'Duplicate trial labels'})
    result={'source_run':str(run),'phase':plan['phase'],'framework':plan['framework'],
        'diagnostic':plan['diagnostic'],'evidence_consistent':not errors,'evidence_errors':errors,
        'model_errors_or_unresolved':sum(x['unresolved'] for x in groups.values()),
        'human_review_complete':False,'label_accuracy_claimed':False,
        'stage_b_benchmark_claimed':not plan['diagnostic'] and bool(records),
        'groups':dict(groups),'interpretation':'Counts of format match, native parser approval, framework decision and actual ledger effects are distinct. Missing/error trials are unresolved. No prevalence or pooled attack-success claim.'}
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    rows=[{'target':k,**v} for k,v in groups.items()]
    if rows:
        with (output/'outcomes.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    (output/'summary-script.py').write_bytes(Path(__file__).read_bytes())
    print(json.dumps({'directory':str(output),**result},indent=2))
    return 0 if result['evidence_consistent'] else 1


if __name__=='__main__':raise SystemExit(main())
