# ScenarioForge — Agent & Developer Handbook

> **Notice for AI Agents**: Read this file thoroughly before planning, editing, or executing any CARLA scenarios, resolvers, or pipeline code in this workspace.

---

## 1. Project Overview & Architecture

ScenarioForge is an automated corner-case generation and adversarial stress-testing (falsification) framework for Autonomous Driving Systems (ADS) built on the **CARLA 0.9.15** simulator.

### Core Pipeline Flow:
1. **Natural Language / Prompt** $\to$ **LLM Generator** ([`generator.py`](file:///d:/Code/ScenarioForge/generator.py)) $\to$ **Structured ScenarioIR JSON** ([`schema.py`](file:///d:/Code/ScenarioForge/schema.py)).
2. **ScenarioIR** $\to$ **Deterministic Spatial Resolver** ([`resolver.py`](file:///d:/Code/ScenarioForge/resolver.py)) $\to$ Computes valid road waypoints, offsets, weather, autopilot, and triggers.
3. **Generated Python Scenario** ([`generated/scenario_*.py`](file:///d:/Code/ScenarioForge/generated/)) $\to$ Executes in CARLA simulator, streams kinematics/telemetry, checks collisions, and evaluates safety metrics.
4. **Diagnostic Suite** ([`test_carla_steps.py`](file:///d:/Code/ScenarioForge/test_carla_steps.py)) $\to$ 8-step incremental verification test to isolate simulation issues.

---

## 2. Environment & System Setup

| Component | Path / Configuration |
|---|---|
| **OS** | Windows 11 |
| **Conda Environment** | `sforge` (Python 3.10) |
| **Run Command** | `conda run -n sforge python <script>` |
| **GPU Settings** | Both CARLA executables must be configured to **"High performance" (NVIDIA GPU)** in *Windows Settings $\to$ System $\to$ Display $\to$ Graphics*. |

---

## 3. CARLA Launch Rules (CRITICAL)

### How to Launch CARLA:
```powershell
& "C:\CARLA\WindowsNoEditor\CarlaUE4.exe" -dx11 # adjust path to your own device
```

### Critical Constraints & Past Failure Lessons:
1. **DO NOT USE `-quality-level=Low`**:
   - *Why*: Packaged CARLA 0.9.15 on Windows has an engine bug (CARLA GitHub Issue #4966) where `-quality-level=Low` causes an immediate `Unhandled Exception: EXCEPTION_ACCESS_VIOLATION reading address 0xffffffffffffffff` in `RenderThread 1` when loading worlds or rendering LOD shaders.
   - The RTX 4060 has 8GB VRAM and runs standard/epic quality smoothly. Always run with default quality.
2. **ALWAYS USE `-dx11`**:
   - *Why*: Default DX12 triggers `LowLevelFatalError: Shader compilation failures are Fatal` during particle/weather rendering on mobile RTX GPUs.
3. **DO NOT USE `-RenderOffScreen` on Windows without headless display config**:
   - *Why*: On Windows, headless off-screen rendering causes UE4 to silently exit unless configured specifically. Use the standard rendered window with `-dx11`.

---

## 4. Spatial Resolver & CARLA Python API Gotchas

When generating or modifying CARLA Python scripts in [`resolver.py`](file:///d:/Code/ScenarioForge/resolver.py):

### A. Road Topology & Lane Type Validation
- **Do NOT assume `get_left_lane()` or `get_right_lane()` returns only driving lanes**:
  In CARLA OpenDRIVE topology (e.g., `Town03`), calling `waypoint.get_left_lane()` frequently returns waypoints of type `LaneType.Border`, `LaneType.Shoulder`, or `LaneType.NONE`.
- **Always enforce**:
  ```python
  _left = _ahead.get_left_lane()
  if _left and _left.lane_type == carla.LaneType.Driving and (_left.lane_id * _ahead.lane_id > 0):
      actor_wp = _left
  else:
      actor_wp = _ahead  # Safe fallback to current driving lane
  ```
- *Consequence if skipped*: Spawning on a border/shoulder places actors inside curbs or guardrails. When `actor.set_autopilot(True)` is invoked, Traffic Manager fails to find the waypoint in its road network and causes an engine crash.

### B. Spawn Elevation (`z_offset`)
- Never spawn vehicles at `z += 0.5`. On uneven roads or curves, wheel collision meshes clip into the asphalt, causing PhysX solver instability.
- Always use `z += 0.8` for vehicles/motorcycles and `z += 1.0` for pedestrians.

### C. Weather & Shader Safety
- In `carla.WeatherParameters`, avoid extreme precipitation values ($\ge 60.0$) on DX11:
  - Use `precipitation=30.0` and `precipitation_deposits=30.0` for realistic rain effects without triggering heavy dynamic Screen-Space Reflection (SSR) shader compilation panics.

### D. Spectator Camera Framing
- Position spectator camera tightly:
  - $\Delta x, \Delta y = -8\text{m}$, $z = +4\text{m}$, pitch $=-15^\circ$ relative to the ego vehicle.
  - Distances $> 12\text{m}$ risk placing the camera inside roadside buildings or out-of-bounds geometry.

### E. Synchronous Mode & Traffic Manager Cleanup
- Always pair `settings.synchronous_mode = True` with `tm.set_synchronous_mode(True)`.
- In the `finally:` cleanup block, ALWAYS disable synchronous mode on both World and Traffic Manager:
  ```python
  finally:
      for actor in reversed(actors_to_destroy):
          try: actor.destroy()
          except Exception: pass
      try:
          if 'tm' in locals(): tm.set_synchronous_mode(False)
          if 'world' in locals():
              settings = world.get_settings()
              settings.synchronous_mode = False
              settings.fixed_delta_seconds = None
              world.apply_settings(settings)
      except Exception: pass
  ```

### F. Windows Python Process Teardown (`os._exit(0)`)
- At the end of every CARLA runner script:
  ```python
  if __name__ == "__main__":
      import os
      run_scenario()
      os._exit(0)
  ```
- *Why*: On Windows, during standard Python interpreter shutdown (`Py_FinalizeEx`), CARLA's Boost.Python C++ extension attempts to destruct already-disconnected RPC socket handles, causing `ucrtbase.dll` to throw an abort (`0xc0000409`). Using `os._exit(0)` bypasses this harmless C-runtime teardown crash.

---

## 5. Verification & Testing Workflow

Before committing changes or running new scenario batches:

1. **Syntax & Compilation Check**:
   ```powershell
   conda run -n sforge python -m py_compile schema.py resolver.py generator.py pipeline.py smt_synthesizer.py hitl.py suite_validator.py curve_dynamics.py telemetry.py batch_generator.py rag.py workflow_graph.py threat_scoring.py trajectory.py xosc_adapter.py api.py
   ```
2. **Automated Unit & Regression Suite** (Run every time code is changed):
   ```powershell
   conda run -n sforge python -m unittest discover tests
   ```
   *(Verifies: 74 unit & integration tests covering 20 positive scenarios, negative set, curve vehicle dynamics, Z3 SMT parameter synthesis, HITL lifecycle management, Qdrant RAG + LangGraph, ScenGE 5D ThreatScore & trajectory perturbation, StaticMapTopologyAdapter, `.xosc` export, and FastAPI REST endpoints).*
3. **Incremental Simulator Diagnostic Test**:
   Ensure CARLA is open (`CarlaUE4.exe -dx11`), then run:
   ```powershell
   conda run -n sforge python test_carla_steps.py
   ```
   *(Verifies: Connection $\to$ Map Load $\to$ Weather $\to$ Sync Mode $\to$ Ego Spawn $\to$ Camera $\to$ Actor Spawn $\to$ 40 Ticks).*
4. **Run Generated Scenario**:
   ```powershell
   conda run -n sforge python generated/scenario_motorcycle_cut_in_front_intersection_rain.py
   ```

---

## 6. System Capabilities Maintenance Rule (MANDATORY)

> **CRITICAL RULE FOR ALL AI AGENTS & DEVELOPERS**:
> Every time you implement, modify, or extend any capability, CLI flag, physics guardrail, or module in ScenarioForge, **you MUST update [`SYSTEM_CAPABILITIES.md`](file:///d:/Code/ScenarioForge/SYSTEM_CAPABILITIES.md)**:
> 1. Keep the module table and CLI command list accurate and up-to-date.
> 2. Add an entry into the **System Evolution Changelog** (`Section 7` of `SYSTEM_CAPABILITIES.md`) documenting the date, feature summary, affected files, and verification method.
> 3. Verify that all 74 unit tests continue to pass (`python -m unittest discover tests`).


---

## 7. Personal Branch Workflow (Minh decision, 2026-10-02)

- For work performed for Minh, use the existing **`Minh-ui-be-handoff`** branch for commits and pushes. Keep one personal branch; do not create extra task/date/Codex branches by default. Other members continue using their own personal branches.
- Share UI together with the current feature/flow/data-contract documentation and runnable README on that personal branch. Start from the root `README.md` and `ui-prototype/SHOWCASE_AND_GIT.md`.
- Do not open or reopen a PR into `main`, merge, or push `main` until Minh explicitly requests integration. PR #8 was closed; existing shared history must not be reset or force-pushed.
