"""Evidence-producing Phase 1 acceptance; real LLM only, no template fallback."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

from src.services.local_demo import LocalDemoService
from src.services.local_planner import PlannerFailure
from src.services.rag import ScenarioRAG
from src.services.active_testing import evaluate
from scripts.reconcile_local_verdicts import reconcile

PROMPT='A motorcycle cuts in front of the ego vehicle at an intersection in wet weather.'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path('output/phase1_final'))
    p.add_argument('--repeats',type=int,default=3)
    p.add_argument('--history',type=Path,default=Path('output/acceptance_30_runs/experience.db'))
    args=p.parse_args()
    if not 1<=args.repeats<=5:p.error('Acceptance repeats must be 1–5')
    args.root.mkdir(parents=True,exist_ok=True)
    rag=ScenarioRAG(path=args.root/'rag_index',auto_seed=True)
    svc=LocalDemoService(args.root,rag=rag)
    report={'prompt':PROMPT,'acceptance_mode':'llm','runs':[]}
    try:
        report['health_before']=svc.carla.health_check()
        print('HEALTH',report['health_before']['status'],flush=True)
        row=svc.generate(PROMPT,mode='llm',family='motorcycle_cut_in',creator='phase1_acceptance_creator')
        report['generation']=row
        print('GENERATION',row['id'],row['validation']['valid'],flush=True)
        if row['validation']['valid']:
            # Explicit sandbox test fixture approval; not authenticated production HITL.
            svc.memory.review(row['id'],'phase1_sandbox_reviewer')
            for i in range(args.repeats):
                run=svc.execute(row['id']);report['runs'].append(run)
                print('RUN',i+1,run['run_id'],run['status'],run.get('execution',{}).get('cleanup'),flush=True)
                if run['status']=='SYSTEM_ERROR':break
        else:report['generation_failure']=row['validation']['errors']
        unsupported='Create three motorcycles performing simultaneous cut-ins.'
        before=len(svc.memory.scenarios())
        try:
            svc.generate(unsupported,mode='llm',family='motorcycle_cut_in')
            report['unsupported']={'rejected':False}
        except PlannerFailure as exc:
            report['unsupported']={'prompt':unsupported,'rejected':True,'reason':str(exc),
                                   'no_scenario_created':len(svc.memory.scenarios())==before}
        report['health_after']=svc.carla.health_check()
        report['persisted_scenarios']=len(svc.memory.scenarios());report['persisted_runs']=len(svc.memory.runs())
        if args.history.is_file():
            report['reconciliation']=reconcile(args.history)
            with sqlite3.connect(args.history.resolve().as_uri()+'?mode=ro',uri=True) as c:
                data={rid:json.loads(payload) for rid,payload in c.execute('SELECT id,payload FROM local_runs')}
            regressions=[]
            for change in report['reconciliation']['changes']:
                if change['old_verdict']=='INVALID_SCENARIO' and change['new_verdict']=='FAIL':
                    record=data[change['run_id']]
                    verdict=evaluate(record['metrics'])
                    regressions.append({'run_id':change['run_id'],'collision':record['metrics'].get('collision'),
                                        'new_verdict':verdict['status'],
                                        'evidence':'evaluator regression on previously recorded real metrics, not a new live run'})
            report['historical_collision_regressions']=regressions
        report['artifact_checks']={}
        sf=args.root/'scenarios'/row['id']
        for name in ('prompt.txt','scenario_spec.json','world_context.json','feasibility.json',
                     'validation.json','planner_trace.json','intent_trace.json','intent_transformations.json','scenario.xosc'):
            report['artifact_checks'][str(sf/name)]=(sf/name).is_file()
        for run in report['runs']:
            rf=Path(run['artifact_dir'])
            for name in ('telemetry.csv','metrics_summary.json','execution.json','evaluation.json','scenario.xosc'):
                report['artifact_checks'][str(rf/name)]=(rf/name).is_file()
        report['llm_trace_sha256']=hashlib.sha256((sf/'planner_trace.json').read_bytes()).hexdigest()
    except Exception as exc:
        report['error']={'type':type(exc).__name__,'message':str(exc)}
        print('ERROR',type(exc).__name__,str(exc),flush=True)
    finally:
        (args.root/'verification_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        rag.client.close()


if __name__=='__main__':main()
