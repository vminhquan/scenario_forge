# RAV-03 Competitor Landscape

Research date: 2026-09-21. Claims labelled **FACT** come from the linked source. **INFERENCE** is our interpretation. “Not verified” means the public source did not substantiate the capability.

## Industry problem, not feature framing

**FACT.** Scenario-based V&V exists because road testing cannot economically or safely cover the effectively unbounded scenario space. ISO 21448 addresses risk from functional insufficiencies and requires V&V measures across the lifecycle. ASAM OpenSCENARIO separates parameterized/logical scenarios from concrete values and supports deterministic and stochastic parameter distributions. [ISO 21448](https://www.iso.org/standard/77490.html) · [ASAM OpenSCENARIO parameter distributions](https://simulation.pages.asam.net/openscenario/openscenario-antora-gen/ASAM_OpenSCENARIO_XML/current_xml_v1.x/09_reuse_mechanisms/09_03_parameter_distribution.html)

**FACT.** Commercial platforms already provide scenario authoring, parameter variation, large-scale execution, coverage, KPI evaluation, and in some cases mining from real logs. [Foretellix Generate](https://www.foretellix.com/foretify-generate/) · [dSPACE Scenario Generation](https://www.dspace.com/en/inc/home/applicationfields/foo/scenario_generation.cfm) · [Siemens Prescan](https://www.siemens.com/en-us/products/simcenter/autonomous-vehicle-solutions/prescan/) · [AVL SCENIUS](https://www.avl.com/en-hr/testing-solutions/automated-and-connected-mobility-testing/avl-scenius)

**INFERENCE.** RAV-03 cannot credibly compete as a general simulation/V&V platform. A small team can compete on a narrow workflow that makes low-cost open-source testing easier, more reproducible, and more locally relevant.

## Real pain points versus attractive but weak features

| Real pain point | Why it matters | Weak feature substitute |
|---|---|---|
| Translating safety intent into executable, valid constraints | Invalid actor placement, impossible timing, unsupported simulator constructs and ambiguous oracles waste runs | Free-form LLM generation without a validator |
| Scenario-space explosion | A handful of dimensions creates too many combinations; simulator minutes are expensive | Generating many random scenarios |
| Finding informative failures | Collision count alone gives little engineering guidance; teams need reproducible thresholds and nearby PASS controls | A dramatic one-off crash video |
| Coverage and traceability | Results must link intent, parameters, map, SUT, oracle, simulator version, seed and artifacts | A dashboard with aggregate counts only |
| Realism of parameter ranges | Unrealistic distributions create irrelevant tests | Adding “Vietnam mode” without measured data |
| Cross-version regression | Engineers need to know whether a fix moves or removes a failure region | A static scenario library |
| Interoperability | Scenario assets should survive tool changes; CARLA supports only a subset of OpenSCENARIO features | Claiming standards compliance from file export alone |

CARLA ScenarioRunner documents partial OpenSCENARIO support and explicitly marks unsupported elements; version matching between ScenarioRunner and CARLA is required. [ScenarioRunner repository](https://github.com/carla-simulator/scenario_runner) · [OpenSCENARIO support matrix](https://scenario-runner.readthedocs.io/en/latest/openscenario_support/)

## Competitor matrix

Legend: ✓ verified; ◐ partial or adjacent capability; — not found in reviewed public material; NV not verified.

| Competitor | Type | Scenario generation | Natural language | Parameter search | Failure discovery | CARLA | OpenSCENARIO | Scenario management | Real-world mining | VN/SEA traffic | Main strength | Main weakness for our use case |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| Applied Intuition | Commercial | ✓ | NV | ✓ | ✓ | — | NV | ✓ | ✓ | — | Integrated enterprise AV development platform | Public evidence is insufficient for an affordable CARLA-first student workflow; most details are commercial |
| Foretellix Foretify | Commercial | ✓ | ◐ AI-assisted, not verified as free-text authoring | ✓ | ✓ | NV | ✓/M-SDL ecosystem | ✓ | ✓ | — | Coverage-driven generation, log mining, KPI/coverage loop | Broad enterprise platform; motorcycle/Vietnam specialization not public |
| dSPACE SIMPHERA / Scenario Generation | Commercial | ✓ | — | ✓ | ✓ | — | ✓ | ✓ | ✓ | — | Measurement-to-logical/replay scenarios, OpenX support | Proprietary stack and integration cost |
| Siemens Simcenter Prescan + HEEDS | Commercial | ✓ | ◐ AI-assisted creation reported | ✓ adaptive/metaheuristic | ✓ | — | NV | ✓ | ◐ | — | Sensor/physics fidelity and design-space exploration | Heavy toolchain; no verified SEA traffic profile |
| MathWorks Automated Driving Toolbox / RoadRunner | Commercial | ✓ | — | ✓ variants | ◐ via test metrics | — | ✓ export | ✓ | ✓ from sensor/track data | — | Mature modeling, NCAP test suites, MATLAB workflow | License and ecosystem dependency; not focused on boundary evidence |
| Cognata | Commercial | ✓ | — | ✓ | ✓ KPI/pass-fail | — | ✓ | ✓ | NV | — | Cloud-scale scenarios, sensor simulation, validation library | Proprietary; public evidence does not show Vietnam behavior models |
| AVL Scenario Simulator / SCENIUS | Commercial/freemium | ✓ | — | ✓ | ✓ | — | ✓ | ✓ | ◐ | — | Requirement-to-report workflow and parallel execution | Complex enterprise workflow; no verified local traffic priors |
| IPG CarMaker | Commercial | ✓ | — | ✓ | ✓ | — | NV | ✓ | ◐ | — | Vehicle dynamics, sensor/HIL fidelity, automation | Expensive and broader than MVP need |
| Vector CANoe.ADAS / DYNA4 | Commercial | ✓ | — | ✓ | ✓ | — | NV | ✓ | ✓ replay | — | SIL-to-HIL continuity and ECU integration | Not an open CARLA-first workflow |
| CARLA + ScenarioRunner | Open source | ✓ Python/OpenSCENARIO | — | Parameter overwrite, external search needed | Metrics and criteria, external search needed | ✓ | ◐ subset | Basic files/routes | — | — | Accessible simulator and ecosystem | Setup fragility, version coupling, partial standard coverage |
| Scenic | Open source/research | ✓ probabilistic DSL | Via research systems | ✓ sampling; external optimizers possible | ◐ monitors/external oracle | ✓ | — | Code/library based | — | — | Concise probabilistic world/scenario modeling | Does not itself provide product workflow, evidence review or local calibrated priors |
| CommonRoad | Open source/research | ✓/scenario database | — | ◐ | ✓ criticality tooling ecosystem | — | Own XML; conversion tools | ✓ database | ✓ converters | — | Motion-planning benchmarks, maps and criticality tooling | Different execution model; CARLA bridge is additional work |
| esmini | Open source | Playback | — | External | External | — | ✓ XML player | Files | — | — | Lightweight standards smoke-test/reference execution | Not a high-fidelity CARLA search platform |
| AV-Fuzzer / DriveFuzz | Research/open source | Mutation | — | ✓ GA/feedback fuzzing | ✓ violations | ✓ | — | Artifacts/seeds | — | — | Proven automated bug-finding approaches | Older CARLA/ROS stacks, reproducibility/setup burden, not boundary-focused UX |
| ScenarioFuzz / Drivora | Research/open source | ✓ | — | ✓ learned/surrogate and multiple fuzzers | ✓ | ✓ | Drivora reports OpenScenario-style definition | ✓ seeds/results | — | — | Modern comparative infrastructure for search-based testing | Compute-heavy; ScenarioFuzz recommends ≥16 GB VRAM; too broad for initial MVP |
| ChatScene / Chat2Scenic | Research | ✓ | ✓ | ◐ generation/sampling | ◐ safety-critical generation | ✓ | — | ◐ | RAG/knowledge, not log mining | — | Strong NL-to-Scenic evidence | Makes “LLM generates a CARLA scene” non-differentiated |

Sources: [Foretellix](https://www.foretellix.com/foretify-generate/), [dSPACE](https://www.dspace.com/en/inc/home/applicationfields/foo/scenario_generation.cfm), [Siemens](https://www.siemens.com/en-us/products/simcenter/autonomous-vehicle-solutions/prescan/), [MathWorks](https://www.mathworks.com/help/driving/), [Cognata](https://www.cognata.com/large-scale-scenario-generation/), [AVL](https://www.avl.com/en-es/simulation-solutions/simulation-software/avl-scenario-simulator), [Vector](https://www.vector.com/en/business-unit/testing-validation-diagnostics/testing-analysis/adas/), [ScenarioRunner](https://github.com/carla-simulator/scenario_runner), [Scenic](https://scenic-lang.org/), [CommonRoad](https://commonroad.in.tum.de/), [esmini](https://github.com/esmini/esmini), [DriveFuzz](https://github.com/dk-kling/drivefuzz), [ScenarioFuzz](https://github.com/AtongWang/ScenarioFuzz), [Drivora](https://github.com/MingfeiCheng/Drivora), [ChatScene](https://openaccess.thecvf.com/content/CVPR2024/papers/Zhang_ChatScene_Knowledge-Enabled_Safety-Critical_Scenario_Generation_for_Autonomous_Vehicles_CVPR_2024_paper.pdf), [Chat2Scenic](https://github.com/TUM-AVS/Chat2scenic).

## Competitive implications

1. **FACT:** Parameter variation, coverage, scenario management and log mining are already sold by multiple vendors.
2. **FACT:** Natural-language scenario generation has recent research implementations that target Scenic and CARLA.
3. **INFERENCE:** Standards export is table stakes, not a moat. “OpenSCENARIO compatible” must be measured against a declared subset and executor.
4. **INFERENCE:** Vietnam traffic alone is not a moat; PHENIKAA is perception-heavy, while public trajectory data suitable for behavior distributions is limited.
5. **RECOMMENDATION:** Differentiate on evidence-efficient, human-reviewable boundary discovery for a narrow motorcycle interaction family, backed by replayable PASS/FAIL neighbor pairs and data provenance.

## Additional systems worth tracking

- TSC2CARLA and OSC2Runner for abstract/OSC-to-CARLA execution. [TSC2CARLA](https://elib.dlr.de/211153/1/1-s2.0-S0167642324001795-main.pdf) · [OSC2Runner](https://arxiv.org/abs/2606.26533)
- ASAM OpenSCENARIO 2.x maturity and CARLA support gaps. [ASAM DSL](https://openscenario.asam.net/ASAM_OpenSCENARIO_DSL/current_dsl_v2.x/introduction.html)
- Search-based testing surveys and unified benchmarks. [Critical-scenario review](https://arxiv.org/abs/2110.08664) · [Drivora](https://github.com/MingfeiCheng/Drivora)
