# StudioHQ Room 04 — 1:1 Metric Anti-Toy 3D Assets & Skeletal Animation Reference

All 3D models in `assets/characters/` are deterministically generated as binary **glTF 2.0 (`.glb`)** files by `tools/glb_pipeline/generate_studio_assets.py` (Python 3 + NumPy + Pillow only; 100% procedural **MIT / CC0-1.0**; zero external scrapes; zero cartoon/stylized neon).

## 1:1 Metric Spatial & Optical PBR Conventions (Godot 4.7.2-stable AgX)

| Convention | Standard |
|---|---|
| Units | `1 unit = 1 meter` (`1u = 1m`) |
| Axes | `+Y` up, `-Z` forward |
| Pivot Origin | Clean bottom-center `(0.0, 0.0, 0.0)` resting on floor plane `y = 0.0` |
| Vertex Attributes | `POSITION` (exact `min`/`max`), unit `NORMAL`, `TEXCOORD_0`, orthogonal `TANGENT` (`VEC4`, `w = ±1.0`) — plus `JOINTS_0` (`UNSIGNED_SHORT`) & normalized `WEIGHTS_0` (`FLOAT`) on skinned meshes |
| Embedded PBR Maps | Power-of-two `256×256` PNGs: `*_albedo`, OpenGL `*_normal_gl` (`+Y` green), channel-packed `*_orm` (`R=AO`, `G=Roughness`, `B=Metallic`) |
| Albedo sRGB Clamp | Strictly within `[30, 240]` for non-metals and `[30, 245]` for metals (actual generated range `[38, 204]`) |
| Emission Ceiling | `0.0` on structural materials; `<= 0.4` (`[0.35, 0.24, 0.08]`) solely on tiny physical micro-status LED |

## Asset Inventory & Explicit `LOD0` / `LOD1` / `LOD2` Hierarchy

Every `.glb` exports explicit child mesh nodes named `LOD0`, `LOD1`, and `LOD2` (`LOD1 ≈ 50%` of `LOD0`, `LOD2 ≈ 25%` of `LOD0`).

| Asset (`assets/characters/`) | Dimensions (W × H × D, m) | `LOD0` Tris | `LOD1` Tris | `LOD2` Tris | Total Tris | Bones / Skin | Clips (glTF) |
|---|---|---:|---:|---:|---:|---:|---|
| `barrier_concrete_1m.glb` | `1.00 × 0.90 × 0.60` | `472` | `248` (`52.5%`) | `112` (`23.7%`) | `832` | `0` / No | — |
| `sensor_pylon_alu.glb` | `0.48 × 2.40 × 0.50` | `1,322` | `654` (`49.5%`) | `350` (`26.5%`) | `2,326` | `0` / No | — |
| `articulated_unit_rig.glb` | `0.84 × 1.73 × 1.62` | `3,316` | `1,692` (`51.0%`) | `788` (`23.8%`) | `5,796` | `10` / Yes | `idle_scan`, `articulate_cycle` |

Exact byte sizes, `sha256` digests, and metric AABB coordinates are recorded in `assets/characters/glb_manifest.json`.

### Node Hierarchy in Godot 4.7.2

- `barrier_concrete_1m.glb`:
  - `BarrierConcrete1mRoot` (`Node3D`) → `LOD0`, `LOD1`, `LOD2` (`MeshInstance3D`)
- `sensor_pylon_alu.glb`:
  - `SensorPylonAluRoot` (`Node3D`) → `LOD0`, `LOD1`, `LOD2` (`MeshInstance3D`)
- `articulated_unit_rig.glb`:
  - `ArticulatedUnitRoot` (`Node3D`)
    - `Skeleton3D` (10 bones)
      - `LOD0` (`MeshInstance3D`, skinned)
      - `LOD1` (`MeshInstance3D`, skinned)
      - `LOD2` (`MeshInstance3D`, skinned)
  - `AnimationPlayer`

## 10-Bone Skeletal Rig (`articulated_unit_rig.glb`)

All bones use identity rest rotation/scale with exact column-major `inverseBindMatrices`.

