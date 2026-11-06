# RAV-03 Dataset Strategy

## Decision

The MVP does not need a large sensor dataset. It needs (1) a tiny, inspectable trajectory subset to motivate or estimate plausible parameter ranges; (2) a versioned scenario template; and (3) synthetic CARLA run results. Raw video-to-simulation and perception training are out of scope.

“Download size” is recorded only where an official page verified it. Otherwise it is **Not verified**.

## Scenario and motion datasets

| Dataset | Country/region | Modality | Trajectories/scenes | Maps | Motorcycle coverage | Interaction labels | Accident/near miss | License | Download size | Relevant? | Use |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Waymo Open Motion | USA | Object tracks, optional encoded imagery | 103,354 20 s segments; 574 h | 3D local maps | Cyclist class; motorcyclist detail limited for our purpose | Interesting interactions mined | No explicit accident set | Waymo non-commercial terms | Not verified | Medium | General schema/motion baseline, not VN priors |
| Argoverse 2 Motion Forecasting | USA | 2D BEV tracks | 250,000 11 s scenarios at 10 Hz | Per-scenario HD vector maps | Multiple actor types, not motorcycle-centric | Ego-relevant interactions | No | CC BY-NC-SA 4.0 | 58 GB | Low for MVP | Optional format/interaction reference; too large initially |
| nuPlan | USA/Singapore? official details vary by release | Logs, tracks, maps | 1,500+ h reported in literature | Yes | Not motorcycle-centric | Planning scenarios | No | Custom research terms | Not verified | Low | Skip initially |
| INTERACTION | Multiple countries | Drone/traffic-camera trajectories | Interactive scenes | Semantic maps | Some sites may include vulnerable users; not motorcycle-centric | Adversarial/cooperative interactions | Near-critical interactions, not accident labels | Custom dataset terms | Not verified | Medium | General interaction mining reference |
| CommonRoad | Multiple | Scenario XML/planning problems | 63k+ scenarios shown by portal | Lanelet/network in scenario | Varies | Scenario metadata | Some critical scenarios | Mixed/source-dependent | Selective | High as schema/converter reference | Use small handcrafted scenarios and criticality metrics |
| highD | Germany | Drone highway trajectories | Naturalistic highway vehicles | Road/lane metadata | No meaningful motorcycle focus | Lane changes | No | Research/non-commercial registration | Not verified | Low | Skip |
| inD | Germany | Drone intersection trajectories | Road users at intersections | Maps/background | Bicycles/pedestrians; limited motorcycle relevance | Natural interactions | No | Research terms; commercial license available | Not verified | Medium | Optional pipeline reference |
| rounD | Germany | Drone roundabout trajectories | Mixed road users | Maps/background | Limited motorcycle relevance | Roundabout interactions | No | Research terms; commercial license available | Not verified | Medium | Optional geometry/reference |
| exiD | Germany | Drone highway entry/exit trajectories | Vehicles at ramps | Road metadata | No motorcycle focus | Merge interactions | No | Research terms | Not verified | Low | Skip |
| pNEUMA | Greece | UAV trajectories at 25 Hz-ish | >0.5M trajectories | Georeferenced network; no ready CARLA map | Explicit motorcycle class | Derivable, no semantic interaction labels | Derivable surrogate conflicts | Official page inconsistently states CC BY and CC BY-NC; verify before redistribution | Selective CSV downloads | **High** | Small subset for motorcycle kinematics and extraction pipeline |
| SinD 2.0 | China | UAV trajectories, HD maps, SPaT | Six intersections/four cities; v1 Tianjin 7 h/13k actors | HD maps and signals | Motorcycle, bicycle, tricycle | SOTIF-oriented risk/violation/occlusion labels | 32,682 critical events reported for v2 | Access by academic request; license not verified | Not verified | **High** | Best research reference for intersection risk semantics; request sample/full access |
| hetroD | Taiwan | Drone trajectories | 17.5 h; 65k+ tracks | OpenDRIVE and Lanelet2 | Strong; ~70% VRUs | Hook turns, lane splitting, informal negotiation described | Critical interactions, not crash set | Application required; terms not verified | Not verified | **High** | Best non-VN heterogeneous behavior reference and OpenDRIVE bridge |
| AMIT-SI | Taiwan | UAV trajectories | Six signalized intersections | Geometry + synchronized signals | Motorcycle-dominated | Derivable | Safety-analysis oriented | CC BY-NC 4.0 | Not verified | High | Alternative measured motorcycle priors |

