"""Finite Phase1.5 reference evaluation; hypotheses frozen before observation.

Live cut-in parameter references reuse the reviewed Phase1 LLM intent, not new
LLM generation. Synthetic references explicitly test taxonomy, not physics.
"""
import argparse
import copy
import json
from pathlib import Path
import statistics
from collections import Counter

from src.services.active_testing import LocalScenarioSpec
from src.services.local_demo import LocalDemoService
from src.services.evaluation_contract import evaluate
from src.services.rag import ScenarioRAG
from scripts.reconcile_local_verdicts import reconcile


def references():
    live=[('very_safe_30',30,30,35,'PASS',False,'time'),
          ('safe_24',24,30,35,'PASS',False,'time'),
          ('safe_20',20,30,35,'PASS',False,'time'),
          ('borderline_20',20,35,30,'PASS',None,'time'),
          ('near_14',14,35,30,'FAIL',True,'time'),
          ('collision_16',16,35,25,'FAIL',False,'distance'),
          ('close_12',12,35,25,'FAIL',None,'time'),
          ('close_10',10,35,25,'FAIL',None,'time')]
    cases=[dict(case_id=cid,kind='live',scenario_family='motorcycle_cut_in',
                conditions=dict(initial_gap_m=gap,ego_speed_kmh=ego,actor_speed_kmh=npc,
                                weather='rain',trigger_policy=policy,trigger_distance_m=12),
                expected_interpretation=dict(expected_verdict=verdict,expected_near_miss=near,
                                             valid_test_exposure=True,collision=True if cid=='collision_16' else False if 'safe' in cid or cid.startswith('borderline') else None),
                expectation_basis='prior Phase1 collision reproducible reference' if cid=='collision_16' else 'predeclared engineering hypothesis, not ground truth',
                metric_expectations={'min_ttc_proxy':{'relation':'>','value':2}} if cid.startswith('very_safe') else {},
                repeats=3 if cid in ('very_safe_30','borderline_20','collision_16') else 1)
           for cid,gap,ego,npc,verdict,near,policy in live]
    cases.append(dict(case_id='invalid_spacing_5',kind='live_setup',conditions={'initial_gap_m':5},
                      expected_interpretation={'expected_verdict':'INVALID_SCENARIO'},expectation_basis='minimum feasibility spacing8m',repeats=1))
    fixture=[('fixture_safe','PASS',False,{}),('fixture_near','PASS',True,{'min_ttc_s':1.5}),
             ('fixture_critical','FAIL',True,{'min_ttc_s':.8}),
             ('fixture_collision_incomplete','FAIL',False,{'collision':True,'scenario_valid':False}),
             ('fixture_invalid','INVALID_SCENARIO',False,{'valid_test_exposure':False}),
             ('fixture_rpc_error','SYSTEM_ERROR',False,{'injected_error':'controlled RPC fixture'}),
             ('fixture_corrupt_metric','SYSTEM_ERROR',False,{'corrupt_metric':True})]
    cases.extend(dict(case_id=cid,kind='synthetic_evaluator',conditions=changes,
                      expected_interpretation={'expected_verdict':verdict,'expected_near_miss':near},
                      expectation_basis='deterministic taxonomy reference, no live physics',repeats=1)
                 for cid,verdict,near,changes in fixture)
    return cases


def synthetic(case):
    m={'status':'COMPLETED','trigger_fired':True,'valid_test_exposure':True,'scenario_valid':True,
       'collision':False,'min_ttc_s':4,'min_distance_m':10,'max_sustained_deceleration_mps2':1,
       'evidence_kind':'synthetic_test'}
    changes=case['conditions'];m.update({k:v for k,v in changes.items() if k not in ('injected_error','corrupt_metric')})
    if changes.get('corrupt_metric'):m['min_ttc_s']=float('nan')
    e=evaluate(m,error=changes.get('injected_error'))
    # Preserve nonfinite value explicitly in JSON; never silently fabricate numeric data.
    if changes.get('corrupt_metric'):m['min_ttc_s']='NaN injected synthetic'
    return dict(metrics=m,evaluation=e,status=e['status'],evidence='synthetic_evaluator')


