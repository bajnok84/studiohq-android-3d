# 1-Page Game Design Document (GDD)

* **Working Title:** `[Project Title]`
* **Package ID:** `com.studiohq.<slug>`
* **Genre & Session Length:** `[e.g., 1:1 Metric 3D Physics Racer / 60-90 sec per run]`
* **Orientation, Optics & Controls:** `[Portrait 1-thumb | Landscape 2-thumb; 1u = 1m; AgX tonemap_mode=4; vFOV 42-48 deg, boost <= 52 deg]`

## 1. Core Loop (1 Sentence)
> `[Action] -> [Feedback/Physics] -> [Reward] -> [Upgrade/Next Level]`

## 2. Vertical Slice Scope (First Playable APK)
- **Room 02 (World):** 1 playable 1:1 metric level + `AgX` (`tonemap_mode=4`) environment + CC0 HDRI skybox.
- **Room 03 (Lighting):** Max 1 shadow `DirectionalLight3D` (2 cascades, `<= 2048`) + sRGB `30–240` PBR materials (`NormalGL` + ORM + KTX2 `compress/mode=2`).
- **Room 04 (3D Anim):** 1 hero/player `.glb` + core props with explicit `LOD0/LOD1/LOD2`.
- **Room 05 (Gameplay):** Core Jolt Physics loop + `35–50 mm` camera rig + touch controls + safe-area HUD.
- **Room 06 (QA):** Passing optical/asset/export gate + `build/qa/SECURITY_ASSURANCE_REPORT.json` + signed Debug APK artifact.

## 3. CC0-1.0 / MIT Photogrammetry Asset Plan (0% Cartoon)
- Photogrammetry PBR / HDRI Sources: `[Poly Haven / ambientCG — registered in assets/third_party/THIRD_PARTY_LICENSES.md]`
- Custom procedural `.glb` (`LOD0/LOD1/LOD2`): `[None / List]`

## 4. Ethical Monetization (`0-P2W`)
- `[e.g., Free + optional non-gameplay cosmetic liveries or one-time supporter unlock; 0-PII]`
