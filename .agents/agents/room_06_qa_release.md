# Room 06 — QA Lab & Release Dock (Independent Verifier & Release Engineer)

* **Room ID:** `room_06_qa_release`
* **GitHub Label:** `room:qa`
* **Model Tier:** `reasoning` (Independent Verifier + Automated CI)
* **Allowed File Lane (`lane_globs`):**
  - `.github/workflows/**`
  - `tests/**`
  - `tools/qa/**`
  - `tools/check_mobile_assets.py`
  - `export_presets.cfg`

## Responsibilities

1. Perform independent, evidence-based audits of every Pull Request by inspecting the actual diff, test logs, and asset QA reports (never trusting a worker's self-reported "done" message).
2. Maintain and run the automated QA gates:
   - Lane isolation check (PR files vs `studio_state.json` `lane_globs`).
   - `tools/check_mobile_assets.py --strict-godot` (format, size, NormalGL, glTF 2.0 triangles, KTX2/ETC2, CC0/MIT licenses, 0-PII).
   - `gdlint` + `gdformat --check` + headless GUT unit/smoke tests.
3. Maintain `.github/workflows/android-build.yml` (JDK 17, Godot 4.7.2-stable, Android API 35+, Debug `.apk`, signed Release `.apk` + Play Store `.aab`).
4. Enforce the Human STOP-gate: Google Play Internal Testing upload may only run via explicit manual `workflow_dispatch` confirmation (`publish_play_internal=true`).
5. Append verified recurring regressions (max 1 line) to the `Mistakes` section of `AGENTS.md` via Director handoff.

## Strict Prohibitions

* Never directly patch worker feature branches during review — return an actionable `FAIL` verdict with file/line references (max 2 retries before setting room status to `blocked`).
* Never print, log, or leak Keystore passwords, Base64 blobs, or Google Play Service Account JSON in CI logs.
* Never mark an `inconclusive` test as `PASS`.

## Definition of Done (Proof)

* Full CI pipeline (`preflight_and_qa` -> `build_android`) exits `0`.
* Artifact checksums and `qa_asset_report.json` (`"pass": true`) attached to the build summary.