Sources: [Waymo](https://waymo.com/open/about/), [Argoverse 2](https://www.argoverse.org/av2.html), [INTERACTION paper](https://arxiv.org/abs/1910.03088), [CommonRoad](https://commonroad.in.tum.de/), [pNEUMA](https://open-traffic.epfl.ch/), [SinD](https://github.com/SOTIF-AVLab/SinD), [hetroD](https://levelxdata.com/hetrod-dataset/), [AMIT-SI](https://dataverse.lib.nycu.edu.tw/dataset.xhtml?persistentId=doi:10.57770/2SFJ2G).

## Vietnam and Southeast Asia datasets

| Dataset | Country | Modality | Trajectories/maps | Motorcycle coverage | Interaction/accident labels | License | Download size | Relevance and use |
|---|---|---|---|---|---|---|---|---|
| PHENIKAA | Vietnam | 10 cameras + 5 LiDAR, 3D boxes | 1,500 × 20 s sequences; no trajectory/map claim verified in reviewed page | Rider class; dense scenes | No interaction labels verified | CC BY-NC-SA 4.0 | Not verified; likely large | Useful later for perception/actor statistics, not MVP behavior distributions |
| UIT-ADrone | Vietnam | Drone video | 51 videos, 6.5 h, 206k frames, three HCMC roundabouts | Motorbike-heavy context | 10 abnormal-event types | Public research dataset; exact license not verified | Not verified | Use taxonomy/video examples only unless trajectories are produced |
| UIT-Drone4/7/21 | Vietnam | UAV images/video | Perception benchmark | Strong motorbike scenes | Detection, not behavior | Not verified | Not verified | Perception only; skip MVP |
| Grab-Posisi | Singapore/SEA | Smartphone GPS trips | Car/motorcycle trip trajectories at 1 s | Explicit motorcycle trip label | No local interaction labels | Terms must be verified | Not verified | Too coarse for lateral gap/cut-in boundary; useful macro travel behavior only |
| VnTraffic Vehicle Tracking | Vietnam | One traffic video with boxes/tracks | Frame IDs, track IDs, boxes | Cars and motorbikes | No interaction semantics | Dataset page did not expose license | 39.5 MB | Small pipeline smoke-test, but provenance from broadcast video needs legal review |
| Da Nang traffic detection dataset | Vietnam | Fixed CCTV images | 23,364 images | Motorcycle class | Detection only | Not verified | Not verified | Perception, not scenario parameters |
| Ngã Tư Sở simulated dataset | Vietnam map, synthetic traffic | SUMO trajectories | OSM-derived network; synthetic logs | Motorcycle-dominant by construction | Simulated interactions | CC BY-SA 4.0 logs; ODbL map | Not verified | Do not use as evidence of real VN distributions; may test converters only |

Sources: [PHENIKAA devkit](https://github.com/phenikaa-dataset/phenikaa-devkit), [UIT-ADrone paper](https://ieeexplore.ieee.org/document/10158513/), [Grab-Posisi](https://engineering.grab.com/grab-posisi), [VnTraffic Zenodo](https://zenodo.org/records/18195750), [Da Nang dataset paper](https://www.techscience.com/cmc/v88n1/67301/html).

## Accident and near-miss datasets

| Dataset | Modality | Size | Labels | License | Fit for MVP |
|---|---|---:|---|---|---|
| Nexar Collision Prediction | Dashcam video | 1,500 clips, ~40 s | collision/near-collision vs normal; event and alert time; conditions | Open license with responsible-use restrictions; announcement says MIT—verify dataset terms at download | Medium for intent taxonomy; video reconstruction is out of scope |
| DADA-2000 | Dashcam accident video + attention | 2,000 clips, 658,476 frames | 54 accident types and attention | Not verified | Taxonomy/reference only |
| DoTA | Traffic anomaly video | Official paper describes spatial/temporal/category annotations | Traffic anomaly categories | Not verified | Taxonomy/reference only |

Sources: [Nexar CVPR 2025](https://openaccess.thecvf.com/content/CVPR2025W/WAD/html/Moura_Nexar_Dashcam_Collision_Prediction_Dataset_and_Challenge_CVPRW_2025_paper.html), [DADA-2000](https://arxiv.org/abs/1904.12634), [DoTA paper](https://vision.soic.indiana.edu/papers/dota2022pami.pdf).

## Perception and map datasets

- **Perception:** PHENIKAA is the locally relevant candidate, but it would pull the project toward perception validation, sensor models and large downloads. Do not use it in the first MVP.
- **Maps:** CARLA Town maps are enough for the MVP. OpenStreetMap/OpenDRIVE conversion of a Vietnamese intersection is P2 and should not precede a stable runner. Map licenses must remain traceable.
- **Standards assets:** use one hand-authored OpenSCENARIO subset fixture and validate it with both ScenarioRunner support documentation and esmini where semantics overlap.

## Minimum dataset set for the MVP

1. **No bulk download.** Hand-author 10–20 logical cut-in configurations and negative cases.
2. Download only a **small pNEUMA or hetroD/AMIT sample** sufficient to test extraction of speed, relative speed, lateral gap and interaction duration. Verify terms before redistribution.
3. Use a **CARLA Town04/Town05 lane segment** with explicit spawn-point constraints.
4. Store only derived distributions with source, transform version, sample count and uncertainty; never call them Vietnamese unless the source is Vietnamese.
5. Seek a local partner or obtain a trajectory-capable Vietnam dataset before promoting `VN_TRAFFIC_PROFILE` beyond placeholders.

## VN_TRAFFIC_PROFILE design

```yaml
profile_id: vn_traffic_profile_v0
status: placeholder | measured | reviewed
source_records:
  - dataset: <name>
    license: <license>
    location: <site>
    sample_count: <n>
    extraction_version: <git sha>
distributions:
  actor_type_ratio: {status: placeholder, values: null}
  motorcycle_speed_mps: {status: placeholder, values: null}
  lateral_gap_m: {status: placeholder, values: null}
  longitudinal_gap_m: {status: placeholder, values: null}
  cut_in_duration_s: {status: placeholder, values: null}
  intersection_arrival_phase: {status: placeholder, values: null}
dependencies:
  - [motorcycle_speed_mps, lateral_gap_m]
```

The profile modifies a generic template by narrowing actor types, parameter ranges and joint sampling weights. It must not override hard geometry, map constraints, simulator support or the oracle. Correlated variables should use empirical joint bins or conditional sampling rather than independent marginals.

## Data quality gates

- Coordinate system, timestamps, actor IDs and units documented.
- Missing tracks, smoothing and interpolation reported.
- Distribution derived only from interactions matching an explicit event detector.
- Site and time coverage recorded; no cross-city generalization claim without evidence.
- License permits the intended derivative and demo use.
- Every numeric range marked measured, cited engineering constraint, or placeholder.
