#!/usr/bin/env bash
# StudioHQ Room 06 — Full Headless Zero-Trust QA, Optical PBR, MASVS v2, SBOM & APK Gate
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
cd "${REPO_ROOT}"

BUILD_TOOLS_DIR="${ANDROID_BUILD_TOOLS_DIR:-/opt/android-sdk/build-tools/35.0.0}"
APK_REL="build/android/StudioHQ-debug.apk"
QA_REL="build/qa"
mkdir -p "${QA_REL}" "build/android"

echo "============================================================"
echo "  StudioHQ Room 06 — Zero-Trust QA & Android Release Gate"
echo "============================================================"

echo "[1/12] Checking KILL_SWITCH.ON..."
if [ -f "KILL_SWITCH.ON" ]; then
  echo "FAIL: KILL_SWITCH.ON is active. Aborting QA pipeline."
  exit 1
fi
echo "PASS: KILL_SWITCH.ON not present."

echo "[2/12] Validating studio_state.json (Draft 2020-12 + FormatChecker)..."
python3 - <<'PY'
import json
import jsonschema

with open("studio_state.schema.json", encoding="utf-8") as fh:
    schema = json.load(fh)
with open("studio_state.json", encoding="utf-8") as fh:
    state = json.load(fh)
jsonschema.Draft202012Validator.check_schema(schema)
validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
validator.validate(state)
print("PASS: studio_state.json matches studio_state.schema.json (Draft 2020-12 + FormatChecker)")
PY

echo "[3/12] Running Mobile 3D Optical PBR, License, Preset & Security Gate..."
python3 tools/check_mobile_assets.py \
  --strict-godot \
  --room-label room:qa \
  --changed-files .github/workflows/android-build.yml tests/run_tests.gd tools/check_mobile_assets.py export_presets.cfg tools/qa/run_full_qa.sh \
  --json-out "${QA_REL}/qa_asset_report.json"

# Negative fail-closed lane-gate self-test (must reject out-of-lane file!)
if python3 tools/check_mobile_assets.py --room-label room:qa --changed-files scripts/game_manager.gd >/dev/null 2>&1; then
  echo "FAIL: Lane-isolation negative test failed to reject out-of-lane file!"
  exit 1
fi
echo "PASS: Fail-closed lane isolation positive + negative tests verified."

echo "[4/12] Running gdlint and gdformat --check on scripts/ and tests/..."
gdlint scripts/ tests/
gdformat --check scripts/ tests/
echo "PASS: gdlint and gdformat clean."

echo "[5/12] Running Godot 4.7.2 headless import..."
IMPORT_LOG="${QA_REL}/godot_import.log"
godot --headless --quit --import . 2>&1 | tee "${IMPORT_LOG}"
if grep -E "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${IMPORT_LOG}" >/dev/null; then
  echo "FAIL: Godot import produced ERROR lines (see ${IMPORT_LOG})."
  grep -nE "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${IMPORT_LOG}"
  exit 1
fi
echo "PASS: Godot headless import clean (0 ERROR lines)."

echo "[6/12] Running headless automated test suite (tests/run_tests.gd)..."
TEST_LOG="${QA_REL}/godot_tests.log"
godot --headless --path . --script res://tests/run_tests.gd 2>&1 | tee "${TEST_LOG}"
if grep -E "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${TEST_LOG}" >/dev/null; then
  echo "FAIL: Headless test run produced Godot ERROR lines (see ${TEST_LOG})."
  grep -nE "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${TEST_LOG}"
  exit 1
fi
echo "PASS: Headless test suite passed with 0 Godot ERROR lines."

echo "[7/12] Exporting Android Debug APK via Godot 4.7.2..."
EXPORT_LOG="${QA_REL}/godot_export.log"
rm -f "${APK_REL}" "${APK_REL}.idsig"
godot --headless --path . --export-debug "Android Debug APK" "${APK_REL}" 2>&1 | tee "${EXPORT_LOG}"
if [ ! -s "${APK_REL}" ]; then
  echo "FAIL: Android Debug APK was not created at ${APK_REL}."
  exit 1
