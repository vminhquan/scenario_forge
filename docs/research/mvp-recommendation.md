# RAV-03 MVP Recommendation

## Product wedge

Build a CARLA-first tool that turns a reviewed motorcycle cut-in logical scenario into a reproducible, budget-limited search for the smallest observed perturbation that changes an AEB-like baseline from PASS to FAIL.

## User and job

The first user is an ADAS/simulation engineer or university autonomy team using CARLA who needs to turn one safety hypothesis into repeatable evidence, not a production homologation claim.

## End-to-end MVP

```text
Vietnamese/English safety intent (optional)
  → reviewed canonical scenario JSON
  → deterministic schema/rule/map validation
  → logical parameter space
  → coarse constrained sampling
  → CARLA ScenarioRunner execution
  → deterministic oracle + robustness
  → local bracketed bisection
  → PASS/FAIL neighbor evidence bundle
  → replay and SUT-version comparison
```

The user can bypass the LLM and provide JSON directly. This makes the safety-critical path testable and prevents the product from becoming an LLM wrapper.

## MVP scope

### P0

- One scenario family: motorcycle cut-in ahead of ego on a supported CARLA road segment.
- One map and one pinned CARLA/ScenarioRunner pair.
- One named SUT baseline, such as CARLA Behavior Agent with a documented braking configuration; do not call it a production AEB.
- Canonical schema with `actors`, `road_context`, `initial_state`, `maneuver`, `environment`, `parameter_space`, `oracle`, `execution` and provenance.
- Deterministic validation and map binding.
- Search on initial longitudinal gap; optional second/third axes are ego speed and cut-in timing.
- Four outcomes: PASS, FAIL, INVALID, INFRA_ERROR.
- Run manifest with seed, fixed delta seconds, map, SUT version/config, oracle version, scenario hash and artifact paths.
- Coarse search plus bisection; random baseline.
- Simple HTML or existing UI integration for configuration, progress and boundary report.

### P1

- Optional structured LLM parser with ambiguity questions and human approval.
- OpenSCENARIO 1.x subset export and compatibility report.
- Repeated runs near transition and empirical failure probability.
- SUT version A/B comparison.
- Small data-derived motorcycle priors with source provenance.

### P2

- 2D boundary heatmap, Bayesian optimization, more scenario families, custom maps, OpenSCENARIO 2.x, batch CI, richer scenario library.

### Explicitly not in MVP

- Raw video-to-CARLA reconstruction.
- Sensor-level perception validation.
- Full Vietnam traffic digital twin.
- General-purpose ODD coverage certification.
- RL adversary, CMA-ES or a learned surrogate.
- Multiple simulators, custom map editor, cloud autoscaling, HIL/VIL.
- Safety certification or claims that the boundary generalizes beyond tested conditions.

## Success metrics

| Metric | Definition | Initial target |
|---|---|---|
| Schema validity | valid canonical objects / parser attempts | ≥90% after at most one human correction on a fixed 20-intent set |
| Execution success | completed runs / valid submitted runs | ≥90% on the pinned fixture set |
| Replay consistency | repeated runs with same categorical result / repeats | 100% for deterministic fixtures; otherwise report probability |
| Search efficiency | runs to obtain a bracket of target width | Beat random median under identical budget |
| Boundary bracket width | `abs(g_pass - g_fail)` | User-selected, e.g. ≤0.25 m; target is an engineering setting, not a universal truth |
| False boundary rate | brackets that fail confirmation replay / brackets found | 0 on demo set |
| Critical discovery | campaigns yielding a confirmed PASS/FAIL bracket | Report with denominator and scenario family |
| OpenSCENARIO execution | exported fixtures accepted and completed by pinned runner / exports | ≥80% for declared subset, then improve |
| Human correction | corrected fields / generated fields or drafts requiring edits | Baseline, then decrease without hiding corrections |
| Artifact completeness | completed runs containing all required manifest/artifact fields | 100% |
| Cost | wall-clock and compute minutes per confirmed bracket | Report raw and median; no unsupported target yet |

Do not use number of generated scenarios, dashboard views or total tokens as primary success metrics.

## Two-week plan

