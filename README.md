# StudioHQ — Solar Drift 3D (0-Cost Android 3D Optical PBR Studio)

**StudioHQ** is a cloud-first, 0-cost, commercial-safe (**CC0-1.0 / MIT / Apache-2.0 / BSD-3-Clause / Zlib**) 6-room autonomous studio for shipping **60 FPS Android 3D** games on **Godot `4.7.2-stable`** (Mobile Vulkan + Jolt Physics + `AgX` optical PBR).

**Active Vertical Slice — Solar Drift 3D (`com.studiohq.solardrift3d`):**
A portrait (`1080×1920`) 1:1 metric (`1u = 1m`) one-thumb 3D hover-racer built to a strict **0% cartoon / human-eye optical PBR** baseline (`AgX` `tonemap_mode=4`, `35–50 mm` portrait camera `vFOV 42°–48°` / boost `<= 52°`, dielectric Albedo clamped to sRGB `30–240`, `NormalGL` + ORM + KTX2 VRAM compression, explicit `LOD0/LOD1/LOD2`, in-memory PCM audio synthesis, and `HU + EN` localization).

## Key Studio Contracts & Documents

| File | Purpose |
|---|---|
| `STUDIO_BIBLE.md` | Non-negotiable P0 gates (`0-PII`, `0-Cost`, license firewall), optical PBR floor, and v1.1 3-preset Android export standard |
| `AGENTS.md` | Multi-agent separation of duties, fail-closed lane boundaries, 5-Line Brief contract, and Mistakes Ledger |
| `docs/GDD.md` | 1-Page Game Design Document for **Solar Drift 3D** (core loop, calibrated PBR materials, budgets, roadmap) |
| `docs/SECURITY_ASSURANCE_REPORT.schema.json` | Strict Draft 2020-12 JSON Schema for Room 06 `build/qa/SECURITY_ASSURANCE_REPORT.json` |
| `docs/virtual_office.html` | Zero-Trust, zero-CDN, CSP-hardened **Architectural Spatial Office Command Center** |
| `studio_state.json` & `studio_state.schema.json` | Draft 2020-12 schema-validated live studio telemetry & fail-closed lane-isolation registry |

---

## 1. The 6-Room Virtual Office Architecture (Fail-Closed Lanes)

Every agent or contributor works strictly inside one room's exclusive `lane_globs` (enforced by CI on every PR). Direct pushes to `main` and unverified external publishing are forbidden.

| Room | Department | GitHub Label | Model Tier | Exclusive File Lane (`lane_globs`) | Scope |
|---|---|---|---|---|---|
| **01** | Director's Office | `room:director` | `reasoning` | `docs/**`, `AGENTS.md`, `STUDIO_BIBLE.md`, `studio_state.json`, `studio_state.schema.json`, `README.md` | Contracts, schemas, GDD, Zero-Trust Spatial Office UI |
| **02** | World & Environment | `room:world` | `worker` | `scenes/levels/**`, `assets/environment/**`, `assets/hdri/**`, `assets/third_party/polyhaven/**`, `assets/third_party/ambientcg/**`, `assets/third_party/THIRD_PARTY_LICENSES.md` | 1:1 metric `main_sandbox.tscn`, `AgX` `solar_canyon_env.tres`, `MultiMeshInstance3D` canyons, CC0 photogrammetry registry |
| **03** | Lighting, Shaders & VFX | `room:lighting` | `worker` | `assets/shaders/**`, `assets/materials/**`, `assets/vfx/**`, `assets/third_party/pbr_textures/**` | sRGB `30–240` PBR materials, `NormalGL` + ORM + KTX2 (`compress/mode=2`), Mobile Vulkan shaders & VFX |
| **04** | 3D Character & Animation | `room:3d-anim` | `worker` | `assets/characters/**`, `assets/animations/**`, `tools/glb_pipeline/**` | `LOD0/LOD1/LOD2` glTF 2.0 `.glb` pipeline (`solar_craft`, `energy_prism`, `barrier_gate`, `boost_arch`) |
| **05** | Engineering & UI | `room:gameplay` | `worker` | `scripts/**`, `scenes/gameplay/**`, `scenes/ui/**`, `project.godot` | Jolt Physics loop, `35–50 mm` portrait camera (`vFOV 42°–48°` / boost `<= 52°`), `AudioSynth`, `I18nStrings`, safe-area HUD |
| **06** | QA Lab & Release Dock | `room:qa` | `reasoning+ci` | `.github/workflows/**`, `tests/**`, `tools/qa/**`, `tools/check_mobile_assets.py`, `export_presets.cfg` | Optical/asset/preset gate, headless tests, v1.1 3-preset APK/AAB CI, `SECURITY_ASSURANCE_REPORT.json` |

### Frozen Wave 1/3 Optical PBR Baseline (0% Cartoon)

| Parameter | Enforced Standard |
|---|---|
| Metric Scale | `1u = 1m` (`-Z` forward, `+Y` up) |
| CC0 PBR Asset Sources | **Poly Haven** & **ambientCG** photogrammetry (`CC0-1.0`) only — zero cartoon/toy kits |
| Tonemapper | `WorldEnvironment` `tonemap_mode = 4` (`AgX`) |
| Portrait Camera Optics | `35–50 mm` FF equivalent (`vFOV 42°–48°` baseline; boost `<= 52°`) |
| Non-Metal Albedo Clamp | Strictly **sRGB `30–240`** (zero crushed blacks, clipped whites, or neon slop) |
| Texture Format | OpenGL **`NormalGL`** + channel-packed **ORM** (`R=AO, G=Roughness, B=Metallic`) + **KTX2** (`compress/mode=2`) |
| Shadow Lighting Budget | Max **1** shadow-casting `DirectionalLight3D` (2 cascades, shadow atlas `<= 2048`) |
| Mesh Detail Hierarchy | Explicit **`LOD0` / `LOD1` / `LOD2`** levels on hero & track `.glb` models |