fi
if grep -E "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${EXPORT_LOG}" >/dev/null; then
  echo "FAIL: Godot Android export produced ERROR lines (see ${EXPORT_LOG})."
  grep -nE "(^ERROR:|SCRIPT ERROR:|Parse Error:)" "${EXPORT_LOG}"
  exit 1
fi
echo "PASS: Exported ${APK_REL} with 0 ERROR lines."

echo "[8/12] Verifying APK signature via apksigner..."
APKSIGNER_LOG="${QA_REL}/apksigner_debug.log"
"${BUILD_TOOLS_DIR}/apksigner" verify --verbose --print-certs "${APK_REL}" 2>&1 | tee "${APKSIGNER_LOG}"

echo "[9/12] Inspecting APK badging & AndroidManifest.xml (MASVS v2)..."
BADGING_LOG="${QA_REL}/apk_badging.txt"
XMLTREE_LOG="${QA_REL}/apk_manifest_xmltree.txt"
"${BUILD_TOOLS_DIR}/aapt2" dump badging "${APK_REL}" > "${BADGING_LOG}"
"${BUILD_TOOLS_DIR}/aapt2" dump xmltree "${APK_REL}" --file AndroidManifest.xml > "${XMLTREE_LOG}"
grep -E "^(package:|minSdkVersion:|targetSdkVersion:|application-label:|launchable-activity:|native-code:|uses-feature:)" "${BADGING_LOG}" || true

echo "[10/12] Generating build/android/SHA256SUMS.txt..."
(cd build/android && sha256sum StudioHQ-debug.apk > SHA256SUMS.txt)
cat build/android/SHA256SUMS.txt

echo "[11/12] Generating CycloneDX SBOM & Draft 2020-12 SECURITY_ASSURANCE_REPORT.json..."
python3 tools/qa/generate_security_report.py \
  --root . \
  --asset-report "${QA_REL}/qa_asset_report.json" \
  --test-log "${TEST_LOG}" \
  --apksigner-log "${APKSIGNER_LOG}" \
  --manifest-xmltree "${XMLTREE_LOG}" \
  --apk-path "${APK_REL}" \
  --sbom-out "${QA_REL}/sbom.cdx.json" \
  --report-out "${QA_REL}/SECURITY_ASSURANCE_REPORT.json" \
  --lane-gate-status PASS \
  --lane-room-label room:qa \
  --build-variant debug

echo "[12/12] Verifying 0 absolute host paths across QA & release artifacts..."
python3 - <<'PY'
import re, sys
from pathlib import Path

pat = re.compile(r"(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)")
targets = [
    Path("build/qa/qa_asset_report.json"),
    Path("build/qa/sbom.cdx.json"),
    Path("build/qa/SECURITY_ASSURANCE_REPORT.json"),
    Path("build/android/SHA256SUMS.txt"),
]
bad = []
for t in targets:
    txt = t.read_text(encoding="utf-8", errors="replace")
    m = pat.search(txt)
    if m:
        bad.append(f"{t}: matched {m.group(0)}")
if bad:
    for b in bad:
        print(f"FAIL: host path leak -> {b}", file=sys.stderr)
    sys.exit(1)
print("PASS: 0 absolute host paths in qa_asset_report.json, sbom.cdx.json, SECURITY_ASSURANCE_REPORT.json, SHA256SUMS.txt")
PY

APK_SIZE_BYTES=$(stat -c%s "${APK_REL}")
APK_SIZE_HUMAN=$(du -h "${APK_REL}" | cut -f1)
APK_SHA256=$(sha256sum "${APK_REL}" | awk '{print $1}')

echo "============================================================"
echo "  ALL 12 STUDIOHQ QA GATES PASSED"
echo "  APK Path:   ${APK_REL}"
echo "  APK Size:   ${APK_SIZE_HUMAN} (${APK_SIZE_BYTES} bytes)"
echo "  APK SHA256: ${APK_SHA256}"
echo "  SBOM:       ${QA_REL}/sbom.cdx.json"
echo "  Report:     ${QA_REL}/SECURITY_ASSURANCE_REPORT.json"
echo "============================================================"