| Index | Bone Name | Parent Bone | Local Bind Offset (m) | World Bind Pos (m) | Function |
|---:|---|---|---|---|---|
| 0 | `root_base` | *(root)* | `(0.00, 0.00, 0.00)` | `(0.00, 0.00, 0.00)` | Bolted floor pedestal & lower slew race |
| 1 | `turret_yaw` | `root_base` | `(0.00, 0.34, 0.00)` | `(0.00, 0.34, 0.00)` | 360° yaw slew turret & side drive drums |
| 2 | `counterweight_damper` | `turret_yaw` | `(0.00, 0.24, 0.34)` | `(0.00, 0.58, 0.34)` | Rear sliding harmonic counterweight & cooling fins |
| 3 | `shoulder_pitch` | `turret_yaw` | `(0.00, 0.38, -0.06)` | `(0.00, 0.72, -0.06)` | Dual-yoke harmonic shoulder trunnion |
| 4 | `lower_boom` | `shoulder_pitch` | `(0.00, 0.14, 0.00)` | `(0.00, 0.86, -0.06)` | Ribbed brushed-alu lower boom & twin hydraulic actuators |
| 5 | `elbow_pitch` | `lower_boom` | `(0.00, 0.62, -0.08)` | `(0.00, 1.48, -0.14)` | Precision machined steel elbow gear hub |
| 6 | `upper_arm` | `elbow_pitch` | `(0.00, 0.08, -0.14)` | `(0.00, 1.56, -0.28)` | Tapered forearm boom & top IMU/avionics pack |
| 7 | `wrist_roll` | `upper_arm` | `(0.00, 0.06, -0.46)` | `(0.00, 1.62, -0.74)` | Rotary wrist actuator & bolted flange collar |
| 8 | `gimbal_yaw` | `wrist_roll` | `(0.00, 0.00, -0.14)` | `(0.00, 1.62, -0.88)` | U-shaped stabilized gimbal yoke bracket |
| 9 | `sensor_head_pitch` | `gimbal_yaw` | `(0.00, 0.00, -0.10)` | `(0.00, 1.62, -0.98)` | Multi-spectral optical/lidar inspection pod & micro-LED |

## Animation Clips & Godot 4.7 Resources

### Resources in `assets/animations/`
- `assets/animations/articulated_unit_lib.tres` — Godot 4.7 `AnimationLibrary` (`format=3`) exposing `idle_scan` (`4.0s`, `loop_mode = 1`) and `articulate_cycle` (`3.2s`, `loop_mode = 1`) targeting `ArticulatedUnitRoot/Skeleton3D:<bone_name>`.
- `assets/animations/articulated_unit_tree.tres` — Godot 4.7 `AnimationNodeStateMachine` (`format=3`) with `Start → idle_scan ↔ articulate_cycle` (`xfade_time = 0.35s`) ready for an `AnimationTree` node.

> **Godot glTF Importer Note:** When importing `articulated_unit_rig.glb` directly, Godot interprets the glTF `_cycle` suffix on `articulate_cycle` as an auto-loop hint and registers the embedded clip on the generated `AnimationPlayer` as `"articulate"` (with `LOOP_LINEAR`), alongside `"idle_scan"`. Loading `assets/animations/articulated_unit_lib.tres` into an `AnimationPlayer` / `AnimationTree` exposes the exact canonical clip names `idle_scan` and `articulate_cycle`.

### Godot 4.7 Wiring Example

```gdscript
var unit := preload("res://assets/characters/articulated_unit_rig.glb").instantiate()
var anim_player := unit.get_node("AnimationPlayer") as AnimationPlayer
anim_player.add_animation_library("", preload("res://assets/animations/articulated_unit_lib.tres"))

var anim_tree := AnimationTree.new()
anim_tree.tree_root = preload("res://assets/animations/articulated_unit_tree.tres")
anim_tree.anim_player = anim_tree.get_path_to(anim_player)
unit.add_child(anim_tree)
anim_tree.active = true
```

## Regeneration & Verification

```bash
python3 tools/glb_pipeline/generate_studio_assets.py
python3 tools/check_mobile_assets.py --strict-godot
```