def compare(case,run):
    expected=case['expected_interpretation'];m=run.get('metrics') or {};e=run.get('evaluation',{})
    actual=run['status'];issues=[]
    if actual!=expected['expected_verdict']:issues.append('verdict')
    for field,observed in (('expected_near_miss',e.get('near_miss')),('collision',m.get('collision')),('valid_test_exposure',m.get('valid_test_exposure'))):
        if expected.get(field) is not None and expected[field]!=observed:issues.append(field)
    for metric,relation in case.get('metric_expectations',{}).items():
        value=m.get(metric,m.get('min_ttc_s') if metric=='min_ttc_proxy' else None)
        # Null means no closing sample, not a measured infinite TTC; relation remains inconclusive.
        if value is None:issues.append(metric+' undefined')
        elif relation['relation']=='>' and value<=relation['value']:issues.append(metric)
    inconclusive=actual=='SYSTEM_ERROR' and case['kind']=='live'
    explanation='Reference interpretation matched.'
    if issues:
        if inconclusive:explanation='Execution/measurement issue; no physics conclusion.'
        elif actual=='INVALID_SCENARIO':explanation='Setup/trigger/corridor premise did not reach meaningful exposure; safety hypothesis untested.'
        elif m.get('collision'):explanation='Controller/scenario interaction produced observed collision despite hypothesis; collision sensor governs FAIL, not expected labels.'
        elif m.get('min_distance_m',99)<.5:explanation='Configured projected-gap breach; projected overlap may occur during lateral motion without contact. Not true physical clearance.'
        elif e.get('near_miss'):explanation='Configured radial TTC/sustained-braking warning differs from hypothesis; lateral proxy and controller response require review.'
        else:explanation='Controller speed/gap evolution did not realize the hypothesized risk or near miss; no measured values changed.'
    return dict(expected=expected,observed={'verdict':actual,'collision':m.get('collision'),'near_miss':e.get('near_miss'),
                                           'ttc_proxy':m.get('min_ttc_s'),'gap_proxy':m.get('min_distance_m')},
                interpretation='INCONCLUSIVE' if inconclusive or any('undefined' in i for i in issues) else 'MISMATCH' if issues else 'MATCH',
                differences=issues,explanation=explanation)


