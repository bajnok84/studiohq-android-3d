# StudioHQ Bible v1.2 — 0-Cost Android 3D Optical PBR & Zero-Trust Studio

An autonomous, cloud-first, mobile-operable Android 3D game and app studio built on open-source standards (**CC0-1.0 / MIT / Apache-2.0 / BSD-3-Clause / Zlib**). All production, verification, and release governance operate through strict file-lane isolation, Zero-Lie telemetry, and automated headless CI/CD.

---

## 1. Core Principles (Non-Negotiable P0 Gates)

1. **Zero Personal / Corporate Data (`0-PII`):** No real names, addresses, credentials, API keys, host filesystem paths, or third-party employer data may ever enter this repository, commit history, or build artifacts.
2. **Zero Cost (`0-Cost`):** Every tool, engine, shader, 3D asset, and CI runner must operate on free / open-source tiers without mandatory subscriptions or royalties.
3. **Commercial License Firewall:** Only **CC0-1.0**, **MIT**, **Apache-2.0**, **BSD-3-Clause**, and **Zlib** assets and code are permitted. **CC-BY-NC, GPL, AGPL, proprietary paid SDKs, and unverified scrapes are strictly blocked by CI.**
4. **Zero-Lie Telemetry:** Synthetic/fallback telemetry and manual fake checkboxes are forbidden. Any unconnected remote service or unexecuted gate MUST explicitly report `DISCONNECTED`, `NOT_RUN`, `UNVERIFIED`, or `FAIL`. Offline local verification uses `PASS_LOCAL_DISCONNECTED` (never falsely claiming full `PASS` while remote checks are disconnected).
5. **Human Approval Gates (`STOP`):** Autonomous agents may never autonomously:
   - Permanently delete repositories, releases, or production data.
   - Publish live to Google Play production or modify billing/payout settings.
   - Push directly to `main` (Pull Request + passing QA gate is mandatory).
6. **Kill Switch:** Creating a root file named `KILL_SWITCH.ON` or setting repository variable `STUDIO_KILL_SWITCH=ON` halts all automated workflows immediately and forces `overall_verdict = "FAIL"`.
7. **Evidence-First QA:** No task is marked `ready` without automated proof (`check_mobile_assets.py`, `jsonschema` Draft 2020-12 validation, `gdlint`, headless Godot tests, and Room 06 `build/qa/SECURITY_ASSURANCE_REPORT.json`).

---

## 2. The 6-Room Virtual Office Architecture (Strict Lane Isolation)

Each room represents one specialist role with an exclusive, fail-closed file lane (`lane_globs` in `studio_state.json`). An agent working in Room X is **prohibited** from modifying files outside its lane. Cross-room changes require a handoff brief.

| Room ID | Department | Role & Model Tier | Exclusive File Lane (`lane_globs`) |
|---|---|---|---|
| `room_01_director` | 1. Director's Office | Producer & Orchestrator (`reasoning`) | `docs/**`, `AGENTS.md`, `STUDIO_BIBLE.md`, `studio_state.json`, `studio_state.schema.json`, `README.md` |
| `room_02_world` | 2. World & Environment | Environment & Level Artist (`worker`) | `scenes/levels/**`, `assets/environment/**`, `assets/hdri/**`, `assets/third_party/polyhaven/**`, `assets/third_party/ambientcg/**`, `assets/third_party/THIRD_PARTY_LICENSES.md` |
| `room_03_lighting` | 3. Lighting, Shaders & VFX | Lighting & Tech Artist (`worker`) | `assets/shaders/**`, `assets/materials/**`, `assets/vfx/**`, `assets/third_party/pbr_textures/**` |
| `room_04_3d_anim` | 4. 3D Character & Animation | 3D Rigger & Animator (`worker`) | `assets/characters/**`, `assets/animations/**`, `tools/glb_pipeline/**` |
| `room_05_gameplay` | 5. Engineering & UI | Gameplay, Physics & App Dev (`worker`) | `scripts/**`, `scenes/gameplay/**`, `scenes/ui/**`, `project.godot` |
| `room_06_qa_release` | 6. QA Lab & Release Dock | Independent Verifier & Release (`reasoning+ci`) | `.github/workflows/**`, `tests/**`, `tools/qa/**`, `tools/check_mobile_assets.py`, `export_presets.cfg` |

---

## 3. 0% Cartoon / Human-Eye Optical PBR Standard (Frozen Wave 1/3 Baseline)

StudioHQ ships grounded, physically calibrated real-time 3D visuals. Cartoon, toy, plastic-neon, and low-poly stylized asset kits are strictly prohibited.

