# Solar Drift 3D — 1-Page Game Design Document (GDD)

* **Working Title:** Solar Drift 3D
* **Project ID / Package:** `solar_drift_3d` / `com.studiohq.solardrift3d`
* **Engine & Platform:** Godot `4.7.2-stable` (Mobile Vulkan + Jolt Physics) — Android `arm64-v8a`, Release `minSdk 26`, `targetSdk 35`
* **Display & Optical Standard:** Portrait `1080×1920`, steady **60 FPS**, `< 1.0%` crash rate, **1:1 Metric (`1u = 1m`)**, **0% Cartoon / Human-Eye Optical PBR (`AgX` `tonemap_mode = 4`)**
* **Genre & Session Length:** 1:1 Metric 3D Hover-Racer / 60–120 seconds per run
* **Controls:** One-thumb horizontal drag steering + thumb-reachable Boost CTA (desktop `A`/`D`, Arrows, `Space` for QA)

---

## 1. Core Loop (1 Sentence)

> Pilot a weathered brushed-titanium and matte-slate solar hover-craft with one thumb along a sunlit 1:1 metric concrete-and-steel canyon viaduct -> weave past industrial kinetic barriers, thread precision induction boost arches, and chain calibrated energy cores to escalate speed and multiplier streaks -> bank verified distance and score records for instant zero-friction retries.

---

## 2. Touch Controls, Human-Eye Optics & Progression Loop

* **One-Thumb Portrait Steering:** Smooth horizontal touch/mouse drag across the 3-lane viaduct (`1u = 1m`; deck lateral bounds `x ∈ [-4.2 m, +4.2 m]`, lane centers `-3.0 m`, `0.0 m`, `+3.0 m`) with physically damped banking roll, subtle aerodynamic hover oscillation, and zero mouse-hover dependencies.
* **Human-Eye Portrait Camera (`35–50 mm` Full-Frame Equivalent):**
  * Baseline vertical FOV strictly within **`42°–48°`** so vehicle mass, viaduct span, and canyon depth read at true 1:1 architectural scale.
  * Active Boost FOV kick strictly capped at **`<= 52°`** (eliminating toy fisheye distortion).
* **Induction Boost & Risk–Reward Loop:**
  * Speed ramps continuously from `24.0 m/s` (`86 km/h`) to `56.0 m/s` (`201 km/h`), synchronized to track shader motion and instanced canyon cliff strata.
  * Chaining Energy Cores and Boost Arches charges Boost Energy (`0` -> `100`) and raises the multiplier; missed chains decay smoothly.
  * **3 Shield Charges** absorb Kinetic Barrier impacts with brief invulnerability frames and damped camera impulse; depleting all 3 shields transitions cleanly to Game Over.
  * **Guaranteed Fair Spawning:** `TrackSpawner.generate_row_pattern()` guarantees at least **1 passable non-hazard lane** on every row across all difficulty tiers (`0.0` to `1.0`).
* **Local Persistence (`0-PII`):** `user://solar_drift_save.cfg` stores only `best_score`, `best_distance`, `locale`, and `muted`.
* **Safe-Area Precision HUD:** Respects Android notches and gesture bars via `DisplayServer.get_display_safe_area()`. Clean architectural telemetry framing (high-contrast monochrome slate + restrained amber/steel indicators, collapsible FPS readout, instant Title / Pause / Game Over overlays; zero cartoon neon slop or default Godot theme buttons).

---

## 3. Physically Grounded PBR Material Standard (sRGB `30–240`, Zero Neon)

All dielectric (non-metal) Albedo values are strictly calibrated within **sRGB `30–240`** under **`AgX` (`tonemap_mode = 4`)** lighting. Third-party surface textures and sky HDRIs originate exclusively from `CC0-1.0` photogrammetry (**Poly Haven** / **ambientCG**).