def summarize(report):
    rows=report['results'];live=[r for r in rows if r['kind']=='live'];repeats=[]
    for case in report['reference_suite']:
        subset=[r for r in live if r['case_id']==case['case_id']]
        if len(subset)<2:continue
        vals={}
        for key in ('min_ttc_s','min_distance_m','max_deceleration_mps2','max_sustained_deceleration_mps2','duration_s','wall_runtime_s'):
            data=[(r['run'].get('metrics') or {}).get(key) for r in subset];data=[v for v in data if isinstance(v,(int,float))]
            vals[key]={'n':len(data),'min':min(data) if data else None,'max':max(data) if data else None,
                       'mean':statistics.mean(data) if data else None,'population_std':statistics.pstdev(data) if data else None}
        repeats.append(dict(case_id=case['case_id'],runs=len(subset),verdicts=[r['run']['status'] for r in subset],
                            verdict_consistency=max(Counter(r['run']['status'] for r in subset).values())/len(subset),
                            collision_consistency=max(Counter((r['run'].get('metrics') or {}).get('collision') for r in subset).values())/len(subset),variation=vals))
    matrix={name:{other:0 for other in ('PASS','FAIL','INVALID_SCENARIO','SYSTEM_ERROR')} for name in ('PASS','FAIL','INVALID_SCENARIO','SYSTEM_ERROR')}
    # Strict references only. Hypotheses have their own table and no misleading accuracy.
    for r in rows:
        if r['kind']=='synthetic_evaluator' or r['kind']=='live_setup':matrix[r['comparison']['expected']['expected_verdict']][r['run']['status']]+=1
    count=Counter(r['comparison']['interpretation'] for r in rows)
    case_counts=Counter()
    for cid in {r['case_id'] for r in rows}:
        labels={r['comparison']['interpretation'] for r in rows if r['case_id']==cid}
        case_counts['INCONCLUSIVE' if 'INCONCLUSIVE' in labels else 'MISMATCH' if 'MISMATCH' in labels else 'MATCH']+=1
    report.update(repeatability=repeats,strict_reference_confusion_matrix=matrix,
                  hypothesis_accuracy_reported=False,
                  summary=dict(real_cases_executed=len({r['case_id'] for r in live if r['run'].get('run_id')}),live_cases_attempted=len({r['case_id'] for r in live}),live_setup_cases=len([r for r in rows if r['kind']=='live_setup']),
                               real_runs=sum(bool(r['run'].get('run_id')) for r in live),repeat_additional_runs=sum(r['runs']-1 for r in repeats),
                               matches=count['MATCH'],mismatches=count['MISMATCH'],inconclusive=count['INCONCLUSIVE'],
                               case_matches=case_counts['MATCH'],case_mismatches=case_counts['MISMATCH'],case_inconclusive=case_counts['INCONCLUSIVE'],
                               verdict_consistency_rate=statistics.mean(r['verdict_consistency'] for r in repeats) if repeats else None,
                               live_collisions=sum(bool((r['run'].get('metrics') or {}).get('collision')) for r in live),
                               collision_correct=sum(bool((r['run'].get('metrics') or {}).get('collision')) and r['run']['status']=='FAIL' for r in live),
                               invalid_correct=sum(r['comparison']['expected']['expected_verdict']=='INVALID_SCENARIO' and r['run']['status']=='INVALID_SCENARIO' for r in rows),
                               system_correct=sum(r['comparison']['expected']['expected_verdict']=='SYSTEM_ERROR' and r['run']['status']=='SYSTEM_ERROR' for r in rows)))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=Path('output/phase15_reference'))
    p.add_argument('--base-spec',type=Path,default=Path('output/phase1_verified/scenarios/611a369deacc4d3fa92fb391e1496786/scenario_spec.json'))
    p.add_argument('--history',type=Path,default=Path('output/acceptance_30_runs/experience.db'))
    p.add_argument('--synthetic-only',action='store_true')
    p.add_argument('--resume',action='store_true',help='Append unfinished reference cases; preserve existing results and locked expectations')
    args=p.parse_args();args.root.mkdir(parents=True,exist_ok=True)
    if (args.root/'reference_report.json').exists() and not args.resume:p.error('Use a new root or explicit --resume')
    cases=references()
    ep=args.root/'expectations.json'
    if args.resume:
        if json.loads(ep.read_text(encoding='utf-8'))!=cases:p.error('Locked expectations differ; use a new root')
        report=json.loads((args.root/'reference_report.json').read_text(encoding='utf-8'))
        report.setdefault('resume_events',[]).append('Explicit resume after summary crash; prior results preserved')
    else:
        ep.write_text(json.dumps(cases,indent=2),encoding='utf-8')
        report={'reference_suite':cases,'results':[],'scope':'internal metric/evaluator calibration, no engineering certification'}
    def save():
        summarize(report);(args.root/'reference_report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    rag=None
    try:
        svc=None
        if not args.synthetic_only:
            rag=ScenarioRAG(path=args.root/'rag_index',auto_seed=False);svc=LocalDemoService(args.root,rag=rag)
            report['health_before']=svc.carla.health_check()
            if not report['health_before'].get('world_ticking'):raise RuntimeError('CARLA not healthy/ticking')
            svc.sync();base=json.loads(args.base_spec.read_text(encoding='utf-8'))
        for case in cases:
            previous=[r for r in report['results'] if r['case_id']==case['case_id']]
            if len(previous)>=case['repeats'] or any(not r['run'].get('run_id') for r in previous):continue
            if case['kind']=='synthetic_evaluator':runs=[synthetic(case)]
            elif args.synthetic_only:continue
            else:
                import uuid
                data=copy.deepcopy(base);data.update(scenario_id=uuid.uuid4().hex,generation_source='phase15_reference_parameters',
                    coordinates={},world_hash=None,xosc_sha256=None,feasibility={},intent_trace={},intent_transformations=[],
                    prompt='A motorcycle cuts in front of the ego vehicle at an intersection in wet weather.')
                c=case['conditions'];data['ir']['actors'][0]['initial_distance_m']=c['initial_gap_m']
                data['ir']['ego']['initial_speed_kmh']=c.get('ego_speed_kmh',35)
                data['ir']['actors'][0]['initial_speed_kmh']=c.get('actor_speed_kmh',25)
                data['ir']['actors'][0]['trigger_distance_m']=c.get('trigger_distance_m',12)
                data['trigger_policy']=c.get('trigger_policy','time')
                row=svc.prepare(LocalScenarioSpec(**data),creator='phase15_reference_creator')
                if not row['validation']['valid']:
                    runs=[dict(status='INVALID_SCENARIO',scenario_id=row['id'],metrics=None,evaluation={'status':'INVALID_SCENARIO','near_miss':False},validation=row['validation'])]
                else:
                    svc.memory.review(row['id'],'phase15_sandbox_reviewer')
                    runs=[]
                    for repeat in range(case['repeats']):
                        run=svc.execute(row['id']);runs.append(run)
                        report['results'].append(dict(case_id=case['case_id'],kind=case['kind'],repeat=repeat+1,run=run,comparison=compare(case,run)))
                        save();print(case['case_id'],repeat+1,run['status'],flush=True)
                        if run['status']=='SYSTEM_ERROR':break
                    continue
            for i,run in enumerate(runs):
                report['results'].append(dict(case_id=case['case_id'],kind=case['kind'],repeat=i+1,run=run,comparison=compare(case,run)))
                save();print(case['case_id'],run['status'],flush=True)
        if svc:report['health_after']=svc.carla.health_check();report['persisted_runs']=len(svc.memory.runs())
        if args.history.exists():report['historical_reconciliation']=reconcile(args.history)
    except Exception as exc:report['error']={'type':type(exc).__name__,'message':str(exc)};print('ERROR',str(exc),flush=True)
    finally:
        save()
        if rag:rag.client.close()
    print('SUMMARY',json.dumps(report['summary']),flush=True)


if __name__=='__main__':main()
