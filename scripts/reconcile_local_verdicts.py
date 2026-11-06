"""Dry-run-first historical re-evaluation. Never rewrites raw simulator metrics."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

from src.services.active_testing import evaluate, EvaluationRules


def reconcile(db_path, *, apply=False):
    path=Path(db_path)
    if not path.is_file():raise FileNotFoundError(path)
    uri=path.resolve().as_uri()+'?mode=ro'
    with sqlite3.connect(uri,uri=True) as conn:
        raw=conn.execute('SELECT id,payload FROM local_runs ORDER BY created_at').fetchall()
    changes=[];unchanged=0;legacy=0;full=0;not_reevaluable=0;threshold_changes=0;assessments=[]
    for rid,payload in raw:
        run=json.loads(payload);old=run.get('evaluation',{}).get('status',run.get('status'))
        rules=EvaluationRules(**run.get('evaluation',{}).get('rules',{}))
        metrics=run.get('metrics')
        if not metrics:not_reevaluable+=1
        elif metrics.get('metric_contract_version') and metrics.get('telemetry_integrity',{}).get('complete') and metrics.get('exposure_checks'):full+=1
        else:legacy+=1
        if not metrics:
            # A stored preflight rejection has no simulator metrics; retain invalidity.
            new={'status':old,'reasons':['No runtime evidence to safely re-evaluate']}
        else:new=evaluate(metrics,rules,error=run.get('execution',{}).get('error') if old=='SYSTEM_ERROR' else None)
        assessments.append({'run_id':rid,'evidence':'not_re_evaluable' if not metrics else 'full_versioned' if metrics.get('metric_contract_version') and metrics.get('telemetry_integrity',{}).get('complete') and metrics.get('exposure_checks') else 'legacy_inferred',
                            'adaptive_evidence_eligible':new.get('adaptive_evidence_eligible',False),
                            'old_verdict':old,'new_verdict':new['status']})
        if new['status']!=old and metrics and not metrics.get('collision') and new['status']=='FAIL':threshold_changes+=1
        if new['status']==old:unchanged+=1;continue
        changes.append({'run_id':rid,'old_verdict':old,'new_verdict':new['status'],
                        'reason':new['reasons'],'exposure_evidence':new.get('exposure_evidence'),
                        'original_payload_sha256':hashlib.sha256(payload.encode()).hexdigest()})
    report={'database':str(path.resolve()),'dry_run':not apply,'runs_inspected':len(raw),
            'unchanged':unchanged,'would_change':len(changes),'changes':changes,
            'breakdown':dict(Counter(x['old_verdict']+' -> '+x['new_verdict'] for x in changes)),
            'historical_data_overwritten':False,'full_evidence':full,'legacy_ambiguous':legacy,
            'not_re_evaluable':not_reevaluable,'threshold_driven_changes':threshold_changes,'assessments':assessments}
    if apply:
        # Preserve exact old payloads; transactional compare-and-swap prevents stale overwrite.
        backup=path.with_name(path.name+'.reconciliation_backup.json')
        with backup.open('x',encoding='utf-8') as stream:json.dump(raw,stream,indent=2)
        by_id={rid:payload for rid,payload in raw}
        with sqlite3.connect(path) as conn:
            for change in changes:
                run=json.loads(by_id[change['run_id']])
                run['previous_evaluation']=run.get('evaluation');run['status']=change['new_verdict']
                run['evaluation']=evaluate(run['metrics'],EvaluationRules(**(run['previous_evaluation']or{}).get('rules',{})))
                run['reconciliation']={'source':'phase1_v2','original_payload_sha256':change['original_payload_sha256']}
                cursor=conn.execute('UPDATE local_runs SET payload=? WHERE id=? AND payload=?',
                    (json.dumps(run,sort_keys=True),change['run_id'],by_id[change['run_id']]))
                if cursor.rowcount!=1:raise RuntimeError('Historical evidence changed during reconciliation')
        report.update(historical_data_overwritten=True,backup=str(backup),
                      warning='Raw metrics and existing artifacts/RAG/campaign summaries remain original; reconciliation is recorded in SQLite only. Reindexing is a separate explicit operation.')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('database',type=Path);p.add_argument('--apply',action='store_true')
    p.add_argument('--report',type=Path)
    args=p.parse_args();report=reconcile(args.database,apply=args.apply)
    text=json.dumps(report,indent=2,ensure_ascii=False)
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(text,encoding='utf-8')
    print(text)


if __name__=='__main__':main()