| Material Class | Albedo sRGB Range | Metallic / Roughness (ORM) | Surface Role |
|---|---|---|---|
| `BASALT_ASPHALT` | `#2B3036` (`43–54`) | `M: 0.0`, `R: 0.72–0.88` | Viaduct road deck, aggregate wear, tire/heat streaks |
| `SANDSTONE_STRATA` | `#A67856` (`86–166`) | `M: 0.0`, `R: 0.80–0.95` | Sunlit arid canyon walls and instanced rock monoliths |
| `WEATHERED_CONCRETE` | `#8C8982` (`130–140`) | `M: 0.0`, `R: 0.75–0.90` | Viaduct piers, bridge parapets, structural foundations |
| `MATTE_ANODIZED_SLATE` | `#3A414A` (`58–74`) | `M: 0.15`, `R: 0.45–0.60` | Hover-craft structural chassis, barrier housings, HUD backing |
| `BRUSHED_TITANIUM` | `#B8BEC6` (`184–198`) | `M: 0.85`, `R: 0.25–0.40` | Hover-craft aero panels, induction arch rails |
| `CALIBRATED_SIGNAL_AMBER` | `#C78A3B` (`59–199`) | `M: 0.0`, `R: 0.35–0.50` | Caution chevrons, induction markers, calibrated HUD accents |
| `WARM_LIMESTONE_INK` | `#DCDAD4` (`212–220`) | `M: 0.0`, `R: 0.70–0.85` | Primary telemetry text and optical lane reference markings |

* **Procedural Audio (`AudioSynth`):** Lightweight in-memory PCM `AudioStreamWAV` synth generates restrained telemetry chimes, turbine boost swells, hull impact thuds, and UI clicks at runtime — 0 external audio dependencies, 100% commercial-safe, instant mute toggle.

---

## 4. Mobile 3D Budgets, Optical Gate & 6-Room Vertical Slice Scope

### Technical Floor & Optical Gate (CI-Enforced via `SECURITY_ASSURANCE_REPORT.json`)

| Metric | Target Standard | Hard Cap / QA Gate |
|---|---|---|
| Scale & Orientation | `1u = 1m`, `-Z` forward, `+Y` up | Mandatory across all `.glb` & `.tscn` |
| Tonemapper & Camera | `tonemap_mode = 4` (`AgX`), `vFOV 42°–48°` | Boost `vFOV <= 52°` |
| Non-Metal Albedo Clamp | Calibrated PBR dielectric reflectance | Strict sRGB `30–240` (zero neon/clipping) |
| Texture Pipeline | `NormalGL` + packed ORM (`R=AO, G=Rough, B=Metal`) | `compress/mode=2` (KTX2), `import_etc2_astc=true`, `<= 2 MB` |
| LOD Hierarchy | Explicit `LOD0` / `LOD1` / `LOD2` | Required on hero & track `.glb` assets |
| Visible frame triangles | `<= 50,000 tris` | `80,000 tris` |
| Hero craft (`solar_craft.glb`) | `2,500 – 4,500 tris` (`LOD0`) | `6,000 tris`, `<= 35 bones`, `<= 5 MB` |
| Draw calls per frame | `<= 60` (`MultiMeshInstance3D` canyons) | `100` |
| Real-time shadow lights | `1` `DirectionalLight3D` (2 cascades, `<= 2048` atlas) | `1` shadow caster max |
| Commercial license firewall | `CC0-1.0 / MIT / Apache-2.0 / BSD-3-Clause / Zlib` | Zero GPL / NC / cartoon kits / proprietary |

### Vertical Slice Deliverables by Room