* **1:1 Metric Scale:** `1u = 1m` universally across all scenes, physics shapes, camera rigs, and `.glb` meshes (`-Z` forward, `+Y` up, bottom-center pivot `(0, 0, 0)`).
* **Photogrammetry CC0 PBR Sources Only:** Third-party environment textures, materials, and HDRIs must come exclusively from physically scanned `CC0-1.0` photogrammetry libraries (**Poly Haven** and **ambientCG**) registered in `assets/third_party/THIRD_PARTY_LICENSES.md`. Zero stylized/cartoon third-party kits.
* **Filmic AgX Tonemapping:** `WorldEnvironment` MUST set **`tonemap_mode = 4` (`AgX`)** for natural highlight roll-off and desaturated specular peaks without neon clipping.
* **Human-Eye Portrait Optics (`35–50 mm` Full-Frame Equivalent):**
  * Baseline portrait camera vertical FOV: **`vFOV 42°–48°`**.
  * Dynamic boost/speed camera FOV ceiling: **`<= 52°`** (prevents fisheye distortion and scale collapse).
* **Physically Plausible Dielectric Albedo Clamp:** All non-metal (`metallic < 0.5`) Albedo / BaseColor textures and material constants MUST stay strictly within **sRGB `30–240`** per channel (no crushed pure blacks `< 30`, no clipped whites `> 240`, no neon oversaturation).
* **PBR Texture Maps & Compression:**
  * **Normal Maps:** OpenGL tangent-space (**`NormalGL`**) only. DirectX (`NormalDX`) files are rejected by CI.
  * **Channel-Packed ORM:** Ambient Occlusion, Roughness, and Metallic MUST be packed into a single **ORM** texture (**`R = AO`**, **`G = Roughness`**, **`B = Metallic`**).
  * **KTX2 / Basis Universal VRAM Compression:** Mandatory `[rendering]` -> `textures/vram_compression/import_etc2_astc=true` in `project.godot` AND **`compress/mode=2`** (`VRAM Compressed` / KTX2) in Godot `.import` files. Use ETC1S for Albedo/ORM and UASTC (`high_quality=true`) for `NormalGL` and sharp UI assets.
* **Explicit LOD Hierarchy:** Hero vehicles, characters, and track props MUST define explicit **`LOD0` / `LOD1` / `LOD2`** mesh hierarchy levels to preserve silhouette fidelity up close while cutting mid/far-distance vertex cost on mobile GPUs.
* **Real-Time Lighting Budget:** Maximum **1** real-time shadow-casting **`DirectionalLight3D`** (**2 cascades**, shadow atlas **`<= 2048`**). Secondary local lights run with `shadow_enabled = false` or pre-baked `LightmapGI`.

---

## 4. Android 3D Technical Floor & v1.1 `export_presets.cfg` 3-Preset Standard

