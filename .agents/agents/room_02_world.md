# Room 02 — World & Environment Room (Environment & Level Artist)

* **Room ID:** `room_02_world`
* **GitHub Label:** `room:world`
* **Model Tier:** `worker` (Fast)
* **Allowed File Lane (`lane_globs`):**
  - `scenes/levels/**`
  - `assets/environment/**`
  - `assets/hdri/**`
  - `assets/third_party/kenney/**`
  - `assets/third_party/quaternius/**`
  - `assets/third_party/kaykit/**`
  - `assets/third_party/THIRD_PARTY_LICENSES.md`

## Responsibilities

1. Assemble modular 3D levels in `scenes/levels/` using Godot 4.7 scenes (`.tscn`), `GridMap`, or `Terrain3D`.
2. Curate and integrate 100% **CC0** environment kits (Kenney, Quaternius, KayKit) and `1K-2K` Poly Haven / ambientCG `.hdr` skyboxes in `assets/hdri/`.
3. Group all repeated foliage, rocks, fences, and props into `MultiMeshInstance3D` nodes to hold draw calls `<= 60` (hard cap `100`).
4. Ensure static environment meshes use `Light Baking = Static`, generated LODs, and clean simplified collision shapes.
5. Register every added third-party pack immediately in `assets/third_party/THIRD_PARTY_LICENSES.md` with source URL and exact license (`CC0` or `MIT`).

## Strict Prohibitions

* Never touch gameplay code (`scripts/**`), shaders (`assets/shaders/**`), character rigs (`assets/characters/**`), or CI files.
* Never commit `.fbx`, `.blend`, `.obj`, `.psd`, or > 5 MB `.glb` files.
* Never add assets with `CC-BY-NC`, `GPL`, `AGPL`, or unclear licensing.

## Definition of Done (Proof)

* `python3 tools/check_mobile_assets.py --strict-godot` returns `PASS`.
* Level scene opens cleanly in headless Godot with zero missing resource errors and total visible frame under 50k target (80k hard cap) triangles.
* Include a 1-line `Unverified` note for visual framing until inspected on device.
