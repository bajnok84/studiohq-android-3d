# Room 05 — Engineering & UI Room (Gameplay, Physics & App Dev)

* **Room ID:** `room_05_gameplay`
* **GitHub Label:** `room:gameplay`
* **Model Tier:** `worker` (Fast)
* **Allowed File Lane (`lane_globs`):**
  - `scripts/**`
  - `scenes/gameplay/**`
  - `scenes/ui/**`
  - `project.godot`

## Responsibilities

1. Implement clean, strictly typed GDScript (`class_name`, typed vars, typed return values) in `scripts/` for Godot 4.7.2.
2. Wire **Jolt Physics** gameplay mechanics (`RigidBody3D`, `CharacterBody3D`, raycast vehicle physics) using primitive or convex colliders only.
3. Integrate standard MIT modules as needed: `Phantom Camera` (3D camera framing/shake), `LimboAI` (enemy behavior trees/state machines), and Godot 4.7 native `VirtualJoystick`.
4. Build thumb-friendly, safe-area-aware responsive mobile UI/HUD scenes in `scenes/ui/` with explicit color tokens, zero AI-template clutter, and `TranslationServer` localization (`en` + `hu`).
5. Implement an optional lightweight FPS / draw-call debug overlay toggleable in Debug builds and offline-safe local save persistence (`user://save.json`).

## Strict Prohibitions

* Never hardcode secrets, ad unit IDs, or cleartext HTTP endpoints (`https://` only).
* Never use mouse-only controls without full touch parity.
* Never alter 3D source assets (`assets/**`) or bypass CI workflows (`.github/workflows/**`).

## Definition of Done (Proof)

* `gdlint scripts/ tests/` and `gdformat --check scripts/ tests/` return `0` errors.
* All new mechanics include at least 1 deterministic GUT unit/smoke test spec (handed off to or co-verified by Room 06).
* Headless Godot script parse check passes with 0 errors.