* **Room 01 (`room:director`):** `docs/GDD.md`, `docs/SECURITY_ASSURANCE_REPORT.schema.json`, `docs/virtual_office.html` (Zero-Trust Spatial Office), `studio_state.json`, `studio_state.schema.json`, `STUDIO_BIBLE.md`, `AGENTS.md`, `README.md`.
* **Room 02 (`room:world`):** `scenes/levels/main_sandbox.tscn` (`1u = 1m` viaduct & instanced `MultiMeshInstance3D` canyon), `assets/environment/solar_canyon_env.tres` (`tonemap_mode = 4` AgX), Poly Haven / ambientCG `CC0-1.0` registration in `assets/third_party/THIRD_PARTY_LICENSES.md`.
* **Room 03 (`room:lighting`):** Mobile Vulkan PBR shaders, sRGB `30–240` calibrated materials, `NormalGL` + ORM + KTX2 (`compress/mode=2`) texture pipeline, subtle heat/dust `GPUParticles3D` VFX.
* **Room 04 (`room:3d-anim`):** Deterministic Python glTF 2.0 pipeline (`tools/glb_pipeline/generate_studio_assets.py`) outputting `LOD0/LOD1/LOD2` `.glb` assets (`solar_craft.glb`, `energy_prism.glb`, `barrier_gate.glb`, `boost_arch.glb`) and `glb_manifest.json`.
* **Room 05 (`room:gameplay`):** `I18nStrings`, `AudioSynth`, `GameManager`, `PlayerCraft` (Jolt primitive `BoxShape3D` + `vFOV 42°–48°` / boost `<= 52°` camera rig), `TrackSpawner`, `HudController`, `LevelBootstrap`, `scenes/ui/hud.tscn`, `scenes/ui/app_icon.svg`.
* **Room 06 (`room:qa`):** v1.1 3-preset `export_presets.cfg` (`Android Debug APK`, `Android Release APK`, `Android Release AAB`), `tests/run_tests.gd`, `tools/check_mobile_assets.py` (optical + preset + fail-closed lane gate), `tools/qa/run_full_qa.sh`, `.github/workflows/android-build.yml`, and `build/qa/SECURITY_ASSURANCE_REPORT.json`.

---

## 5. Localization Plan (`HU + EN`) & Ethical Monetization (`0-P2W`)

* **Localization:** Programmatic `I18nStrings` registration in Godot `TranslationServer` (`hu` + `en`) with live Title Overlay toggle persisted in `user://solar_drift_save.cfg`.
* **Zero Pay-to-Win / Zero Dark Patterns:** No purchasable gameplay advantages, forced interstitial ads, loot boxes, energy timers, or tracking SDKs (`permissions/internet=false`, `uses_cleartext_traffic=false`). Free distribution via GitHub Release / Obtainium `.apk` and Google Play `.aab`; optional Phase 4 support limited strictly to non-gameplay cosmetic liveries or a one-time supporter unlock.

---

## 6. 4-Phase Production Roadmap

1. **Phase 1 — Contracts, Schemas & Zero-Trust Spatial Office (`Wave 1/3`):** Freeze 1:1 metric optical PBR standard, v1.1 3-preset Android export standard, `studio_state.schema.json`, `SECURITY_ASSURANCE_REPORT.schema.json`, and CSP-hardened `docs/virtual_office.html`.
2. **Phase 2 — Optical PBR Vertical Slice (`Wave 2/3`):** Upgrade world environment to `AgX` (`tonemap_mode=4`), enforce sRGB `30–240` + `NormalGL` + ORM + KTX2, add `LOD0/LOD1/LOD2` to `.glb` fleet, tune `35–50 mm` portrait camera (`vFOV 42°–48°`, boost `<= 52°`), and refine HUD/gameplay loop.
3. **Phase 3 — Hardened QA Assurance & Signed Build (`Wave 3/3`):** Upgrade `export_presets.cfg` to v1.1 3-preset standard, run optical/MASVS/ASI checks, emit machine-validated `build/qa/SECURITY_ASSURANCE_REPORT.json`, and verify signed Debug APK (`apksigner` + `aapt2`).
4. **Phase 4 — Content Expansion & Human `STOP-GATE` Release (`Planned`):** Multi-hour sun-elevation lighting presets, `.ogg` ambient score, Android haptics, shader-warmup splash, and human-approved signed Release APK / Google Play Internal Testing `.aab`.
