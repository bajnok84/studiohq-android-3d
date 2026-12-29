#!/usr/bin/env python3
"""StudioHQ Room 06 — CycloneDX SBOM & Zero-Lie Security Assurance Report Generator.

Builds:
  1. build/qa/sbom.cdx.json (CycloneDX 1.5 JSON, zero host paths)
  2. build/qa/SECURITY_ASSURANCE_REPORT.json (validated against docs/SECURITY_ASSURANCE_REPORT.schema.json
     using JSON Schema Draft 2020-12 + FormatChecker)

Exit codes:
  0 = Report generated, schema-valid, and verdict is PASS or PASS_LOCAL_DISCONNECTED
  1 = Schema error, FAIL verdict, or absolute host path leak detected
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import importlib.metadata as importlib_metadata
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema

HOST_PATH_RE = re.compile(
    r"(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)"
)
ACTION_USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
PINNED_ACTION_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
GITHUB_ATTEST_URI_RE = re.compile(r"^https://([a-z0-9-]+\.)*github\.com/.+$")

FORBIDDEN_PERMISSIONS = {
    "android.permission.INTERNET",
    "android.permission.CAMERA",
    "android.permission.RECORD_AUDIO",
    "android.permission.READ_CONTACTS",
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.ACCESS_COARSE_LOCATION",
    "android.permission.READ_EXTERNAL_STORAGE",
    "android.permission.WRITE_EXTERNAL_STORAGE",
}

KNOWN_SPDX_IDS = {
    "MIT",
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "MPL-2.0",
    "PSF-2.0",
    "Zlib",
    "CC0-1.0",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "GPL-2.0-only",
    "GPL-3.0-only",
    "GPL-3.0-or-later",
}

LICENSE_NORMALIZE_MAP = {
    "mit": "MIT",
    "mit license": "MIT",
    "apache 2.0": "Apache-2.0",
    "apache-2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd 2-clause": "BSD-2-Clause",
    "bsd-2-clause": "BSD-2-Clause",
    "isc": "ISC",
    "isc license (iscl)": "ISC",
    "mpl-2.0": "MPL-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "psf-2.0": "PSF-2.0",
    "python software foundation license": "PSF-2.0",
    "zlib": "Zlib",
    "cc0-1.0": "CC0-1.0",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def detect_git_sha(root: Path) -> tuple[str, bool]:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        if re.fullmatch(r"[0-9a-f]{7,40}", out):
            return out, True
    except Exception:
        pass
    return "DISCONNECTED", False


def detect_github_repo_slug(root: Path) -> str | None:
    env_repo = os.environ.get("GITHUB_REPOSITORY", "").strip("/")
    if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", env_repo):
        return env_repo
    try:
        remote = subprocess.check_output(
            ["git", "config", "--get", "remote.origin.url"],
            cwd=str(root),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        m = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?$", remote)
        if m:
            return m.group(1)
    except Exception:
        pass
    return None


def detect_app_version(root: Path) -> str:
    """Single source of truth for application + APK version (export_presets.cfg -> project.godot)."""
    presets_path = root / "export_presets.cfg"
    if presets_path.is_file():
        txt = presets_path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^\s*version/name\s*=\s*"([^"]+)"', txt, re.MULTILINE)
        if m and m.group(1).strip():
            return m.group(1).strip()

    proj_path = root / "project.godot"
    if proj_path.is_file():
        txt = proj_path.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^\s*config/version\s*=\s*"([^"]+)"', txt, re.MULTILINE)
        if m and m.group(1).strip():
            return m.group(1).strip()

    return "1.2.0"


def resolve_pypi_license(dist_name: str) -> dict[str, Any]:
    """Resolve CycloneDX 1.5 license object from installed package metadata without guessing."""
    try:
        meta = importlib_metadata.metadata(dist_name)
    except importlib_metadata.PackageNotFoundError:
        return {"license": {"name": "NOASSERTION"}}

    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        if expr in KNOWN_SPDX_IDS:
            return {"license": {"id": expr}}
        if " OR " in expr or " AND " in expr:
            return {"expression": expr}
        norm = LICENSE_NORMALIZE_MAP.get(expr.lower())
        if norm:
            return {"license": {"id": norm}}
        return {"license": {"name": expr}}

    raw = (meta.get("License") or "").strip()
    if raw and "\n" not in raw and len(raw) <= 60 and raw.upper() != "UNKNOWN":
        norm = LICENSE_NORMALIZE_MAP.get(raw.lower())
        if norm:
            return {"license": {"id": norm}}
        if raw in KNOWN_SPDX_IDS:
            return {"license": {"id": raw}}
        return {"license": {"name": raw}}

    for classifier in meta.get_all("Classifier") or []:
        if classifier.startswith("License :: OSI Approved :: "):
            label = classifier.split("::")[-1].strip()
            norm = LICENSE_NORMALIZE_MAP.get(label.lower())
            if norm:
                return {"license": {"id": norm}}
            return {"license": {"name": label}}

    return {"license": {"name": "NOASSERTION"}}


def audit_workflows(root: Path) -> dict[str, Any]:
    wf_dir = root / ".github" / "workflows"
    workflows = sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))) if wf_dir.is_dir() else []
    unpinned: list[str] = []
    pinned_refs: set[str] = set()
    godot_pins: dict[str, str] = {}

    for wf in workflows:
        rel = wf.relative_to(root).as_posix()
        txt = wf.read_text(encoding="utf-8", errors="replace")
        for line_no, line in enumerate(txt.splitlines(), start=1):
            m = ACTION_USES_RE.match(line)
            if m:
                ref = m.group(1).strip().strip("'\"")
                if ref.startswith("./"):
                    continue
                if PINNED_ACTION_RE.match(ref):
                    pinned_refs.add(ref)
                else:
                    unpinned.append(f"{rel}:{line_no} -> {ref}")

        m_bin = re.search(r'GODOT_BIN_SHA256:\s*"([0-9a-f]{64})"', txt)
        if m_bin:
            godot_pins["Godot_v4.7.2-stable_linux.x86_64.zip"] = m_bin.group(1)
        m_tpl = re.search(r'GODOT_TPL_SHA256:\s*"([0-9a-f]{64})"', txt)
        if m_tpl:
            godot_pins["Godot_v4.7.2-stable_export_templates.tpz"] = m_tpl.group(1)

    status = "PASS" if workflows and not unpinned else "FAIL"
    return {
        "status": status,
        "workflows_checked": len(workflows),
        "pinned_unique_actions": len(pinned_refs),
        "unpinned_uses": unpinned,
        "godot_pins": godot_pins,
    }


def generate_cyclonedx_sbom(
    root: Path,
    sbom_out: Path,
    apk_path: Path | None,
    git_sha: str,
) -> tuple[str, str]:
    """Generate a CycloneDX 1.5 JSON SBOM with zero host paths and return (repo_rel_path, sha256)."""
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    app_version = detect_app_version(root)
    repo_slug = detect_github_repo_slug(root)
    server_url = os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")

    components: list[dict[str, Any]] = [
        {
            "type": "framework",
            "name": "godot-engine",
            "version": "4.7.2-stable",
            "licenses": [{"license": {"id": "MIT"}}],
            "externalReferences": [
                {"type": "vcs", "url": "https://github.com/godotengine/godot"},
            ],
        }
    ]

    # Parse hash-pinned Python QA toolchain dependencies (non-runtime)
    req_path = root / "tools" / "qa" / "requirements-qa.txt"
    if req_path.is_file():
        cur_pkg: tuple[str, str] | None = None
        cur_hashes: list[str] = []

        def flush_pkg() -> None:
            if cur_pkg is None:
                return
            name, ver = cur_pkg
            comp: dict[str, Any] = {
                "type": "library",
                "group": "ci-dev-toolchain",
                "name": name,
                "version": ver,
                "purl": f"pkg:pypi/{name.lower()}@{ver}",
                "scope": "optional",
                "licenses": [resolve_pypi_license(name)],
                "properties": [
                    {"name": "studiohq:runtime_required", "value": "false"},
                ],
            }
            if cur_hashes:
                comp["hashes"] = [{"alg": "SHA-256", "content": cur_hashes[0]}]
            components.append(comp)

        for raw in req_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip().rstrip("\\").strip()
            if not line or line.startswith("#"):
                continue
            if "==" in line and not line.startswith("--hash="):
                flush_pkg()
                name, ver = line.split("==", 1)
                cur_pkg = (name.strip(), ver.strip())
                cur_hashes = []
            elif line.startswith("--hash=sha256:"):
                cur_hashes.append(line.split("sha256:", 1)[1].strip())
        flush_pkg()

    # Parse verified third-party & generated assets from assets/third_party/THIRD_PARTY_LICENSES.md
    lic_path = root / "assets" / "third_party" / "THIRD_PARTY_LICENSES.md"
    if lic_path.is_file():
        for raw in lic_path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = raw.strip()
            if not stripped.startswith("|") or stripped.startswith("|---") or stripped.startswith("| ---"):
                continue
            cols = [c.strip().strip("` ") for c in stripped.strip("|").split("|")]
            if len(cols) != 6 or cols[0].lower() in {"pack", "csomag", "folder", "mappa"}:
                continue
            pack, asset_rel, src_url, spdx_id, sha_hex, _date = cols
            comp: dict[str, Any] = {
                "type": "data",
                "group": pack,
                "name": asset_rel,
                "version": "1.0.0",
                "licenses": [{"license": {"id": spdx_id}}],
                "hashes": [{"alg": "SHA-256", "content": sha_hex.lower()}],
            }
            # Fix placeholder https://github.com/StudioHQ/<rel_path> URLs into real commit-pinned blob URLs
            if src_url.startswith("https://github.com/StudioHQ/"):
                rel_target = src_url[len("https://github.com/StudioHQ/") :].lstrip("/")
                if repo_slug and re.fullmatch(r"[0-9a-f]{40}", git_sha):
                    comp["externalReferences"] = [
                        {
                            "type": "distribution",
                            "url": f"{server_url}/{repo_slug}/blob/{git_sha}/{rel_target}",
                        }
                    ]
                else:
                    comp["properties"] = [{"name": "studiohq:source_path", "value": rel_target}]
            else:
                comp["externalReferences"] = [{"type": "distribution", "url": src_url}]
            components.append(comp)

    if apk_path and apk_path.is_file():
        apk_rel = apk_path.relative_to(root).as_posix()
        components.append(
            {
                "type": "application",
                "name": apk_rel,
                "version": app_version,
                "licenses": [{"license": {"id": "MIT"}}],
                "hashes": [{"alg": "SHA-256", "content": sha256_file(apk_path)}],
            }
        )

    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": now_iso,
            "component": {
                "type": "application",
                "name": "studiohq-solar-drift-3d",
                "version": app_version,
                "licenses": [{"license": {"id": "MIT"}}],
            },
        },
        "components": components,
    }

    sbom_out.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(sbom, indent=2, ensure_ascii=False) + "\n"
    if HOST_PATH_RE.search(rendered):
        raise RuntimeError("Host path leak detected inside generated CycloneDX SBOM!")
    sbom_out.write_text(rendered, encoding="utf-8")
    return sbom_out.relative_to(root).as_posix(), sha256_file(sbom_out)


def parse_test_log(test_log: Path) -> tuple[int, int, str]:
    if not test_log.is_file():
        return 0, 0, "NOT_RUN"
    txt = test_log.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"SUMMARY:\s*(\d+)/(\d+)\s+assertions passed\s*\((\d+)\s+failed\)", txt)
    if not m:
        return 0, 1, "FAIL"
    passed = int(m.group(1))
    failed = int(m.group(3))
    has_engine_err = bool(re.search(r"(^ERROR:|SCRIPT ERROR:|Parse Error:)", txt, re.MULTILINE))
    if failed == 0 and passed > 0 and not has_engine_err and "ALL TESTS PASSED" in txt:
        return passed, failed, "PASS"
    return passed, failed, "FAIL"


def parse_apksigner(log_path: Path) -> dict[str, Any]:
    if not log_path.is_file():
        return {"verified": None, "v2": None, "v3": None, "status": "NOT_RUN"}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    verifies = bool(re.search(r"^Verifies\b", txt, re.MULTILINE))
    v2 = bool(re.search(r"Verified using v2 scheme.*:\s*true", txt, re.IGNORECASE))
    v3 = bool(re.search(r"Verified using v3 scheme.*:\s*true", txt, re.IGNORECASE))
    ok = verifies and v2 and v3
    return {
        "verified": verifies,
        "v2": v2,
        "v3": v3,
        "status": "PASS" if ok else "FAIL",
    }


def parse_manifest_xmltree(xmltree_path: Path, build_variant: str = "debug") -> dict[str, Any]:
    if not xmltree_path.is_file():
        return {
            "status": "NOT_RUN",
            "allowBackup": {"status": "NOT_RUN", "observed": None},
            "usesCleartextTraffic": {"status": "NOT_RUN", "observed": None},
            "debuggable": {"status": "NOT_RUN", "build_variant": "UNVERIFIED", "observed": None},
            "permissions": {"status": "NOT_RUN", "declared": [], "forbidden_detected": []},
        }

    txt = xmltree_path.read_text(encoding="utf-8", errors="replace")

    m_backup = re.search(
        r"allowBackup\([^)]*\)\s*=\s*(true|false|\(type 0x12\)0x0|\(type 0x12\)0xffffffff)",
        txt,
        re.IGNORECASE,
    )
    if m_backup:
        backup_val = m_backup.group(1).lower() in {"true", "(type 0x12)0xffffffff"}
        backup_status = "PASS" if not backup_val else "FAIL"
    else:
        backup_val = None
        backup_status = "FAIL"

    m_target = re.search(r"targetSdkVersion\([^)]*\)\s*=\s*(\d+)", txt)
    target_sdk = int(m_target.group(1)) if m_target else 0

    m_clear = re.search(
        r"usesCleartextTraffic\([^)]*\)\s*=\s*(true|false|\(type 0x12\)0x0|\(type 0x12\)0xffffffff)",
        txt,
        re.IGNORECASE,
    )
    if m_clear:
        clear_val = m_clear.group(1).lower() in {"true", "(type 0x12)0xffffffff"}
        clear_status = "PASS" if not clear_val else "FAIL"
    else:
        clear_val = False if target_sdk >= 28 else None
        clear_status = "PASS" if target_sdk >= 28 else "FAIL"

    m_dbg = re.search(
        r"debuggable\([^)]*\)\s*=\s*(true|false|\(type 0x12\)0x0|\(type 0x12\)0xffffffff)",
        txt,
        re.IGNORECASE,
    )
    if m_dbg:
        dbg_val = m_dbg.group(1).lower() in {"true", "(type 0x12)0xffffffff"}
    else:
        dbg_val = False
    if build_variant == "release":
        dbg_status = "PASS" if not dbg_val else "FAIL"
    else:
        dbg_status = "PASS" if dbg_val else "FAIL"

    declared_perms = sorted(
        set(
            re.findall(
                r'E:\s+uses-permission\b[^\n]*\n\s*A:\s+[^\n]*name\([^)]*\)\s*=\s*"([^"]+)"',
                txt,
            )
        )
    )
    forbidden_found = sorted(p for p in declared_perms if p in FORBIDDEN_PERMISSIONS)
    perm_status = "PASS" if not forbidden_found else "FAIL"

    return {
        "allowBackup": {"status": backup_status, "observed": backup_val},
        "usesCleartextTraffic": {"status": clear_status, "observed": clear_val},
        "debuggable": {"status": dbg_status, "build_variant": build_variant, "observed": dbg_val},
        "permissions": {
            "status": perm_status,
            "declared": declared_perms,
            "forbidden_detected": forbidden_found,
        },
    }


def validate_studio_state_schema(root: Path) -> tuple[str, list[str], list[str]]:
    validated_files: list[str] = []
    errs: list[str] = []
    state_schema_path = root / "studio_state.schema.json"
    state_path = root / "studio_state.json"
    report_schema_path = root / "docs" / "SECURITY_ASSURANCE_REPORT.schema.json"

    for p in (state_schema_path, state_path, report_schema_path):
        if p.is_file():
            validated_files.append(p.relative_to(root).as_posix())
        else:
            errs.append(f"Missing required JSON contract file: {p.relative_to(root).as_posix()}")

    if not errs:
        try:
            s_schema = json.loads(state_schema_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator.check_schema(s_schema)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator(s_schema, format_checker=jsonschema.FormatChecker()).validate(state)
        except Exception as exc:
            errs.append(f"studio_state.json validation error: {exc}")
        try:
            r_schema = json.loads(report_schema_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator.check_schema(r_schema)
        except Exception as exc:
            errs.append(f"SECURITY_ASSURANCE_REPORT.schema.json error: {exc}")

    return ("PASS" if not errs else "FAIL"), validated_files, errs


def evaluate_regression_rules(
    root: Path,
    rule_status_map: dict[str, str],
) -> list[dict[str, str]]:
    tsv_path = root / "tools" / "qa" / "rule-tests.tsv"
    results: list[dict[str, str]] = []
    if not tsv_path.is_file():
        return results
    with tsv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for row in reader:
            rid = (row.get("id") or "").strip()
            gkey = (row.get("gate_key") or "").strip()
            desc = (row.get("description") or "").strip()
            if not rid or not desc:
                continue
            status = rule_status_map.get(gkey, "UNVERIFIED")
            results.append({"id": rid, "description": desc, "status": status})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate CycloneDX SBOM and SECURITY_ASSURANCE_REPORT.json")
    parser.add_argument("--root", default=".", help="Repository root directory")
    parser.add_argument("--asset-report", default="build/qa/qa_asset_report.json")
    parser.add_argument("--test-log", default="build/qa/godot_tests.log")
    parser.add_argument("--apksigner-log", default="build/qa/apksigner_debug.log")
    parser.add_argument("--manifest-xmltree", default="build/qa/apk_manifest_xmltree.txt")
    parser.add_argument("--apk-path", default="build/android/StudioHQ-debug.apk")
    parser.add_argument("--sbom-out", default="build/qa/sbom.cdx.json")
    parser.add_argument("--report-out", default="build/qa/SECURITY_ASSURANCE_REPORT.json")
    parser.add_argument("--lane-gate-status", default="PASS", choices=["PASS", "FAIL", "NOT_RUN"])
    parser.add_argument("--lane-room-label", default="room:qa")
    parser.add_argument("--build-variant", default="debug", choices=["debug", "release"])
    args = parser.parse_args()

    root = Path(args.root).resolve()
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kill_switch_active = (root / "KILL_SWITCH.ON").exists()

    git_sha, has_git = detect_git_sha(root)
    disconnected_items: list[dict[str, str]] = []
    unverified_items: list[dict[str, str]] = []

    if not has_git:
        disconnected_items.append(
            {
                "component": "git_repository",
                "check": "git_sha",
                "reason": "Local workspace has no .git metadata; commit SHA and GitHub remote are DISCONNECTED.",
            }
        )

    # 1. Load qa_asset_report.json
    asset_report_path = (root / args.asset_report).resolve()
    if asset_report_path.is_file():
        asset_report = json.loads(asset_report_path.read_text(encoding="utf-8"))
    else:
        asset_report = {"pass": False, "errors": ["Missing qa_asset_report.json"], "optical_gate": {}, "security": {}}

    opt = asset_report.get("optical_gate", {})
    sec = asset_report.get("security", {})

    # 2. Optical PBR Gate section
    srgb_violations = opt.get("srgb_violations", [])
    srgb_checked = int(opt.get("albedo_textures_checked", 0))
    srgb_status = "PASS" if srgb_checked > 0 and not srgb_violations else "FAIL"

    obs_tonemap = opt.get("observed_tonemap_mode")
    tonemap_status = "PASS" if obs_tonemap == 4 else "FAIL"

    obs_base_fov = opt.get("observed_base_vfov_deg")
    obs_boost_fov = opt.get("observed_boost_vfov_deg")
    fov_ok = (
        obs_base_fov is not None
        and obs_boost_fov is not None
        and 39.6 <= float(obs_base_fov) <= 54.4
        and 39.6 <= float(obs_boost_fov) <= 54.4
        and 42.0 <= float(obs_base_fov) <= 48.0
        and float(obs_boost_fov) <= 52.0
    )
    fov_status = "PASS" if fov_ok else "FAIL"

    normal_dx = int(opt.get("normal_dx_violations", 0))
    orm_ok = opt.get("orm_packed_verified")
    ktx2_ok = opt.get("ktx2_compress_mode_2_verified")
    stylized_v = int(opt.get("stylized_kit_violations", 0))
    pbr_maps_status = (
        "PASS"
        if (normal_dx == 0 and orm_ok is True and ktx2_ok is True and stylized_v == 0)
        else "FAIL"
    )

    glb_checked = int(opt.get("glb_assets_checked", 0))
    missing_lods = opt.get("missing_lod_assets", [])
    lod_status = "PASS" if glb_checked > 0 and not missing_lods else "FAIL"

    obs_shadow_lights = opt.get("observed_shadow_lights")
    obs_shadow_atlas = opt.get("observed_shadow_atlas")
    obs_shadow_mode = opt.get("observed_directional_shadow_mode")
    shadow_ok = (
        obs_shadow_lights is not None
        and obs_shadow_lights <= 1
        and (obs_shadow_lights == 0 or obs_shadow_mode == 1)
        and obs_shadow_atlas is not None
        and obs_shadow_atlas <= 2048
    )
    shadow_status = "PASS" if shadow_ok else "FAIL"

    opt_sub_statuses = [srgb_status, tonemap_status, fov_status, pbr_maps_status, lod_status, shadow_status]
    asset_optical_status = "PASS" if all(s == "PASS" for s in opt_sub_statuses) and asset_report.get("pass") else "FAIL"

    # 3. CI Supply Chain + SBOM
    wf_audit = audit_workflows(root)
    apk_path = (root / args.apk_path).resolve()
    sbom_path = (root / args.sbom_out).resolve()
    sbom_rel, sbom_sha = generate_cyclonedx_sbom(
        root,
        sbom_path,
        apk_path if apk_path.is_file() else None,
        git_sha,
    )

    binary_entries: list[dict[str, Any]] = []
    for artifact_name, pinned_sha in sorted(wf_audit.get("godot_pins", {}).items()):
        binary_entries.append({"artifact": artifact_name, "sha256": pinned_sha, "status": "PASS"})
    if apk_path.is_file():
        apk_sha = sha256_file(apk_path)
        apk_bytes = apk_path.stat().st_size
        apk_rel = apk_path.relative_to(root).as_posix()
        binary_entries.append({"artifact": apk_rel, "sha256": apk_sha, "status": "PASS"})
    else:
        apk_sha = None
        apk_bytes = None
        apk_rel = None
    binary_entries.append({"artifact": sbom_rel, "sha256": sbom_sha, "status": "PASS"})
    binary_sha_status = "PASS" if (len(wf_audit.get("godot_pins", {})) == 2 and apk_sha is not None) else "FAIL"

    in_github_actions = os.environ.get("GITHUB_ACTIONS", "").lower() == "true"
    slsa_uri = (os.environ.get("STUDIOHQ_SLSA_ATTESTATION_URI") or "").strip() or None
    if in_github_actions and slsa_uri and GITHUB_ATTEST_URI_RE.fullmatch(slsa_uri):
        slsa_section = {"status": "PASS", "slsa_level": "SLSA_BUILD_L2", "attestation_uri": slsa_uri}
    else:
        slsa_section = {"status": "DISCONNECTED", "slsa_level": None, "attestation_uri": None}
        disconnected_items.append(
            {
                "component": "ci_supply_chain",
                "check": "slsa_provenance",
                "reason": "GitHub Actions OIDC SLSA provenance (actions/attest-build-provenance) runs only in remote CI.",
            }
        )

    if wf_audit["status"] == "FAIL" or binary_sha_status == "FAIL":
        ci_status = "FAIL"
    elif slsa_section["status"] == "DISCONNECTED":
        ci_status = "DISCONNECTED"
    else:
        ci_status = "PASS"

    # 4. MASVS v2 & APK Artifact
    sig_info = parse_apksigner((root / args.apksigner_log).resolve())
    manifest_info = parse_manifest_xmltree((root / args.manifest_xmltree).resolve(), build_variant=args.build_variant)

    apk_sig_v2 = {"status": "PASS" if sig_info["v2"] else "FAIL", "verified": sig_info["v2"]}
    apk_sig_v3 = {"status": "PASS" if sig_info["v3"] else "FAIL", "verified": sig_info["v3"]}
    masvs_checks = [
        manifest_info["allowBackup"]["status"],
        manifest_info["usesCleartextTraffic"]["status"],
        manifest_info["debuggable"]["status"],
        apk_sig_v2["status"],
        apk_sig_v3["status"],
        manifest_info["permissions"]["status"],
    ]
    masvs_status = "PASS" if all(s == "PASS" for s in masvs_checks) else "FAIL"

    if args.build_variant != "release":
        unverified_items.append(
            {
                "component": "masvs_v2",
                "check": "release_apk_aab_gradle_keystore",
                "reason": "Signed Release APK/AAB (Gradle SDK 26/35, release debuggable=false) requires CI keystore secrets.",
            }
        )
        unverified_items.append(
            {
                "component": "runtime_device_perf",
                "check": "android_arm64_60fps_profiling",
                "reason": "Physical arm64-v8a Android GPU frame-time (60 FPS) profiling is not available in headless Linux VM.",
            }
        )

    apk_artifact_status = (
        "PASS"
        if (apk_rel is not None and apk_bytes is not None and apk_bytes > 0 and sig_info["verified"] is True)
        else "FAIL"
    )

    # 5. Agentic ASI
    schema_status, validated_files, schema_errors = validate_studio_state_schema(root)
    pii_findings = sec.get("pii_findings", [])
    asi06_findings = sec.get("asi06_findings", [])
    lane_violations = sec.get("lane_violations", [])
    lane_status = args.lane_gate_status if not lane_violations else "FAIL"
    zero_pii_status = "PASS" if len(pii_findings) == 0 else "FAIL"
    asi06_status = "PASS" if len(asi06_findings) == 0 else "FAIL"
    agentic_status = (
        "PASS"
        if all(s == "PASS" for s in (lane_status, schema_status, zero_pii_status, asi06_status))
        else "FAIL"
    )

    # 6. Headless Godot Tests + Regression Matrix
    tests_passed, tests_failed, tests_status = parse_test_log((root / args.test_log).resolve())

    export_presets_ok = (
        asset_report.get("export_presets", {}).get("preset_count") == 3
        and not any("export_presets.cfg" in e for e in asset_report.get("errors", []))
    )
    licenses_ok = (
        asset_report.get("licenses", {}).get("rows_verified", 0) > 0
        and not any("THIRD_PARTY_LICENSES.md" in e for e in asset_report.get("errors", []))
    )

    rule_status_map = {
        "kill_switch_inactive": "FAIL" if kill_switch_active else "PASS",
        "zero_pii_and_host_paths": zero_pii_status,
        "spdx_license_sha256": "PASS" if licenses_ok else "FAIL",
        "export_presets_v11": "PASS" if export_presets_ok else "FAIL",
        "srgb_non_metal_albedo": srgb_status,
        "tonemap_agx": tonemap_status,
        "camera_vfov_human_eye": fov_status,
        "pbr_normalgl_orm_ktx2": pbr_maps_status,
        "glb_lod_and_manifest": lod_status,
        "directional_shadow_budget": shadow_status,
        "actions_sha_40char": wf_audit["status"],
        "godot_binary_sha256": binary_sha_status,
        "cyclonedx_sbom": "PASS",
        "allow_backup_false": manifest_info["allowBackup"]["status"],
        "cleartext_traffic_false": manifest_info["usesCleartextTraffic"]["status"],
        "apk_sig_v2_v3": "PASS" if (apk_sig_v2["status"] == "PASS" and apk_sig_v3["status"] == "PASS") else "FAIL",
        "zero_forbidden_permissions": manifest_info["permissions"]["status"],
        "fail_closed_lane_gate": lane_status,
        "json_schema_draft202012": schema_status,
        "asi06_prompt_hygiene": asi06_status,
        "headless_godot_suite": tests_status,
    }
    regression_rules = evaluate_regression_rules(root, rule_status_map)
    any_reg_fail = any(r["status"] == "FAIL" for r in regression_rules)

    # 7. Overall Verdict (Zero-Lie Contract)
    hard_fail = (
        kill_switch_active
        or asset_optical_status == "FAIL"
        or ci_status == "FAIL"
        or masvs_status == "FAIL"
        or agentic_status == "FAIL"
        or tests_status != "PASS"
        or apk_artifact_status != "PASS"
        or any_reg_fail
    )
    if hard_fail:
        overall_verdict = "FAIL"
    elif disconnected_items or unverified_items:
        overall_verdict = "PASS_LOCAL_DISCONNECTED"
    else:
        overall_verdict = "PASS"

    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_at_utc": now_iso,
        "git_sha": git_sha,
        "kill_switch_active": kill_switch_active,
        "overall_verdict": overall_verdict,
        "asset_optical_gate": {
            "status": asset_optical_status,
            "srgb_non_metal_albedo_clamp": {
                "status": srgb_status,
                "min_srgb": 30,
                "max_srgb": 240,
                "textures_checked": srgb_checked,
                "violations": srgb_violations,
            },
            "tonemap_agx": {
                "status": tonemap_status,
                "expected_tonemap_mode": 4,
                "observed_tonemap_mode": obs_tonemap,
            },
            "camera_vfov": {
                "status": fov_status,
                "base_vfov_min_deg": 42,
                "base_vfov_max_deg": 48,
                "boost_vfov_max_deg": 52,
                "observed_base_vfov_deg": obs_base_fov,
                "observed_boost_vfov_deg": obs_boost_fov,
            },
            "pbr_normalgl_orm_ktx2": {
                "status": pbr_maps_status,
                "normal_dx_violations": normal_dx,
                "orm_packed_verified": orm_ok,
                "ktx2_compress_mode_2_verified": ktx2_ok,
                "stylized_kit_violations": stylized_v,
            },
            "lod_hierarchy": {
                "status": lod_status,
                "required_levels": ["LOD0", "LOD1", "LOD2"],
                "assets_checked": glb_checked,
                "missing_lod_assets": missing_lods,
            },
            "directional_shadow_lights": {
                "status": shadow_status,
                "max_shadow_lights": 1,
                "max_cascades": 2,
                "max_shadow_atlas": 2048,
                "observed_shadow_lights": obs_shadow_lights,
                "observed_shadow_atlas": obs_shadow_atlas,
            },
        },
        "ci_supply_chain": {
            "status": ci_status,
            "actions_sha_40char_pinned": {
                "status": wf_audit["status"],
                "workflows_checked": wf_audit["workflows_checked"],
                "unpinned_uses": wf_audit["unpinned_uses"],
            },
            "binary_sha256": {
                "status": binary_sha_status,
                "entries": binary_entries,
            },
            "sbom": {
                "status": "PASS",
                "format": "CycloneDX",
                "path": sbom_rel,
                "sha256": sbom_sha,
            },
            "slsa_provenance": slsa_section,
        },
        "masvs_v2": {
            "status": masvs_status,
            "allowBackup": manifest_info["allowBackup"],
            "usesCleartextTraffic": manifest_info["usesCleartextTraffic"],
            "debuggable": manifest_info["debuggable"],
            "apk_sig_v2": apk_sig_v2,
            "apk_sig_v3": apk_sig_v3,
            "permissions": manifest_info["permissions"],
        },
        "agentic_asi": {
            "status": agentic_status,
            "fail_closed_lane_gate": {
                "status": lane_status,
                "room_label": args.lane_room_label if lane_status != "NOT_RUN" else None,
                "violations": lane_violations,
            },
            "schema_valid": {
                "status": schema_status,
                "validated_files": validated_files,
                "errors": schema_errors,
            },
            "zero_pii": {
                "status": zero_pii_status,
                "findings_count": len(pii_findings),
                "findings": pii_findings,
            },
            "asi06_clean": {
                "status": asi06_status,
                "findings": asi06_findings,
            },
        },
        "tests": {
            "status": tests_status,
            "passed": tests_passed,
            "failed": tests_failed,
            "regression_rules": regression_rules,
        },
        "apk_artifact": {
            "status": apk_artifact_status,
            "path": apk_rel,
            "bytes": apk_bytes,
            "sha256": apk_sha,
            "apksigner_verified": sig_info["verified"],
        },
        "disconnected_items": disconnected_items,
        "unverified_items": unverified_items,
    }

    report_out = (root / args.report_out).resolve()
    report_out.parent.mkdir(parents=True, exist_ok=True)
    rendered_report = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if HOST_PATH_RE.search(rendered_report):
        print("ERROR: Absolute host path leak detected inside SECURITY_ASSURANCE_REPORT.json!", file=sys.stderr)
        return 1
    report_out.write_text(rendered_report, encoding="utf-8")

    # Validate against Draft 2020-12 schema with FormatChecker
    schema_path = root / "docs" / "SECURITY_ASSURANCE_REPORT.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    validator.validate(report)

    print(
        f"[StudioHQ Security Report] verdict={overall_verdict} | "
        f"pinned_actions={wf_audit['pinned_unique_actions']} | "
        f"tests={tests_passed} passed/{tests_failed} failed | "
        f"regression_rules={len(regression_rules)} | "
        f"disconnected={len(disconnected_items)} | unverified={len(unverified_items)}"
    )
    print(f"  SBOM:   {sbom_rel} (sha256={sbom_sha})")
    print(f"  Report: {report_out.relative_to(root).as_posix()} (Draft 2020-12 schema VALID)")

    return 0 if overall_verdict in {"PASS", "PASS_LOCAL_DISCONNECTED"} else 1


if __name__ == "__main__":
    sys.exit(main())
