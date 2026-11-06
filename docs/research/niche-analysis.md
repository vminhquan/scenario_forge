# RAV-03 Niche Analysis

## Scoring method

Scores are 1–5. For **compute requirements** and **time required**, 5 means favorable: low compute and short delivery time. Totals are directional, not statistically validated. They force explicit trade-offs against the repository's present maturity.

| Niche | Pain | Industry | Novelty | Diff. | MVP | Data | CARLA | Quant. | Demo | Compute | Time | Commercial | VN edge | Research | Total /70 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A NL → standards-compatible logical scenario | 3 | 4 | 2 | 2 | 4 | 4 | 4 | 4 | 4 | 5 | 4 | 3 | 2 | 3 | 48 |
| B Failure-boundary discovery | 5 | 5 | 4 | 4 | 4 | 4 | 5 | 5 | 5 | 4 | 4 | 4 | 3 | 5 | **61** |
| C Vietnam motorcycle traffic profile | 4 | 4 | 4 | 4 | 3 | 2 | 4 | 4 | 5 | 4 | 3 | 4 | 5 | 5 | 55 |
| D Real trajectory → CARLA reproduction | 5 | 5 | 4 | 4 | 2 | 3 | 3 | 4 | 5 | 2 | 2 | 5 | 4 | 5 | 53 |
| E Near-miss → parameterized scenario → search | 5 | 5 | 5 | 5 | 2 | 3 | 4 | 5 | 5 | 2 | 2 | 5 | 4 | 5 | 57 |
| F Regression scenario library | 5 | 5 | 2 | 3 | 4 | 5 | 5 | 5 | 3 | 4 | 4 | 5 | 2 | 3 | 55 |
| G Minimum perturbation causing failure | 5 | 5 | 4 | 5 | 4 | 4 | 5 | 5 | 5 | 4 | 4 | 5 | 3 | 5 | **63** |
| H ODD coverage gaps | 5 | 5 | 3 | 3 | 2 | 2 | 3 | 4 | 3 | 2 | 2 | 5 | 3 | 4 | 46 |
| I Safety-critical explanation | 3 | 4 | 2 | 2 | 4 | 4 | 4 | 3 | 4 | 5 | 4 | 3 | 2 | 3 | 47 |
| J Accident video → simulation | 5 | 5 | 5 | 5 | 1 | 2 | 3 | 4 | 5 | 1 | 1 | 5 | 4 | 5 | 51 |
| K Reproducibility/provenance wrapper for CARLA runs | 4 | 5 | 2 | 3 | 5 | 5 | 5 | 5 | 3 | 4 | 5 | 4 | 2 | 3 | 55 |

## Trade-offs and moat tests

### A Natural language to logical scenario

- **Trade-off:** fast demo and useful UI, but crowded by ChatScene, Chat2Scenic and vendor AI authoring.
- **Copy risk:** high. Prompting plus a JSON schema is easy to reproduce.
- **Possible moat:** a growing corpus of reviewed Vietnamese intents, deterministic repairs, and measured correction data. That corpus does not exist yet.

### B Failure-boundary discovery

- **Trade-off:** requires a stable oracle and deterministic simulator loop; gives much stronger engineering evidence than one-shot generation.
- **Copy risk:** algorithms are public.
- **Possible moat:** accumulated boundary cases tied to SUT versions, simulator configuration, reviewer decisions and local traffic priors. The moat is data/workflow, not binary search.

### C Vietnam motorcycle profile

- **Trade-off:** strong narrative and regional relevance, weak if based on invented distributions. PHENIKAA is rich perception data but not automatically a behavior-distribution source. UIT-ADrone is anomaly video at three roundabouts, not a ready logical-scenario parameter table.
- **Copy risk:** medium; public datasets are available to everyone.
- **Possible moat:** validated extraction methodology, local partnerships, curated interaction labels and legal provenance.

### D/E Real-world or near-miss mining

- **Trade-off:** strategically attractive and commercially meaningful but needs tracking, map alignment, actor intent inference, calibration and data rights.
- **Copy risk:** medium/high for a prototype, lower once a proprietary reviewed corpus exists.
- **Possible moat:** labeled local near-miss corpus plus accurate map/trajectory reconstruction. Not achievable in two weeks.

### F Regression library

- **Trade-off:** immediately useful once there are real scenarios, but unconvincing before a stable runner and SUT exist.
- **Copy risk:** high for CRUD; lower for robust replay and diagnosis across SUT versions.
- **Possible moat:** historical evidence and integration into team CI.

### G Minimum failure-inducing perturbation

- **Trade-off:** strongest product story and measurable output. It is a constrained version of boundary discovery, avoiding an unsupported claim that the whole high-dimensional boundary has been mapped.
- **Copy risk:** algorithm is easy; trustworthy execution is not.
- **Possible moat:** reproducible boundary evidence, realistic constraints, review history and SUT regression trends.

