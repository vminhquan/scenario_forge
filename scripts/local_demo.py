"""Local demo CLI. All benchmark results come from real CARLA runs."""
from __future__ import annotations
import argparse
import json
import logging
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.services.carla_service import CarlaService
from src.services.local_demo import LocalDemoService
from src.services.active_testing import failure_boundaries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['health','sync','demo','compare'])
    parser.add_argument('--root',type=Path,default=Path('output/local_demo'))
    parser.add_argument('--budget',type=int,default=5)
    parser.add_argument('--seed',type=int,default=17)
    parser.add_argument('--prompt',default='Create a motorcycle cut-in scenario at an intersection in wet weather.')
    parser.add_argument('--family',choices=['motorcycle_cut_in','sudden_braking','pedestrian_crossing'],default='motorcycle_cut_in')
    parser.add_argument('--reviewer',help='Explicit demo reviewer identity; approves sandbox seed and finite campaign scope')
    parser.add_argument('--creator',default='local_demo_creator')
    args=parser.parse_args()
    logging.basicConfig(level=logging.INFO,format='%(message)s')
    from dotenv import load_dotenv
    load_dotenv()
    if args.command=='health':
        result=CarlaService().health_check();print(json.dumps(result,indent=2));return 0 if result['ok'] else 1
    svc=LocalDemoService(args.root)
    if args.command=='sync':
        result=svc.sync();print(json.dumps({'health':result['health'],'map_hash':result['static']['opendrive_hash'],
                  'spawn_points':len(result['static']['spawn_points']),'waypoints':len(result['static']['waypoints']),
                  'blueprints':len(result['static']['blueprints'])},indent=2));return 0
    if not args.reviewer or args.reviewer==args.creator:
        parser.error('Provide --reviewer distinct from --creator to approve the sandbox demo scope')
    if not 1<=args.budget<=50:parser.error('Budget must be between 1 and 50 runs per strategy')
    row=svc.generate(args.prompt,creator=args.creator,family=args.family)
    if not row['validation']['valid']:
        print(json.dumps(row['validation'],indent=2));return 1
    svc.memory.review(row['id'],args.reviewer)
    baseline=svc.execute(row['id'])
    if baseline['status']=='SYSTEM_ERROR':
        print(json.dumps(baseline,indent=2));return 1
    if args.command=='demo':
        ranked=svc.next_candidates(row['id'],seed=args.seed)
        report={'seed':row['id'],'run':baseline,'next_candidates':ranked[:3],
                'boundary':failure_boundaries(row['payload'],svc.memory.runs()),'coverage':svc.memory.coverage()}
    else:
        arms={}
        for strategy in ('active','random'):
            campaign=svc.create_campaign(row['id'],budget=args.budget,strategy=strategy,
                creator=args.creator,reviewer=args.reviewer,seed=args.seed)
            arm=svc.run_campaign(campaign['id'])
            arms[strategy]=arm
            if arm['status']=='SYSTEM_ERROR':break
        report={'budget_per_strategy':args.budget,'seed_scenario_id':row['id'],'common_seed_run_id':baseline['run_id'],
                'random_seed':args.seed,'arms':arms,
                'comparison_note':'Same seed observations, candidate-generator rules, SUT and run budget; arms keep independent histories. No superiority is assumed.'}
    path=args.root/('comparison.json' if args.command=='compare' else 'demo_report.json')
    path.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print('REPORT',path.resolve())
    if args.command=='compare':
        print(json.dumps({s:{'status':a['status'],'runs':len(a['runs']),'coverage':a.get('coverage')} for s,a in arms.items()},indent=2))
    else:print(json.dumps(baseline['evaluation'],indent=2))
    return 0


if __name__=='__main__':sys.exit(main())
