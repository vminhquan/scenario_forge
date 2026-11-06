# CARLA Simulator & ScenarioForge Rules

## Execution & Launch Rules
- Always run CARLA using: `& "C:\CARLA\WindowsNoEditor\CarlaUE4.exe" -dx11`
- NEVER pass `-quality-level=Low` (causes UE4 `EXCEPTION_ACCESS_VIOLATION reading address 0xffffffffffffffff` in RenderThread, CARLA Issue #4966).
- Use conda environment: `conda run -n sforge python <script>`

## Script Generation Rules in resolver.py
- **Lane Verification**: When calling `get_left_lane()` or `get_right_lane()`, always check:
  `lane and lane.lane_type == carla.LaneType.Driving and (lane.lane_id * ahead.lane_id > 0)`
  Never spawn actors or assign autopilot on `LaneType.Border`, `Shoulder`, or `NONE`.
- **Ground Clearance**: Use `z_offset = 0.8` for vehicles/motorcycles (not 0.5) to avoid clipping terrain meshes.
- **Weather**: Keep `precipitation <= 30.0` to prevent DX11 Screen Space Reflection shader panics.
- **Camera**: Spectator offset `x - 8, y - 8, z + 4, pitch -15` relative to ego.
- **Cleanup**: In `finally:`, always set `tm.set_synchronous_mode(False)` and `world.apply_settings(settings)` (async mode).
- **Process Exit**: End executable CARLA scripts with `import os; os._exit(0)` to prevent Boost.Python `ucrtbase.dll!0xc0000409` abort during Python interpreter teardown on Windows.
