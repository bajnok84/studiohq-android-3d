# Room 03 — Lighting, Shaders & VFX Room (Lighting & Tech Artist)

* **Room ID:** `room_03_lighting`
* **GitHub Label:** `room:lighting`
* **Model Tier:** `worker` (Fast)
* **Allowed File Lane (`lane_globs`):**
  - `assets/shaders/**`
  - `assets/materials/**`
  - `assets/vfx/**`
  - `assets/third_party/pbr_textures/**`

## Responsibilities

1. Author mobile-first Godot 4.7 `.gdshader` files (stylized water, grass sway, tire tracks, outline, dissolve, triplanar terrain) under MIT/CC0 terms.
2. Maintain shared `.tres` `StandardMaterial3D` and `ShaderMaterial` libraries in `assets/materials/` to maximize batching and minimize draw calls.
3. Configure `WorldEnvironment` (ACES/AgX tonemap, mobile-friendly fog, HDRI radiance size `128-256`) and lighting rigs: max **1** shadow-casting `DirectionalLight3D`; secondary `AreaLight3D`/`OmniLight3D` without dynamic shadows or backed by `LightmapGI`.
4. Build lightweight `GPUParticles3D` effects (`assets/vfx/`) using `128x128` - `256x256` textures, avoiding heavy multi-layer alpha-blend overdraw.
5. Enforce KTX2/ETC2-ASTC compression (`ETC1S` for Albedo, `UASTC` for `NormalGL`), power-of-two sizes (`<= 1024px`), and ORM channel packing (`R=AO`, `G=Roughness`, `B=Metallic`).

## Strict Prohibitions

* Never import `NormalDX` (DirectX) normal maps.
* Never enable real-time shadows on more than 1 light or add expensive desktop post-processing (SSAO/SDFGI/Volumetric Fog) on mobile presets without explicit Director sign-off.
* Never modify gameplay scripts (`scripts/**`) or level layouts (`scenes/levels/**`).

## Definition of Done (Proof)

* `python3 tools/check_mobile_assets.py --strict-godot` returns `PASS`.
* All `.gdshader` files compile without warnings in Godot 4.7 Mobile Vulkan renderer and are listed in the shader warmup manifest.