---

## 2. Local Headless Build & QA Commands

Run all commands from the repository root (repo-relative paths only). Requires **Godot `4.7.2-stable`**, **OpenJDK 17** (`JAVA_HOME` — JDK 21 breaks Godot 4 Android Gradle exports), **Android SDK API 35 / Build-Tools 35.0.0**, **Node.js 22+**, and **Python 3.12** (`jsonschema`, `gdtoolkit==4.*`, `numpy`, `pillow`).

### 2.1 Validate Draft 2020-12 Schemas & Studio State

```bash
python3 -c '
import json, jsonschema
for schema_path in ["studio_state.schema.json", "docs/SECURITY_ASSURANCE_REPORT.schema.json"]:
    schema = json.load(open(schema_path))
    jsonschema.Draft202012Validator.check_schema(schema)
state_schema = json.load(open("studio_state.schema.json"))
jsonschema.Draft202012Validator(state_schema, format_checker=jsonschema.FormatChecker()).validate(json.load(open("studio_state.json")))
print("SCHEMAS + STUDIO_STATE PASS")
'
```

### 2.2 Mobile Asset, Optical, License, glTF 2.0 & Lane Gate

```bash
mkdir -p build/qa
python3 tools/check_mobile_assets.py --strict-godot --json-out build/qa/qa_asset_report.json
```

PR lane-isolation verification (example for Room 01):

```bash
python3 tools/check_mobile_assets.py --strict-godot \
  --room-label room:director \
  --changed-files docs/GDD.md docs/SECURITY_ASSURANCE_REPORT.schema.json docs/virtual_office.html AGENTS.md STUDIO_BIBLE.md studio_state.json studio_state.schema.json README.md
```

### 2.3 GDScript Lint & Format Check

```bash
gdlint scripts/ tests/
gdformat --check scripts/ tests/
```

### 2.4 Headless Godot Import & Automated Test Suite

```bash
godot --headless --quit --import .
godot --headless --path . --script res://tests/run_tests.gd
```

### 2.5 Headless Android Export & Signing Verification (v1.1 3-Preset Standard)

```bash
mkdir -p build/android
godot --headless --export-debug "Android Debug APK" build/android/StudioHQ-debug.apk
apksigner verify --print-certs build/android/StudioHQ-debug.apk
aapt2 dump badging build/android/StudioHQ-debug.apk | head -n 10
```

Release presets (`"Android Release APK"` and `"Android Release AAB"`) keep `keystore/release*=""` in Git and receive signing credentials strictly in CI from GitHub Secrets, shredded immediately after export.

### 2.6 Full One-Command QA Pipeline

```bash
bash tools/qa/run_full_qa.sh
```

---

## 3. Zero-Trust Spatial Office (`docs/virtual_office.html`)

Open `docs/virtual_office.html` over a local static server (for automatic same-origin loading of `../studio_state.json`, `../build/qa/qa_asset_report.json`, and `../build/qa/SECURITY_ASSURANCE_REPORT.json`) or directly from disk via the built-in `FileReader` (`readAsArrayBuffer` + `TextDecoder`) local artifact loader:

* **Zero Fallback / Zero Lie:** Absent or offline artifacts render explicit `DISCONNECTED` / `NOT_RUN` / `UNVERIFIED` badges — never synthetic metrics or manual checkboxes.
* **Read-Only GitHub Ops:** Queries `https://api.github.com` (`pulls`, `actions/runs`, `releases/latest`) with an optional **in-memory-only** PAT (never persisted to browser storage) and surfaces exact HTTP / `RATE_LIMITED` / `DISCONNECTED` statuses.
* **Strict Browser Security:** Enforces locked-down CSP (`default-src 'none'`), DOM-safe construction (`document.createElement` + `textContent`), `Set`-allowlisted CSS classes, HTTPS `github.com`-only URL validation, and zero `<form>` elements.

---

## 4. GitHub Actions CI, Supply Chain & Safety Guardrails

Defined in `.github/workflows/android-build.yml` (**StudioHQ Android 3D QA & Build**):

1. **Job 1 — `Room 06 — Pre-Flight, Lane & Asset QA Gate`:** Enforces `KILL_SWITCH.ON`, validates `studio_state.json`, runs `tools/check_mobile_assets.py --strict-godot` with fail-closed PR lane isolation, runs `gdlint`/`gdformat`, and emits `build/qa/qa_asset_report.json`.
2. **Job 2 — `Room 06 — JDK 17 + Godot 4.7.2 Android APK & AAB`:** Pins **Temurin JDK 17**, runs headless `--import .` and automated tests, exports `"Android Debug APK"` (and on release trigger with secrets: `"Android Release APK"` + `"Android Release AAB"`, then shreds temporary keystores), and emits `build/qa/SECURITY_ASSURANCE_REPORT.json` (`PASS` / `PASS_LOCAL_DISCONNECTED` / `FAIL`).
3. **Human `STOP-GATE`:** Google Play Internal Testing upload only runs on explicit human `workflow_dispatch` confirmation (`publish_play_internal=true`).
4. **Emergency Kill Switch:** Create an empty root file `KILL_SWITCH.ON` or set repository variable `STUDIO_KILL_SWITCH=ON` to halt all automated workflows immediately.