* **Engine Baseline:** Godot `4.7.2-stable` (MIT), Mobile Vulkan renderer (`mobile`, optional `gl_compatibility` fallback for ultra-low-end hardware).
* **3D Physics:** **Jolt Physics** (default in Godot 4.6+). Never use `ConcavePolygonShape3D` on dynamic `RigidBody3D` nodes; use primitives (`BoxShape3D`, `SphereShape3D`, `CapsuleShape3D`) or simplified `ConvexPolygonShape3D`.
* **Performance & Reliability Targets:**
  * Frame rate: steady **60 FPS** on mid-range `arm64-v8a` Android devices.
  * Crash rate: **`< 1.0%`** (below Google Play's `1.09%` bad-behavior threshold).
  * Startup stutter mitigation: enable Godot Shader Baker + warm up core shaders and `GPUParticles3D` during the splash/loading scene.

### Mandatory v1.1 `export_presets.cfg` 3-Preset Standard

`export_presets.cfg` MUST define exactly three distinct Android presets with **zero secrets or placeholder strings committed to Git**:

| Preset | Name | `use_gradle_build` | `export_format` | `min_sdk` / `target_sdk` | Architecture & Network Security | `keystore/release*` in Git |
|---|---|---|---|---|---|---|
| `[preset.0]` | **`Android Debug APK`** | `false` | `0` (APK) | `""` / `""` (must be empty for non-Gradle `--export-debug`) | `arm64-v8a=true`, `uses_cleartext_traffic=false`, `permissions/internet=false` | `""` (all 3 empty) |
| `[preset.1]` | **`Android Release APK`** | `true` | `0` (APK) | `"26"` / `"35"` | `arm64-v8a=true`, `uses_cleartext_traffic=false`, `permissions/internet=false` | `""` (injected in CI only, then shredded) |
| `[preset.2]` | **`Android Release AAB`** | `true` | `1` (AAB) | `"26"` / `"35"` | `arm64-v8a=true`, `uses_cleartext_traffic=false`, `permissions/internet=false` | `""` (injected in CI only, then shredded) |

* **JDK Pinning:** Always pin GitHub Actions Java toolchain to **Temurin JDK 17** (JDK 21 breaks Godot 4 Android Gradle exports).
* **MASVS v2 Hardening:** `allowBackup=false`, `usesCleartextTraffic=false`, release `debuggable=false`, verified APK Signature Scheme v2/v3 via `apksigner`, and zero unnecessary dangerous permissions.

### Polygon, Texture & Draw-Call Budgets

| Element | Target Budget | Hard Cap (CI / QA) |
|---|---|---|
| Total visible frame | `<= 50,000 tris` | `80,000 tris` |
| Hero character / player vehicle (`LOD0`) | `2,500 – 4,500 tris` | `6,000 tris` (`<= 35 bones`) |
| Enemy / NPC (`LOD0`) | `800 – 1,500 tris` | `2,500 tris` |
| Static prop / modular tile (`LOD0`) | `100 – 500 tris` | `800 tris` |
| Draw calls per frame | `<= 60` | `100` |
| PBR textures (Power-of-Two, KTX2) | `512×512` – `1024×1024` | `2 MB` per texture |
| HDRI skyboxes (`Poly Haven` CC0) | `1024×512` / `2048×1024` | `8 MB` (`Radiance Size: 128–256`) |
| Particle sprites | `128×128` – `256×256` | `2 MB` |
| 3D Model Format | Binary `.glb` (glTF 2.0) + `LOD0/LOD1/LOD2` | `5 MB` per `.glb` (no `.fbx`/`.blend`/`.obj`/`.psd`/`.tif`) |

* **Instancing Rule:** All repeated terrain rocks, structural pillars, prisms, and projectiles MUST use `MultiMeshInstance3D`.

---

## 5. Security Assurance & Zero-Trust Spatial Office Governance

* **Machine-Generated Assurance Contract:** Room 06 generates `build/qa/SECURITY_ASSURANCE_REPORT.json` strictly conforming to `docs/SECURITY_ASSURANCE_REPORT.schema.json` (JSON Schema Draft 2020-12), covering:
  * `asset_optical_gate` (sRGB `30–240`, `tonemap_mode=4` AgX, camera `vFOV 42–48°` / boost `<= 52°`, `NormalGL`+ORM+KTX2, `LOD0..2`, max 1 shadow `DirectionalLight3D`),
  * `ci_supply_chain` (40-char GitHub Actions SHA pinning, binary SHA-256 verification, CycloneDX/SPDX SBOM, SLSA provenance),
  * `masvs_v2` (`allowBackup`, `usesCleartextTraffic`, `debuggable`, APK Sig v2/v3, permissions),
  * `agentic_asi` (fail-closed lane gate, JSON schema validity, `0-PII`, `OWASP ASI06` hygiene),
  * `tests`, `apk_artifact`, and explicit `disconnected_items` / `unverified_items` arrays.
* **Zero-Trust Spatial Office (`docs/virtual_office.html`):** Self-contained, zero-CDN architectural command console enforcing strict CSP (`default-src 'none'`), DOM-safe rendering (`document.createElement` + `textContent` only), `FileReader` (`readAsArrayBuffer` + `TextDecoder`) local artifact inspection, read-only GitHub REST API telemetry with in-memory-only PAT, and explicit `DISCONNECTED` / `NOT_RUN` / `UNVERIFIED` states.

---

## 6. Mobile UX & Anti-Template UI Rules

* **Thumb-First Controls:** Design for one-thumb portrait or two-thumb landscape ergonomics with zero mouse-hover dependencies.
* **Safe Area:** Respect notches, punch-hole cameras, and system gesture bars via `DisplayServer.get_display_safe_area()`.
* **Localization:** All user-facing strings use Godot `TranslationServer` keys (minimum `en` + `hu`).
* **Anti-Toy Visual Discipline:** Use restrained, physically grounded surface materials and high-contrast precision instrument typography for HUDs. No generic floating SaaS cards, neon-slop glows, or unstyled default Godot theme buttons in release builds.

---

## 7. 4-Phase Game Production Pipeline

1. **Phase 1 — 1-Page GDD & Contracts (`docs/GDD.md`, Schemas, Spatial Office):** Lock 1-sentence core loop, 1:1 metric optical PBR rules, CC0 photogrammetry sources, and Zero-Lie JSON schemas.
2. **Phase 2 — Playable 3D Vertical Slice (Debug APK):** Complete 1:1 metric level with AgX tonemapping, `NormalGL`+ORM+KTX2 PBR materials, `LOD0/LOD1/LOD2` `.glb` assets, `35–50 mm` portrait camera, tuned Jolt physics, touch controls, and automated `"Android Debug APK"` build.
3. **Phase 3 — Content, Audio & Polish:** Multi-time-of-day atmospheric lighting passes, procedural/CC0 `.ogg` audio, safe-area HUD polish, local `0-PII` persistence, HU/EN localization, and device frame-time profiling.
4. **Phase 4 — QA Assurance Gate & Release:** Full Room 06 `SECURITY_ASSURANCE_REPORT.json` sign-off, signed `"Android Release APK"` (GitHub Release / Obtainium) + `"Android Release AAB"` (Google Play Internal Testing via explicit human `STOP-GATE` trigger).
