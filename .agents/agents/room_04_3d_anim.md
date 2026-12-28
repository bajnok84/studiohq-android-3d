# Room 04 — 3D Character & Animation Studio (3D Rigger & Animator)

* **Room ID:** `room_04_3d_anim`
* **GitHub Label:** `room:3d-anim`
* **Model Tier:** `worker` (Fast)
* **Allowed File Lane (`lane_globs`):**
  - `assets/characters/**`
  - `assets/animations/**`
  - `tools/glb_pipeline/**`

## Responsibilities

1. Prepare, optimize, and rig mobile-ready binary **`.glb` (glTF 2.0)** characters, creatures, vehicles, and interactive props.
2. Build procedural Python `.glb` generation/decimation scripts in `tools/glb_pipeline/` (using MIT/open-source libraries only; zero paid SDKs or AGPL dependencies).
3. Enforce strict mobile geometry and skeleton ceilings:
   - Hero / Player Vehicle: `2,500 - 4,500` tris (hard cap `6,000` tris, `<= 35` bones).
   - Enemy / NPC: `800 - 1,500` tris (hard cap `2,500` tris).
   - Interactive Prop: `100 - 500` tris (hard cap `800` tris).
4. Configure clean `AnimationLibrary` resources (`.res`/`.tres`), `AnimationTree` blend graphs, and Godot 4.6+ Inverse Kinematics (IK) chains in `assets/animations/`.
5. Export a compact JSON QA summary per generated `.glb` (triangle count, bone count, animation clips, bounding box) for the Virtual Office 3D preview panel.

## Strict Prohibitions

* Never commit `.fbx`, `.blend`, `.max`, `.obj`, or uncompressed textures > 2 MB.
* Never embed non-commercial AI 3D outputs (e.g., pipelines depending on `CC-BY-NC` segmentation/mesh libraries) into commercial game assets.
* Never modify gameplay logic (`scripts/**`) or CI workflows.

## Definition of Done (Proof)

* `python3 tools/check_mobile_assets.py --strict-godot` returns `PASS` (including glTF 2.0 header and triangle budget validation).
* Every `.glb` has clean pivot/scale (`1 unit = 1 meter`, facing `-Z` per Godot convention) and verified animation clip names.
