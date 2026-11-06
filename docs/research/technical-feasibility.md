# RAV-03 Technical Feasibility

## Current repository state

### Implemented

- FastAPI application with `/health`, `/api/v1/status` and `/api/v1/chat`.
- Compilable LangGraph skeleton with `analyze` and `respond` nodes.
- Pydantic settings and simple chat request/response models.
- A static browser UI prototype covering source, scenario drafting, validation messaging, mock runs, review, library and evaluation.
- Product Brief, PRD, UI flow, Gate 1 artifacts, project-management workbooks and AI-log hooks.
- Minimal tests for the template agent/API; CI/Docker scaffolding exists.

### Mocked or placeholder

- Agent nodes only echo text; `get_llm()` is not connected to the graph.
- Search tool returns a formatted string; no knowledge base exists.
- UI data, costs, run state, PASS/FAIL and CARLA timeline are explicitly synthetic.
- `ARCHITECTURE.md` remains a generic template with unchosen database/vector store.
- `eval/results/report.md`, journal/worklog sections and several project workbook fields are templates or incomplete.

### Missing

- Canonical scenario schema and versioning.
- Deterministic validators and map/spawn feasibility checks.
- CARLA and ScenarioRunner dependency, adapter, worker and artifact capture.
- SUT/agent baseline and precise oracle.
- Search engine, campaign controller and boundary estimator.
- Persistence, migrations, authentication/authorization and queueing.
- OpenSCENARIO export/round-trip tests and declared support subset.
- Real dataset ingestion or calibrated Vietnam profile.
- End-to-end tests and measured evaluation evidence.

### Architectural decisions already implied

- Python/FastAPI backend and Pydantic contracts.
- LangGraph/LLM as an orchestration candidate, though it is unnecessary for deterministic simulation stages.
- Human review, immutable run IDs, separate infrastructure failure state, source rights/provenance and replay are explicitly present in PRD/UI.
- MVP scope in existing docs already leans toward one map, one SUT and one motorcycle cut-in family.

### Technical debt

- Repository identity still says “AI20K Agent” in runtime metadata.
- Requirements use broad lower bounds rather than a lockfile.
- The local `.venv` is healthy and uses Python 3.11.9. The complete suite passes (`5 passed in 0.10s`) when executed outside the restricted audit sandbox; the initial launcher error was a sandbox permission issue because the base interpreter resides under the user's `AppData` directory.
- UI and backend are disconnected and use different domain models.
- README mixes product documentation with a long course-template guide.
- CARLA 0.9.15 is displayed in UI but not installed, pinned or verified.
- OpenSCENARIO support is claimed in product direction but not represented in code or tests.
- Existing tests validate echo behavior rather than Scenario Forge behavior.

### Reuse assessment

| Component | Reuse | Reason |
|---|---|---|
| FastAPI entry/config | High | Adequate shell for APIs and health checks |
| Pydantic model module | High structure, replace content | Correct place for canonical contracts |
| LangGraph skeleton | Low initially | Adds little to deterministic pipeline; retain only for reviewed NL interaction |
| LLM service | Medium | Can support structured draft generation after schema exists |
| Static UI | Medium for product learning | Useful flow/design reference; data/runtime logic must be replaced |
| PRD/UI flow | Medium/high | Strong traceability/review concepts; scope is broader than first technical slice |
| Docker/CI | Medium | General scaffold; CARLA requires separate runtime/worker strategy |
| Existing tests | Low | Patterns reusable, assertions not domain-relevant |

### Maturity

**Verdict: Prototype (product/UI prototype), not a functional or research prototype.** The repo demonstrates the intended workflow and contains runnable template endpoints, but it has no real scenario generation, simulation, SUT evaluation, search or research result. “Idea” understates the product artifacts; “functional prototype” would overstate the integration.

## Failure-boundary definition

Let a scenario be `x ∈ X`, an oracle be `f(x) ∈ {PASS, FAIL, INVALID, INFRA_ERROR}`, and a continuous safety robustness score be `r(x)` where positive is safe, zero is the decision threshold, and negative violates the oracle.

The ideal boundary is `B = {x ∈ X | r(x)=0}`. With a stochastic simulator/SUT and finite runs, RAV-03 can only claim an **observed transition bracket** along a declared search path or slice. For one scalar `g` with fixed context `c`, report `[g_fail, g_pass]`, bracket width, repetitions and run configuration—not an exact universal boundary.

This distinction prevents false precision such as “failure boundary = 5.85 m” after a single PASS and FAIL.

## Search method decision

| Method | Strength | Weakness | MVP decision |
|---|---|---|---|
| Grid search | Reproducible, coverage visible | Exponential growth | Use coarse 1D/2D seed grid only |
| Random / Latin hypercube | Strong baseline, easy | Weak local precision | Required comparison baseline |
| Binary search | Very efficient for monotonic 1D threshold | Invalid if outcome non-monotonic/noisy | Use after coarse monotonicity check and bracket found |
| Bayesian optimization | Sample-efficient for expensive continuous objective | More implementation/diagnostic complexity; sensitive to mixed/discontinuous space | P1 after stable oracle |
| Evolutionary / CMA-ES | Handles non-convex spaces | More runs, gives critical points rather than calibrated boundary | P2, not MVP |
| Falsification | Directly optimizes temporal-logic robustness | Requires precise formal property and signal interface | P1/P2 research track |
| Active learning boundary sampling | Targets classifier uncertainty | Needs enough labeled runs and calibration | P2 |
| Reinforcement learning | Sequential adversary behavior | Compute/data hungry, hard to debug | Do not build |

