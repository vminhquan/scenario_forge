"""Bounded local HTTP smoke comparison: random vs cumulative LLM, same CARLA budget."""
from __future__ import annotations

import argparse
import json
import time
from urllib.parse import urlencode
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(base: str, path: str, payload=None):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    req = Request(base + path, data=data,
                  headers={'Content-Type': 'application/json'},
                  method='GET' if data is None else 'POST')
    try:
        with urlopen(req, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f'HTTP {exc.code} for {path}: {exc.read().decode("utf-8")[:800]}') from exc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base-url', default='http://127.0.0.1:8000/api/v1/local')
    parser.add_argument('--budget', type=int, default=2)
    parser.add_argument('--random-seed', type=int, default=13)
    parser.add_argument('--existing-random-id', help='Reuse a completed matching random campaign')
    parser.add_argument('--llm-only', action='store_true', help='Run only the cumulative LLM arm')
    parser.add_argument('--source-campaign-id', help='Reuse the selected ODD/ranges from a prior campaign')
    parser.add_argument('--timeout', type=int, default=600)
    args = parser.parse_args()
    if not 2 <= args.budget <= 20:
        parser.error('Smoke comparison budget must be 2–20')
    shared = {
        'test_objective': 'Motorcycle cut-in at an urban junction; find valid collisions across clear and rain.',
        'created_by': 'comparison_smoke', 'target_critical_scenarios': 1,
        'simulation_budget': args.budget, 'candidate_generation_limit': 100,
        'odd_scope': {'weather': ['clear', 'rain'], 'road_surface': 'weather_dependent',
                      'road_context': 'junction'},
        'search_space': {
            'ego_speed_kmh': {'minimum': 30, 'maximum': 40},
            'actor_speed_kmh': {'minimum': 20, 'maximum': 30},
            'initial_gap_m': {'minimum': 15, 'maximum': 30},
            'trigger_distance_m': {'minimum': 8, 'maximum': 16},
            'cut_in_side': 'left'},
        'map_policy': {'mode': 'explicit', 'map_name': 'Town10HD_Opt'},
        'seed_planner_mode': 'none', 'random_seed': args.random_seed,
    }
    if args.source_campaign_id:
        previous = request(args.base_url, f'/campaigns/{args.source_campaign_id}')['spec']
        for key in ('test_objective', 'odd_scope', 'search_space', 'search_mode',
                    'map_policy', 'random_seed'):
            shared[key] = previous[key]
        shared['target_critical_scenarios'] = min(previous['target_critical_scenarios'], args.budget)
    ids = {'random': args.existing_random_id} if args.existing_random_id else {}
    strategies = ('llm_feedback',) if args.llm_only or args.existing_random_id else ('random', 'llm_feedback')
    for strategy in strategies:
        payload = {**shared, 'name': f'No-RAG {strategy} smoke seed {args.random_seed}',
                   'selection_strategy': strategy}
        campaign = request(args.base_url, '/campaigns', payload)
        cid = campaign['id']
        ids[strategy] = cid
        print(f'{strategy}: campaign_id={cid}', flush=True)
        validation = request(args.base_url, f'/campaigns/{cid}/validate', {})
        if not validation['valid']:
            raise RuntimeError(f'{strategy} validation failed: {validation["errors"]}')
        job = request(args.base_url, f'/campaigns/{cid}/run', {})
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            state = request(args.base_url, f'/jobs/{job["job_id"]}')
            if state['status'] in ('COMPLETED', 'SYSTEM_ERROR'):
                break
            time.sleep(2)
        else:
            raise TimeoutError(f'{strategy} still running after {args.timeout}s; use dashboard to inspect')
        report = request(args.base_url, f'/campaigns/{cid}')
        print(f'{strategy}: status={report["status"]} runs={report["counters"]["carla_runs"]} '
              f'confirmed_collisions={report["counters"]["critical_count"]}', flush=True)
        if report['status'] == 'SYSTEM_ERROR':
            print(f'{strategy}: error_code={report.get("error_code", "unknown")}', flush=True)
            break
    if len(ids) == 2 and not args.llm_only:
        query = urlencode({'random_id': ids['random'], 'llm_id': ids['llm_feedback']})
        result = request(args.base_url, '/campaigns/compare?' + query)
        print(json.dumps(result, indent=2, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