### H Coverage analysis

- **Trade-off:** high industry value, but meaningful coverage requires an ODD taxonomy, distributions, requirement links and sufficient run volume. Too large for current repo.
- **Copy risk:** medium.
- **Possible moat:** proprietary ODD/field distributions and requirement traceability; neither exists now.

### I Explanations

- **Trade-off:** improves usability but should summarize deterministic evidence, not determine safety.
- **Copy risk:** very high.
- **Moat:** none by itself.

### J Video to simulation

- **Trade-off:** excellent demo, worst near-term feasibility. Monocular scale, map recovery, occlusion and behavior reconstruction can silently create false fidelity.
- **Copy risk:** medium.
- **Possible moat:** local video rights and reconstruction benchmark, both absent.

### K Reproducibility wrapper

- **Trade-off:** valuable infrastructure but less visually exciting.
- **Copy risk:** high unless deeply integrated.
- **Possible moat:** accumulated results and organization workflow.

## Three recommended wedges

### 1. Recommended: minimum perturbation to failure for motorcycle cut-in AEB

**Problem.** ADAS test engineers can produce a failing scenario but cannot quickly state how close the system is to the PASS/FAIL transition or whether a software update moved it.

**Existing workflow.** Manually edit speed/gap/weather, rerun, and compare logs; or use broad proprietary parameter-sweep platforms.

**Pain.** Manual sweeps waste simulations, hide configuration drift, and produce a crash without a nearby passing control.

**Product.** Given one validated logical cut-in scenario and one chosen search axis, find the closest observed PASS/FAIL bracket within a run budget and emit a replayable evidence bundle.

**Input.** Reviewed scenario intent or canonical JSON; declared parameter ranges/constraints; map; SUT; deterministic oracle; budget.

**Output.** Two neighboring concrete scenarios, bracket width, run trace, metrics, artifacts, configuration hashes, and an honest confidence/limitations statement.

**Architecture.** Optional LLM parser → canonical schema → deterministic validator/concretizer → ScenarioRunner adapter → oracle → coarse sampling + bracketed bisection → report.

**Why AI / LLM.** An LLM helps map ambiguous human intent to a draft and explain results. It must not validate geometry, choose safety limits, execute code, or decide PASS/FAIL.

**Differentiator.** The result is not “a scenario”; it is a small, reproducible engineering experiment showing where observed behavior changes.

**Vietnam advantage.** A motorcycle cut-in family is locally credible. Initial ranges must be labeled engineering placeholders until measured from a suitable trajectory dataset.

**MVP.** One CARLA town, one cut-in template, one baseline agent/AEB-like controller, 2–3 searchable continuous parameters, collision/min-distance/TTC oracle, 12–20 runs per experiment.

**Evaluation.** Valid run rate, repeatability, bracket width, simulations to bracket, discovery rate versus random, false boundary rate under replay, human correction rate.

**Demo.** Enter intent; approve parsed ranges; run six coarse samples; zoom into the sign-changing interval; show PASS at 5.9 m and FAIL at 5.8 m; replay both and compare a new SUT version.

### 2. Data-calibrated motorcycle interaction template pack

**Problem.** Generic scenario libraries underrepresent dense, heterogeneous motorcycle interactions.

**Product.** A small library of reviewed motorcycle cut-in/filtering/unprotected-intersection logical templates whose parameter priors are derived from documented public trajectory datasets.

**MVP.** Start with pNEUMA, SinD or hetroD samples for methodology; add Vietnam data only where licenses and trajectories support measurement. Do not market Taiwan/China/Greece distributions as Vietnam distributions.

**Evaluation.** extraction reproducibility, proportion of generated samples satisfying constraints, distribution distance to source, reviewer plausibility, CARLA execution rate.

**Moat.** Weak until the team acquires and reviews Vietnam trajectories; becomes meaningful through partnerships and versioned local measurements.

### 3. CARLA scenario evidence and regression pack

**Problem.** Open-source CARLA experiments often cannot be replayed because map, seed, timestep, SUT, oracle and artifacts are not consistently captured.

**Product.** A thin, standards-aware runner wrapper and scenario library that records immutable run manifests and compares results across SUT versions.

**MVP.** Import canonical JSON/OpenSCENARIO subset, execute, collect metrics, generate manifest/hash, replay, compare.

**Evaluation.** replay success rate, metric tolerance, missing-artifact rate, regression detection precision on seeded faults.

**Moat.** Mostly workflow/data; limited algorithmic moat. It is best built as the foundation for wedge 1, not as the headline product.

## Final niche decision

**RECOMMENDATION.** Combine G + B + K: build a reproducible, budget-aware failure-threshold finder for one motorcycle cut-in family. Treat NL input and a Vietnam profile as supporting modules, not the core claim.