**RECOMMENDATION.** Use a two-stage method:

1. Constraint-aware coarse sampling or Latin hypercube within 2–3 dimensions to find valid PASS/FAIL neighborhoods.
2. Bracketed bisection on one selected parameter while holding the rest fixed, with 3 repeated runs near the transition if nondeterminism is detected.

The method is intentionally simple. Its contribution is trustworthy orchestration and evidence, not algorithm novelty.

Search-based and fuzzing approaches are established in the literature; DriveFuzz uses feedback-guided mutation, AV-Fuzzer uses a genetic algorithm, and Drivora includes random, GA, behavior-coverage and surrogate-assisted methods. [DriveFuzz paper](https://seulbae-security.github.io/pubs/drivefuzz-ccs22.pdf) · [AV-Fuzzer](https://github.com/cclinus/AV-Fuzzer) · [Drivora](https://github.com/MingfeiCheng/Drivora)

## Proposed component feasibility

| Component | Purpose | Input | Output | Difficulty | Dependency | LLM? |
|---|---|---|---|---|---|---|
| Intent parser | Draft structured intent | Vietnamese/English text | Candidate canonical JSON + ambiguities | Medium | Structured-output LLM | Optional/yes |
| Canonical schema | Stable simulator-neutral contract | Fields/version | Validated data object | Medium | Pydantic/JSON Schema | No |
| Rule validator | Units, ranges, dependencies, allowed actors | Canonical JSON | errors/warnings | Medium | Deterministic rules | No |
| Map binder | Select supported road segment/spawn points | scenario + map inventory | bound scenario | Medium/high | CARLA map API | No |
| OpenSCENARIO exporter | Interchange artifact for supported subset | bound scenario | `.xosc` + support report | Medium | ASAM schema, ScenarioRunner | No |
| Runner adapter | Execute and monitor | concrete scenario + SUT config | normalized run result | High | CARLA/ScenarioRunner | No |
| Oracle | Decide PASS/FAIL/invalid/infra | time-series signals | outcome + robustness | Medium | collision, min distance, TTC | No |
| Search controller | Select next samples | logical space + results + budget | proposals + bracket | Medium | NumPy/SciPy optional | No |
| Evidence store | Reproduce and audit | manifests/artifacts | immutable bundle/hash | Medium | filesystem/SQLite | No |
| Explanation | Human-readable result | deterministic evidence | summary/limitations | Low | templates; LLM optional | Optional |

## Oracle design

Initial oracle should produce both a categorical outcome and continuous robustness:

- `collision`: FAIL if collision sensor fires.
- `min_distance_margin = min_distance - d_min`.
- `ttc_margin = min_valid_ttc - ttc_min`, only when closing speed is positive and geometry is meaningful.
- `route_completion`, `timeout`, `offroad`, `red_light` as separate signals.
- `INFRA_ERROR` must never be collapsed into FAIL.

For an AEB/cut-in MVP, choose one primary property, for example collision avoidance with a minimum-distance guard. Do not combine many metrics into an opaque score until weights are justified.

## Standards strategy

- Canonical internal JSON is the source of truth for the MVP.
- Export an explicitly documented **OpenSCENARIO 1.x subset**, because ScenarioRunner's feature matrix is partial.
- Use OpenDRIVE only for map reference; do not build a road editor.
- Record CARLA/ScenarioRunner versions together. ScenarioRunner states its release must match CARLA. [ScenarioRunner](https://github.com/carla-simulator/scenario_runner)
- Treat OpenSCENARIO 2.x as research/P2; current CARLA execution support is evolving. [ASAM OpenSCENARIO 2.x](https://openscenario.asam.net/ASAM_OpenSCENARIO_DSL/current_dsl_v2.x/introduction.html)

## Technical risks and mitigations

| Risk | Consequence | Mitigation |
|---|---|---|
| Nondeterministic CARLA/SUT | False boundary precision | fixed timestep/seed, repeated transition runs, report empirical probability |
| Non-monotonic response | Binary search returns misleading threshold | coarse scan first; only bisect verified local bracket |
| Invalid actor spawn/route | Low execution rate | map-specific feasibility validator and known spawn catalog |
| Partial OpenSCENARIO support | Export passes schema but fails runner | executor-specific compatibility tests and support manifest |
| No real SUT | Boundary reflects CARLA agent quirks only | name baseline precisely; never generalize to production ADAS |
| Compute budget | Too few runs | headless/no-rendering mode, 1D slice, early stop, cache exact configs |
| Unrealistic Vietnam profile | Misleading localization claim | placeholder labels and measured-data gate |

## Verification plan

1. Unit-test schema/rules and parameter-unit conversions.
2. Golden-file test JSON → OpenSCENARIO subset.
3. esmini syntax/playback smoke test where compatible.
4. CARLA/ScenarioRunner single known-good run.
5. Three identical replay runs; establish tolerated variance.
6. Seeded synthetic oracle function to test search correctness without CARLA.
7. One real cut-in bracket experiment and one no-boundary case.
8. Compare search budget against random sampling under identical bounds.