| Day | P0 outcome |
|---:|---|
| 1 | Freeze scenario family, map, SUT, oracle, CARLA/ScenarioRunner versions and success metrics |
| 2 | Define canonical JSON/Pydantic schema, example, negative fixtures and versioning |
| 3 | Implement deterministic validators: units, bounds, dependencies, supported enums |
| 4 | Build map/spawn catalog for one road segment and concrete-scenario compiler |
| 5 | Implement synthetic runner interface and oracle unit tests; unblock frontend/backend integration without CARLA |
| 6 | Bring up pinned CARLA + ScenarioRunner externally; record a known-good manual run |
| 7 | Implement runner adapter, timeout, normalized statuses and artifact manifest |
| 8 | Implement collision/min-distance/TTC extraction and deterministic replay test |
| 9 | Implement coarse sampling + bracketing + bisection; test against synthetic functions |
| 10 | Run first cut-in campaign; diagnose invalid/infra cases |
| 11 | Add random-search baseline and experiment protocol lock |
| 12 | Connect minimal UI: approve config, start campaign, progress, result table |
| 13 | Produce a real evidence bundle and 2–3 minute demo; rerun from manifest |
| 14 | Measure metrics, document limitations, fix only P0 defects |

## Four-week stronger prototype

### Week 1 — contracts and deterministic core

- P0 schema, validation, synthetic runner, fixtures, oracle contract.
- P0 exact environment/version decision record.

### Week 2 — real execution and 1D boundary

- P0 CARLA adapter, artifacts, replay, coarse+bisection search, random baseline, minimal UI.

### Week 3 — trustworthy authoring and interoperability

- P1 structured LLM parser with human approval and an error/correction benchmark.
- P1 OpenSCENARIO 1.x subset exporter plus ScenarioRunner compatibility tests.
- P1 repeated transition runs and confidence reporting.

### Week 4 — local relevance and regression

- P1 derive a clearly non-Vietnam motorcycle prior from a small pNEUMA/hetroD/AMIT sample as a methodology demo.
- P1 add SUT A/B boundary comparison.
- P1 conduct an external engineer walkthrough and record task time/corrections.
- P2 only if all P0 metrics pass: 2D visualization or second scenario template.

## Branch/workstream plan

| Branch | Owner contract | Inputs | Outputs | Can proceed independently when |
|---|---|---|---|---|
| `feature/scenario-contract` | schema, examples, versioning | product scenario definition | Pydantic + JSON Schema + fixtures | Day 1 decisions frozen |
| `feature/rule-validator` | deterministic validation | canonical object + map capabilities | errors/warnings + normalized object | schema v0.1 tagged |
| `feature/runner-protocol` | runner interface and manifest | concrete run request | normalized result + artifacts | result enums agreed |
| `feature/carla-runner` | CARLA/ScenarioRunner adapter | runner request | real normalized run result | pinned environment available |
| `feature/oracle` | metrics and outcome | time-series events | robustness + outcome | signal contract fixed |
| `feature/boundary-search` | sampling policy | space, budget, prior results | next point/bracket/report | synthetic runner available |
| `feature/llm-intent-parser` | optional draft authoring | text + schema | candidate JSON + ambiguities | schema stable; must not block core |
| `feature/openscenario-export` | declared standards subset | canonical/bound scenario | `.xosc` + compatibility report | schema/map binding stable |
| `feature/evidence-ui` | thin workflow | API contracts | approve/run/report/replay screens | runner protocol mocked |
| `feature/data-profile` | measured prior methodology | licensed trajectory subset | distributions + provenance | P0 runner stable; P1 only |
| `feature/evaluation` | experiment harness | runners/search methods | metrics and report | synthetic + real adapters available |

Shared interfaces must be reviewed first: `ScenarioSpec`, `ConcreteScenario`, `RunRequest`, `RunResult`, `OracleResult`, `SearchObservation`, `BoundaryEstimate`, `ArtifactManifest`.

## Two-to-three-minute demo

1. Show one Vietnamese intent: “Xe máy tạt đầu ego khi trời mưa nhẹ.”
2. Show the draft logical scenario and highlight measured vs placeholder ranges; human approves.
3. Validator catches an impossible gap or unsupported parameter; correct it.
4. Start a 12-run budget. Show coarse samples and normalized PASS/FAIL/infra states.
5. Search narrows one gap interval and returns the nearest observed PASS/FAIL pair.
6. Replay both neighbors side by side with exact manifests and min-distance/TTC traces.
7. Switch SUT version/config and show whether the bracket moved. End with limitations: one map, one baseline, one slice, no certification claim.

## Next ten engineering tasks

1. Write and approve the one-page experiment contract: map, SUT, scenario family, oracle, fixed timestep, seed policy.
2. Replace generic chat schemas with versioned Scenario Forge domain contracts.
3. Add 10 positive and 10 negative scenario fixtures.
4. Implement validation and a capabilities manifest for the supported map/runner subset.
5. Define runner/oracle interfaces and build a synthetic deterministic adapter.
6. Repair reproducible Python environment and pin dependencies; separate CARLA worker requirements.
7. Bring up one pinned CARLA/ScenarioRunner known-good run.
8. Capture normalized telemetry and immutable run manifests.
9. Implement coarse sampling, bracket detection and bisection with synthetic tests.
10. Execute and report the first real campaign against a random baseline.
