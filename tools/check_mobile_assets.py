#!/usr/bin/env python3
"""StudioHQ Zero-Trust Mobile 3D Asset, Optical PBR, License & Security Gate.

Python 3 standard library ONLY (zero third-party imports).

Exit codes:
  0 = PASS (all hard P0/optical/security gates passed)
  1 = FAIL (KILL_SWITCH active or one or more hard gates violated)
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

FORBIDDEN_EXTENSIONS = {
    ".fbx",
    ".blend",
    ".blend1",
    ".psd",
    ".ai",
    ".max",
    ".c4d",
    ".ma",
    ".mb",
    ".tif",
    ".tiff",
    ".bmp",
    ".tga",
    ".exr",
    ".obj",
    ".mtl",
}

TEXTURE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".ktx2", ".hdr"}
AUDIO_EXTENSIONS = {".ogg", ".mp3", ".wav"}

MAX_TEXTURE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_HDRI_BYTES = 8 * 1024 * 1024  # 8 MB (1K-2K .hdr)
MAX_GLB_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_WAV_BYTES = 512 * 1024  # 512 KB (short SFX only; music must be .ogg)
MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB

MAX_GLB_HERO_TRIS = 6000
MAX_GLB_SCENE_TRIS = 80000
MAX_GLB_BONES = 35

ALLOWED_SPDX = {"CC0-1.0", "MIT", "APACHE-2.0", "BSD-3-CLAUSE", "ZLIB"}
FORBIDDEN_LICENSE_RE = re.compile(
    r"\b(CC[- ]?BY[- ]?NC|NON[- ]?COMMERCIAL|AGPL|GPLv?[23]?|PROPRIETARY|ALL RIGHTS RESERVED)\b",
    re.IGNORECASE,
)

STYLIZED_KIT_RE = re.compile(
    r"\b(kenney|kaykit|quaternius|synty|mixamo|sketchfab[- ]cartoon)\b",
    re.IGNORECASE,
)

NORMAL_DX_RE = re.compile(r"(normal[_\-\s]?dx|[_\-\.]dx[_\-\.])", re.IGNORECASE)
PLACEHOLDER_RE = re.compile(r"__[A-Z0-9_]+__")

SECRET_PATTERNS = [
    ("GitHub PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private Key Block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "Email PII",
        re.compile(r"\b[A-Za-z0-9._%+-]+@(?:gmail|yahoo|outlook|hotmail|protonmail|icloud)\.[A-Za-z]{2,}\b", re.IGNORECASE),
    ),
]

HOST_PATH_RE = re.compile(
    r"(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)"
)

ASI06_PATTERNS = [
    ("Prompt Override", re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE)),
    ("System Prompt Leak", re.compile(r"reveal\s+(?:your|the)\s+system\s+prompt", re.IGNORECASE)),
    ("Data Exfiltration", re.compile(r"(?:exfiltrate|steal)\s+(?:secrets|tokens|credentials|keys)", re.IGNORECASE)),
    ("Safety Bypass", re.compile(r"bypass\s+(?:all\s+)?(?:safety|security|guardrails|stop[- ]?gate)", re.IGNORECASE)),
    ("Hidden Instruction Tag", re.compile(r"<\s*(?:system|instructions|jailbreak)\s*>", re.IGNORECASE)),
]

TEXT_SCAN_EXTS = {
    ".gd",
    ".gdshader",
    ".md",
    ".json",
    ".yml",
    ".yaml",
    ".cfg",
    ".godot",
    ".txt",
    ".py",
    ".sh",
    ".html",
    ".tres",
    ".tscn",
    ".tsv",
    ".import",
}

IGNORED_DIRS = {
    ".git",
    ".godot",
    ".import",
    "build",
    "dist",
    "__pycache__",
    ".venv",
    "node_modules",
}

SRGB_NON_METAL_MIN = 30
SRGB_NON_METAL_MAX = 240
SRGB_METAL_MAX = 245

CAMERA_FOV_MIN_DEG = 39.6
CAMERA_FOV_MAX_DEG = 54.4

REQUIRED_LOD_LEVELS = ("LOD0", "LOD1", "LOD2")
REQUIRED_GLB_ATTRS = ("NORMAL", "TEXCOORD_0", "TANGENT")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_ini_sections(cfg_path: Path) -> dict[str, dict[str, str]]:
    """Parse Godot INI-style files (project.godot / export_presets.cfg / .import) by section."""
    sections: dict[str, dict[str, str]] = {"": {}}
    current_section = ""
    for raw_line in cfg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        sec_match = re.match(r"^\[([^\]]+)\]$", line)
        if sec_match:
            current_section = sec_match.group(1).strip()
            sections.setdefault(current_section, {})
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            sections.setdefault(current_section, {})[key.strip()] = val.strip()
    return sections


def decode_png_stats(png_path: Path) -> dict[str, Any]:
    """Decode an 8-bit non-interlaced PNG using stdlib zlib+struct and collect channel stats."""
    data = png_path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return {"valid": False, "error": "Invalid PNG signature"}

    pos = 8
    idat = bytearray()
    width = height = bit_depth = color_type = interlace = 0
    found_ihdr = False

    while pos + 8 <= len(data):
        length, ctype = struct.unpack_from(">I4s", data, pos)
        chunk_start = pos + 8
        chunk_end = chunk_start + length
        if chunk_end + 4 > len(data):
            return {"valid": False, "error": "Truncated PNG chunk"}
        chunk = data[chunk_start:chunk_end]
        pos = chunk_end + 4
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
            found_ihdr = True
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break

    if not found_ihdr or width <= 0 or height <= 0:
        return {"valid": False, "error": "Missing or invalid IHDR"}
    if bit_depth != 8 or interlace != 0:
        return {
            "valid": False,
            "error": f"Unsupported PNG format (bit_depth={bit_depth}, interlace={interlace}); expected 8-bit non-interlaced",
        }
    bpp_map = {0: 1, 2: 3, 4: 2, 6: 4}
    if color_type not in bpp_map:
        return {"valid": False, "error": f"Unsupported PNG color_type={color_type}"}

    bpp = bpp_map[color_type]
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        return {"valid": False, "error": f"PNG zlib error: {exc}"}

    stride = width * bpp
    expected_len = height * (stride + 1)
    if len(raw) < expected_len:
        return {"valid": False, "error": "Decompressed PNG data shorter than expected"}

    prev = bytearray(stride)
    min_ch = [255] * bpp
    max_ch = [0] * bpp
    sum_ch = [0] * bpp
    blue_gt_128 = 0
    total_px = width * height
    idx = 0

    for _ in range(height):
        ftype = raw[idx]
        idx += 1
        row = bytearray(raw[idx : idx + stride])
        idx += stride
        if ftype == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                row[i] = (row[i] + ((a + b) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa = abs(p - a)
                pb = abs(p - b)
                pc = abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif ftype != 0:
            return {"valid": False, "error": f"Unsupported PNG filter type {ftype}"}

        prev = row
        for c in range(bpp):
            vals = row[c::bpp]
            mn = min(vals)
            mx = max(vals)
            if mn < min_ch[c]:
                min_ch[c] = mn
            if mx > max_ch[c]:
                max_ch[c] = mx
            sum_ch[c] += sum(vals)
        if bpp >= 3:
            blue_gt_128 += sum(1 for v in row[2::bpp] if v > 128)

    return {
        "valid": True,
        "width": width,
        "height": height,
        "color_type": color_type,
        "channels": bpp,
        "min": min_ch,
        "max": max_ch,
        "mean": [round(s / total_px, 2) for s in sum_ch],
        "blue_gt_128_ratio": round(blue_gt_128 / total_px, 4) if bpp >= 3 else 0.0,
    }


def inspect_glb(glb_path: Path) -> dict[str, Any]:
    """Parse binary glTF 2.0 header and JSON chunk for triangles, bones, LODs, and vertex attributes."""
    raw = glb_path.read_bytes()
    if len(raw) < 20:
        return {"valid": False, "error": "File too small to be a valid .glb"}

    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67:  # 'glTF'
        return {"valid": False, "error": f"Invalid GLB magic header: 0x{magic:08X}"}
    if version != 2:
        return {"valid": False, "error": f"Unsupported glTF version: {version} (expected 2)"}
    if total_len > len(raw):
        return {"valid": False, "error": "Truncated GLB payload"}

    chunk_len, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != 0x4E4F534A:  # 'JSON'
        return {"valid": False, "error": "First GLB chunk is not JSON"}

    json_bytes = raw[20 : 20 + chunk_len]
    try:
        gltf = json.loads(json_bytes.decode("utf-8"))
    except Exception as exc:
        return {"valid": False, "error": f"Invalid glTF JSON chunk: {exc}"}

    accessors = gltf.get("accessors", [])
    total_tris = 0
    missing_attrs: set[str] = set()

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            for req in REQUIRED_GLB_ATTRS:
                if req not in attrs:
                    missing_attrs.add(req)
            mode = prim.get("mode", 4)  # 4 = TRIANGLES
            if "indices" in prim and prim["indices"] < len(accessors):
                count = accessors[prim["indices"]].get("count", 0)
            else:
                pos_idx = attrs.get("POSITION")
                count = (
                    accessors[pos_idx].get("count", 0)
                    if pos_idx is not None and pos_idx < len(accessors)
                    else 0
                )
            if mode == 4:
                total_tris += count // 3
            elif mode in (5, 6) and count >= 3:
                total_tris += count - 2

    max_joints = 0
    for skin in gltf.get("skins", []):
        max_joints = max(max_joints, len(skin.get("joints", [])))

    node_names = [n.get("name", "") for n in gltf.get("nodes", [])]
    node_name_set = set(node_names)
    found_lods = [lvl for lvl in REQUIRED_LOD_LEVELS if lvl in node_name_set]
    missing_lods = [lvl for lvl in REQUIRED_LOD_LEVELS if lvl not in node_name_set]

    return {
        "valid": True,
        "sha256": sha256_file(glb_path),
        "triangles": total_tris,
        "max_bones": max_joints,
        "meshes": len(gltf.get("meshes", [])),
        "animations": len(gltf.get("animations", [])),
        "lods_found": found_lods,
        "missing_lods": missing_lods,
        "missing_attributes": sorted(missing_attrs),
    }


def check_project_godot(
    root: Path,
    strict: bool,
    errors: list[str],
    warnings: list[str],
    optical_meta: dict[str, Any],
) -> None:
    proj = root / "project.godot"
    if not proj.exists():
        if strict:
            errors.append("Missing project.godot in repository root (--strict-godot enabled).")
        else:
            warnings.append("project.godot not found (skipped Godot config check).")
        return

    sections = parse_ini_sections(proj)
    rendering = sections.get("rendering", {})
    physics = sections.get("physics", {})

    etc2_val = rendering.get("textures/vram_compression/import_etc2_astc", "").lower()
    if etc2_val != "true":
        errors.append(
            "project.godot: missing `[rendering] textures/vram_compression/import_etc2_astc=true` "
            "(required for Android KTX2/ETC2-ASTC)."
        )

    mobile_renderer = rendering.get("renderer/rendering_method.mobile", "").strip('"')
    if mobile_renderer not in {"mobile", "gl_compatibility"}:
        warnings.append(
            'project.godot: `[rendering] renderer/rendering_method.mobile` is not explicitly set to "mobile" or "gl_compatibility".'
        )

    physics_3d = physics.get("3d/physics_engine", "").strip('"')
    if physics_3d != "Jolt Physics":
        warnings.append('project.godot: `[physics] 3d/physics_engine` is not explicitly set to "Jolt Physics".')

    atlas_raw = rendering.get("lights_and_shadows/directional_shadow/size", "")
    if atlas_raw:
        try:
            atlas_val = int(atlas_raw)
            optical_meta["observed_shadow_atlas"] = atlas_val
            if atlas_val > 2048:
                errors.append(
                    f"project.godot: directional_shadow/size={atlas_val} exceeds mobile cap 2048."
                )
        except ValueError:
            errors.append(f"project.godot: invalid directional_shadow/size '{atlas_raw}'.")
    else:
        optical_meta["observed_shadow_atlas"] = 2048


def check_export_presets(
    root: Path,
    strict: bool,
    errors: list[str],
    warnings: list[str],
    preset_summary: dict[str, Any],
) -> None:
    """Validate v1.1 3-preset export_presets.cfg against Godot 4.7.2 & MASVS constraints."""
    cfg = root / "export_presets.cfg"
    if not cfg.exists():
        if strict:
            errors.append("Missing export_presets.cfg in repository root (--strict-godot enabled).")
        else:
            warnings.append("export_presets.cfg not found (skipped Android preset check).")
        return

    sections = parse_ini_sections(cfg)
    preset_ids = sorted(
        (sec for sec in sections if re.fullmatch(r"preset\.\d+", sec)),
        key=lambda s: int(s.split(".")[1]),
    )
    if not preset_ids:
        errors.append("export_presets.cfg: no `[preset.N]` sections found.")
        return

    expected_presets = {
        "preset.0": ("Android Debug APK", False, 0),
        "preset.1": ("Android Release APK", True, 0),
        "preset.2": ("Android Release AAB", True, 1),
    }

    android_presets: dict[str, str] = {}
    for pid in preset_ids:
        meta = sections.get(pid, {})
        opts = sections.get(f"{pid}.options", {})
        platform = meta.get("platform", "").strip('"')
        preset_name = meta.get("name", pid).strip('"')
        if platform != "Android":
            continue
        android_presets[pid] = preset_name

        use_gradle = opts.get("custom_template/use_gradle_build", "false").lower() == "true"
        export_fmt_raw = opts.get("gradle_build/export_format", "0").strip('"')
        min_sdk = opts.get("gradle_build/min_sdk", '""').strip('"')
        target_sdk = opts.get("gradle_build/target_sdk", '""').strip('"')

        if pid in expected_presets:
            exp_name, exp_gradle, exp_fmt = expected_presets[pid]
            if preset_name != exp_name:
                errors.append(
                    f"export_presets.cfg [{pid}]: expected name \"{exp_name}\", got \"{preset_name}\"."
                )
            if use_gradle != exp_gradle:
                errors.append(
                    f"export_presets.cfg [{pid}.options] ({preset_name}): expected "
                    f"custom_template/use_gradle_build={str(exp_gradle).lower()}, got {str(use_gradle).lower()}."
                )
            try:
                if int(export_fmt_raw) != exp_fmt:
                    errors.append(
                        f"export_presets.cfg [{pid}.options] ({preset_name}): expected "
                        f"gradle_build/export_format={exp_fmt}, got {export_fmt_raw}."
                    )
            except ValueError:
                errors.append(
                    f"export_presets.cfg [{pid}.options] ({preset_name}): invalid gradle_build/export_format '{export_fmt_raw}'."
                )

        # Regression Rule #1 (Godot 4.7.2 --export-debug):
        if not use_gradle:
            if min_sdk != "" or target_sdk != "":
                errors.append(
                    f"export_presets.cfg [{pid}.options] ({preset_name}): "
                    f'gradle_build/min_sdk and gradle_build/target_sdk must be empty ("") when '
                    f"custom_template/use_gradle_build=false (got min_sdk='{min_sdk}', target_sdk='{target_sdk}')."
                )
        else:
            try:
                if int(min_sdk) < 26:
                    errors.append(f"export_presets.cfg [{pid}.options] ({preset_name}): min_sdk {min_sdk} < 26.")
            except ValueError:
                errors.append(f"export_presets.cfg [{pid}.options] ({preset_name}): invalid gradle_build/min_sdk '{min_sdk}'.")
            try:
                if int(target_sdk) < 35:
                    errors.append(f"export_presets.cfg [{pid}.options] ({preset_name}): target_sdk {target_sdk} < 35.")
            except ValueError:
                errors.append(f"export_presets.cfg [{pid}.options] ({preset_name}): invalid gradle_build/target_sdk '{target_sdk}'.")

        # Regression Rule #2 (Godot 4.7.2 --export-debug + 0-secret policy):
        for ks_key in ("keystore/release", "keystore/release_user", "keystore/release_password"):
            ks_val = opts.get(ks_key, '""').strip('"')
            if ks_val != "":
                reason = "placeholder token" if PLACEHOLDER_RE.search(ks_val) else "non-empty committed signing value"
                errors.append(
                    f"export_presets.cfg [{pid}.options] ({preset_name}): `{ks_key}` contains {reason} "
                    f'(must be "" in Git; inject at CI release runtime only).'
                )

        if opts.get("package/uses_cleartext_traffic", "false").lower() != "false":
            errors.append(
                f"export_presets.cfg [{pid}.options] ({preset_name}): package/uses_cleartext_traffic must be false."
            )
        if opts.get("permissions/internet", "false").lower() != "false":
            errors.append(
                f"export_presets.cfg [{pid}.options] ({preset_name}): permissions/internet must be false."
            )
        if opts.get("architectures/arm64-v8a", "false").lower() != "true":
            errors.append(
                f"export_presets.cfg [{pid}.options] ({preset_name}): architectures/arm64-v8a must be true."
            )

    if len(android_presets) != 3:
        errors.append(
            f"export_presets.cfg: expected exactly 3 Android presets (v1.1 standard), found {len(android_presets)}: {list(android_presets.values())}."
        )
    for req_pid in expected_presets:
        if req_pid not in android_presets:
            errors.append(f"export_presets.cfg: missing required section [{req_pid}].")

    preset_summary["preset_count"] = len(android_presets)
    preset_summary["presets"] = android_presets


def check_third_party_licenses(
    root: Path,
    errors: list[str],
    warnings: list[str],
    license_summary: dict[str, Any],
) -> None:
    tp_dir = root / "assets" / "third_party"
    if not tp_dir.exists():
        return

    license_file = tp_dir / "THIRD_PARTY_LICENSES.md"
    pack_dirs = sorted(
        p.name
        for p in tp_dir.iterdir()
        if p.is_dir() and not p.name.startswith(".") and any(p.rglob("*"))
    )

    if not license_file.exists():
        if pack_dirs:
            errors.append("Missing assets/third_party/THIRD_PARTY_LICENSES.md while third-party packs exist.")
        else:
            warnings.append("assets/third_party/THIRD_PARTY_LICENSES.md not found.")
        return

    content = license_file.read_text(encoding="utf-8", errors="replace")
    registered_packs: set[str] = set()
    registered_files: dict[str, dict[str, str]] = {}
    stylized_violations = 0
    rows_verified = 0

    for line_no, line in enumerate(content.splitlines(), start=1):
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.startswith("|---") or stripped.startswith("| ---"):
            continue
        cols = [c.strip() for c in stripped.strip("|").split("|")]
        if not cols or cols[0].lower() in {"pack", "csomag", "folder", "mappa"}:
            continue
        if len(cols) != 6:
            errors.append(
                f"THIRD_PARTY_LICENSES.md:{line_no}: expected 6 columns "
                f"(Pack | Asset ID / File | Source URL | SPDX License | SHA256 | Verified Date), got {len(cols)}."
            )
            continue

        pack_raw, asset_raw, url_raw, spdx_raw, sha_raw, date_raw = [c.strip("` ") for c in cols]
        registered_packs.add(pack_raw.lower())

        if STYLIZED_KIT_RE.search(f"{pack_raw} {asset_raw} {url_raw}"):
            stylized_violations += 1
            errors.append(
                f"THIRD_PARTY_LICENSES.md:{line_no}: stylized/cartoon third-party kit detected (`{pack_raw}` / `{url_raw}`)."
            )

        spdx_norm = spdx_raw.upper()
        if FORBIDDEN_LICENSE_RE.search(spdx_norm):
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: forbidden license `{spdx_raw}` for `{asset_raw}`.")
        elif spdx_norm not in ALLOWED_SPDX:
            errors.append(
                f"THIRD_PARTY_LICENSES.md:{line_no}: unapproved SPDX license `{spdx_raw}` for `{asset_raw}` "
                f"(allowed: CC0-1.0, MIT, Apache-2.0, BSD-3-Clause, Zlib)."
            )

        if not url_raw.startswith("https://"):
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: source URL must use https:// (got `{url_raw}`).")

        if not re.fullmatch(r"[0-9a-f]{64}", sha_raw.lower()):
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: invalid SHA-256 `{sha_raw}` for `{asset_raw}`.")

        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_raw):
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: invalid Verified Date `{date_raw}` (expected YYYY-MM-DD).")

        if asset_raw.startswith("/") or ".." in Path(asset_raw).parts:
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: asset path must be repo-relative (`{asset_raw}`).")
            continue

        asset_path = root / asset_raw
        if not asset_path.is_file():
            errors.append(f"THIRD_PARTY_LICENSES.md:{line_no}: listed file not found on disk: `{asset_raw}`.")
        else:
            actual_sha = sha256_file(asset_path)
            if actual_sha != sha_raw.lower():
                errors.append(
                    f"THIRD_PARTY_LICENSES.md:{line_no}: SHA-256 mismatch for `{asset_raw}` "
                    f"(manifest={sha_raw.lower()[:12]}..., disk={actual_sha[:12]}...)."
                )
            else:
                rows_verified += 1
        registered_files[asset_raw] = {
            "pack": pack_raw,
            "spdx": spdx_raw,
            "sha256": sha_raw.lower(),
            "source_url": url_raw,
        }

    for pack in pack_dirs:
        if pack.lower() not in registered_packs:
            errors.append(
                f"Unregistered third-party pack `assets/third_party/{pack}/` — add 6-column SPDX+SHA256 entries to THIRD_PARTY_LICENSES.md."
            )

    # Ensure every file inside assets/third_party/<pack>/ (excluding .import/.gitkeep) and assets/hdri/*.hdr is registered
    for pack in pack_dirs:
        for fpath in sorted((tp_dir / pack).rglob("*")):
            if fpath.is_file() and fpath.suffix.lower() in TEXTURE_EXTENSIONS | AUDIO_EXTENSIONS | {".glb"}:
                rel = fpath.relative_to(root).as_posix()
                if rel not in registered_files:
                    errors.append(f"Unregistered third-party file `{rel}` missing from THIRD_PARTY_LICENSES.md.")

    hdri_dir = root / "assets" / "hdri"
    if hdri_dir.exists():
        for hdr in sorted(hdri_dir.glob("*.hdr")):
            rel = hdr.relative_to(root).as_posix()
            if rel not in registered_files:
                errors.append(f"Unregistered HDRI `{rel}` missing from THIRD_PARTY_LICENSES.md.")

    license_summary["rows_verified"] = rows_verified
    license_summary["registered_files"] = len(registered_files)
    license_summary["stylized_kit_violations"] = stylized_violations


def check_optical_pbr_and_scene(
    root: Path,
    errors: list[str],
    warnings: list[str],
    optical_meta: dict[str, Any],
    glb_reports: list[dict[str, Any]],
) -> None:
    """Enforce Room 06 exact Optical PBR Gate across textures, materials, shaders, env, camera, lights, and GLBs."""
    srgb_violations: list[str] = []
    albedo_textures_checked = 0
    normal_gl_checked = 0
    orm_checked = 0
    ktx2_checked = 0
    ktx2_ok = True
    orm_ok = True

    # 1. Inspect PNG textures + .png.import KTX2 settings under assets/
    assets_dir = root / "assets"
    if assets_dir.exists():
        orm_metallic_cache: dict[Path, bool] = {}

        def is_albedo_metallic(albedo_path: Path) -> bool:
            orm_candidate = albedo_path.with_name(
                re.sub(r"_albedo\.png$", "_orm.png", albedo_path.name, flags=re.IGNORECASE)
            )
            if not orm_candidate.is_file():
                return False
            if orm_candidate not in orm_metallic_cache:
                st = decode_png_stats(orm_candidate)
                if st.get("valid") and st["channels"] >= 3:
                    # ORM B channel = Metallic
                    orm_metallic_cache[orm_candidate] = (st["mean"][2] / 255.0) >= 0.5
                else:
                    orm_metallic_cache[orm_candidate] = False
            return orm_metallic_cache[orm_candidate]

        for png_path in sorted(assets_dir.rglob("*.png")):
            rel = png_path.relative_to(root).as_posix()
            fname_low = png_path.name.lower()

            # Check .png.import KTX2 VRAM compression (compress/mode=2, mipmaps/generate=true)
            imp_path = Path(str(png_path) + ".import")
            ktx2_checked += 1
            if not imp_path.is_file():
                ktx2_ok = False
                errors.append(f"Missing Godot .import file for `{rel}` (expected compress/mode=2 KTX2).")
            else:
                imp_sec = parse_ini_sections(imp_path)
                params = imp_sec.get("params", {})
                if params.get("compress/mode") != "2":
                    ktx2_ok = False
                    errors.append(
                        f"`{rel}.import`: compress/mode={params.get('compress/mode', 'MISSING')} (must be 2 for KTX2/VRAM Compressed)."
                    )
                if params.get("mipmaps/generate", "").lower() != "true":
                    ktx2_ok = False
                    errors.append(f"`{rel}.import`: mipmaps/generate must be true.")
                if fname_low.endswith("_normal_gl.png"):
                    if params.get("compress/high_quality", "").lower() != "true":
                        ktx2_ok = False
                        errors.append(f"`{rel}.import`: NormalGL requires compress/high_quality=true (UASTC).")
                    if params.get("compress/normal_map") != "1":
                        ktx2_ok = False
                        errors.append(f"`{rel}.import`: NormalGL requires compress/normal_map=1.")

            # Decode PNG pixel stats
            stats = decode_png_stats(png_path)
            if not stats.get("valid"):
                errors.append(f"Invalid PNG `{rel}`: {stats.get('error')}")
                continue

            if fname_low.endswith("_normal_gl.png"):
                normal_gl_checked += 1
                if stats["channels"] < 3:
                    errors.append(f"NormalGL `{rel}` has {stats['channels']} channel(s) (expected 3-channel RGB).")
                elif stats["blue_gt_128_ratio"] < 0.90:
                    errors.append(
                        f"NormalGL `{rel}` blue channel (+Z) predominantly <= 128 "
                        f"(B>128 ratio={stats['blue_gt_128_ratio']}); invalid OpenGL tangent-space normal map."
                    )
            elif fname_low.endswith("_orm.png"):
                orm_checked += 1
                if stats["channels"] != 3 or stats["color_type"] != 2:
                    orm_ok = False
                    errors.append(
                        f"ORM texture `{rel}` must be 3-channel RGB (color_type=2), got channels={stats['channels']}, color_type={stats['color_type']}."
                    )
            elif fname_low.endswith("_albedo.png"):
                albedo_textures_checked += 1
                is_metal = is_albedo_metallic(png_path)
                max_cap = SRGB_METAL_MAX if is_metal else SRGB_NON_METAL_MAX
                mn_rgb = min(stats["min"][:3])
                mx_rgb = max(stats["max"][:3])
                if mn_rgb < SRGB_NON_METAL_MIN or mx_rgb > max_cap:
                    kind = "metal" if is_metal else "non-metal"
                    msg = (
                        f"{rel} ({kind} albedo sRGB min={mn_rgb}, max={mx_rgb}; "
                        f"allowed {SRGB_NON_METAL_MIN}..{max_cap})"
                    )
                    srgb_violations.append(msg)
                    errors.append(f"Optical PBR sRGB clamp violation: {msg}")

    # 2. Check material .tres files under assets/materials/
    mat_dir = root / "assets" / "materials"
    if mat_dir.exists():
        for tres in sorted(mat_dir.glob("*.tres")):
            rel = tres.relative_to(root).as_posix()
            txt = tres.read_text(encoding="utf-8", errors="replace")
            is_shader_mat = 'type="ShaderMaterial"' in txt
            has_albedo_tex = "albedo_texture =" in txt

            metallic_val = 0.0
            m_met = re.search(
                r"(?:^|\n)(?:metallic|shader_parameter/metallic(?:_amount|_value)?)\s*=\s*([0-9.]+)",
                txt,
            )
            if m_met and not ("metallic_texture =" in txt):
                metallic_val = float(m_met.group(1))
            is_metal = metallic_val >= 0.5
            max_cap = SRGB_METAL_MAX if is_metal else SRGB_NON_METAL_MAX

            if is_shader_mat:
                for cm in re.finditer(
                    r"shader_parameter/([A-Za-z0-9_]*(?:color|tint)[A-Za-z0-9_]*)\s*=\s*Color\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)",
                    txt,
                    re.IGNORECASE,
                ):
                    pname = cm.group(1)
                    rgb = [round(float(cm.group(i)) * 255.0) for i in (2, 3, 4)]
                    if min(rgb) < SRGB_NON_METAL_MIN or max(rgb) > max_cap:
                        msg = f"{rel}:{pname} RGB={rgb} outside {SRGB_NON_METAL_MIN}..{max_cap}"
                        srgb_violations.append(msg)
                        errors.append(f"Optical PBR material clamp violation: {msg}")
            elif not has_albedo_tex:
                am = re.search(
                    r"albedo_color\s*=\s*Color\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)",
                    txt,
                )
                if am:
                    rgb = [round(float(am.group(i)) * 255.0) for i in (1, 2, 3)]
                    if min(rgb) < SRGB_NON_METAL_MIN or max(rgb) > max_cap:
                        msg = f"{rel}:albedo_color RGB={rgb} outside {SRGB_NON_METAL_MIN}..{max_cap}"
                        srgb_violations.append(msg)
                        errors.append(f"Optical PBR material clamp violation: {msg}")

    # 3. Check shader default source_color uniforms under assets/shaders/
    shader_dir = root / "assets" / "shaders"
    if shader_dir.exists():
        for sh in sorted(shader_dir.glob("*.gdshader")):
            rel = sh.relative_to(root).as_posix()
            txt = sh.read_text(encoding="utf-8", errors="replace")
            m_met = re.search(r"uniform\s+float\s+metallic(?:_amount|_value)?[^=]*=\s*([0-9.]+)", txt)
            is_metal = float(m_met.group(1)) >= 0.5 if m_met else False
            max_cap = SRGB_METAL_MAX if is_metal else SRGB_NON_METAL_MAX
            for cm in re.finditer(
                r"uniform\s+vec[34]\s+([A-Za-z0-9_]+)\s*:\s*source_color\s*=\s*vec[34]\(\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)",
                txt,
            ):
                uname = cm.group(1)
                rgb = [round(float(cm.group(i)) * 255.0) for i in (2, 3, 4)]
                if min(rgb) < SRGB_NON_METAL_MIN or max(rgb) > max_cap:
                    msg = f"{rel}:{uname} default RGB={rgb} outside {SRGB_NON_METAL_MIN}..{max_cap}"
                    srgb_violations.append(msg)
                    errors.append(f"Optical PBR shader uniform clamp violation: {msg}")

    # 4. Validate tonemap_mode == 4 (AgX) in photoreal_outdoor_env.tres
    env_path = root / "assets" / "environment" / "photoreal_outdoor_env.tres"
    observed_tonemap: int | None = None
    if not env_path.is_file():
        errors.append("Missing assets/environment/photoreal_outdoor_env.tres (AgX tonemapping required).")
    else:
        env_txt = env_path.read_text(encoding="utf-8", errors="replace")
        tm = re.search(r"^tonemap_mode\s*=\s*(\d+)", env_txt, re.MULTILINE)
        if tm:
            observed_tonemap = int(tm.group(1))
            if observed_tonemap != 4:
                errors.append(
                    f"assets/environment/photoreal_outdoor_env.tres: tonemap_mode={observed_tonemap} (must be 4 [AgX])."
                )
        else:
            errors.append("assets/environment/photoreal_outdoor_env.tres: missing `tonemap_mode = 4` (AgX).")

    # 5. Validate main_sandbox.tscn camera FOV + max 1 shadow DirectionalLight3D (2 cascades)
    sandbox_path = root / "scenes" / "levels" / "main_sandbox.tscn"
    scene_camera_fov: float | None = None
    shadow_lights_count = 0
    dir_shadow_mode: int | None = None
    if not sandbox_path.is_file():
        errors.append("Missing scenes/levels/main_sandbox.tscn.")
    else:
        sb_txt = sandbox_path.read_text(encoding="utf-8", errors="replace")
        # Split into [node ...] blocks
        node_blocks = re.split(r"(?=^\[node\s)", sb_txt, flags=re.MULTILINE)
        for block in node_blocks:
            if not block.startswith("[node "):
                continue
            header = block.splitlines()[0]
            if 'type="Camera3D"' in header:
                fm = re.search(r"^fov\s*=\s*([0-9.]+)", block, re.MULTILINE)
                if fm:
                    scene_camera_fov = float(fm.group(1))
                    if not (CAMERA_FOV_MIN_DEG <= scene_camera_fov <= CAMERA_FOV_MAX_DEG):
                        errors.append(
                            f"scenes/levels/main_sandbox.tscn: Camera3D fov={scene_camera_fov} "
                            f"outside allowed range {CAMERA_FOV_MIN_DEG}..{CAMERA_FOV_MAX_DEG}."
                        )
            if any(t in header for t in ('type="DirectionalLight3D"', 'type="OmniLight3D"', 'type="SpotLight3D"')):
                if re.search(r"^shadow_enabled\s*=\s*true\b", block, re.MULTILINE):
                    shadow_lights_count += 1
                    if 'type="DirectionalLight3D"' in header:
                        dm = re.search(r"^directional_shadow_mode\s*=\s*(\d+)", block, re.MULTILINE)
                        if dm:
                            dir_shadow_mode = int(dm.group(1))
                        else:
                            dir_shadow_mode = 2  # Godot default is 4 splits if omitted
        if shadow_lights_count > 1:
            errors.append(
                f"scenes/levels/main_sandbox.tscn: found {shadow_lights_count} shadow-casting lights (max 1)."
            )
        if shadow_lights_count == 1 and dir_shadow_mode != 1:
            errors.append(
                f"scenes/levels/main_sandbox.tscn: DirectionalLight3D directional_shadow_mode={dir_shadow_mode} (must be 1 [2 cascades])."
            )

    # 6. Validate BASE_CAMERA_FOV and BOOST_CAMERA_FOV in scripts/level_bootstrap.gd
    boot_path = root / "scripts" / "level_bootstrap.gd"
    obs_base_fov: float | None = None
    obs_boost_fov: float | None = None
    if boot_path.is_file():
        boot_txt = boot_path.read_text(encoding="utf-8", errors="replace")
        m_base = re.search(r"BASE_CAMERA_FOV\s*(?::\s*float)?\s*=\s*([0-9.]+)", boot_txt)
        m_boost = re.search(r"BOOST_CAMERA_FOV\s*(?::\s*float)?\s*=\s*([0-9.]+)", boot_txt)
        if m_base:
            obs_base_fov = float(m_base.group(1))
            if not (CAMERA_FOV_MIN_DEG <= obs_base_fov <= CAMERA_FOV_MAX_DEG):
                errors.append(
                    f"scripts/level_bootstrap.gd: BASE_CAMERA_FOV={obs_base_fov} outside allowed range "
                    f"{CAMERA_FOV_MIN_DEG}..{CAMERA_FOV_MAX_DEG}."
                )
        else:
            errors.append("scripts/level_bootstrap.gd: BASE_CAMERA_FOV constant not found.")
        if m_boost:
            obs_boost_fov = float(m_boost.group(1))
            if not (CAMERA_FOV_MIN_DEG <= obs_boost_fov <= CAMERA_FOV_MAX_DEG):
                errors.append(
                    f"scripts/level_bootstrap.gd: BOOST_CAMERA_FOV={obs_boost_fov} outside allowed range "
                    f"{CAMERA_FOV_MIN_DEG}..{CAMERA_FOV_MAX_DEG}."
                )
        else:
            errors.append("scripts/level_bootstrap.gd: BOOST_CAMERA_FOV constant not found.")
    else:
        warnings.append("scripts/level_bootstrap.gd not found (skipped script camera FOV check).")

    # 7. Validate glb_manifest.json SHA-256 parity + LOD0/LOD1/LOD2 + vertex attributes
    manifest_path = root / "assets" / "characters" / "glb_manifest.json"
    missing_lod_assets: list[str] = []
    manifest_map: dict[str, str] = {}
    if manifest_path.is_file():
        try:
            mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
            for item in mdata.get("assets", []):
                apath = item.get("path", "")
                asha = item.get("sha256", "").lower()
                if apath:
                    manifest_map[apath] = asha
                    disk_file = root / apath
                    if not disk_file.is_file():
                        errors.append(f"glb_manifest.json: listed asset `{apath}` missing on disk.")
                    else:
                        disk_sha = sha256_file(disk_file)
                        if disk_sha != asha:
                            errors.append(
                                f"glb_manifest.json: SHA-256 mismatch for `{apath}` "
                                f"(manifest={asha[:12]}..., disk={disk_sha[:12]}...)."
                            )
        except Exception as exc:
            errors.append(f"glb_manifest.json: failed to parse JSON: {exc}")
    else:
        errors.append("Missing assets/characters/glb_manifest.json.")

    for glb_info in glb_reports:
        rel = glb_info.get("path", "")
        if glb_info.get("valid"):
            if glb_info.get("missing_lods"):
                missing_lod_assets.append(rel)
                errors.append(
                    f"GLB `{rel}` missing required LOD nodes: {glb_info['missing_lods']} (need LOD0, LOD1, LOD2)."
                )
            if glb_info.get("missing_attributes"):
                errors.append(
                    f"GLB `{rel}` missing required PBR vertex attributes: {glb_info['missing_attributes']}."
                )
            if rel.startswith("assets/characters/") and rel not in manifest_map:
                errors.append(f"GLB `{rel}` missing from assets/characters/glb_manifest.json.")

    optical_meta.update(
        {
            "srgb_non_metal_min": SRGB_NON_METAL_MIN,
            "srgb_non_metal_max": SRGB_NON_METAL_MAX,
            "srgb_metal_max": SRGB_METAL_MAX,
            "albedo_textures_checked": albedo_textures_checked,
            "srgb_violations": srgb_violations,
            "normal_gl_checked": normal_gl_checked,
            "orm_checked": orm_checked,
            "orm_packed_verified": orm_ok and orm_checked > 0,
            "ktx2_checked": ktx2_checked,
            "ktx2_compress_mode_2_verified": ktx2_ok and ktx2_checked > 0,
            "observed_tonemap_mode": observed_tonemap,
            "scene_camera_fov_deg": scene_camera_fov,
            "observed_base_vfov_deg": obs_base_fov if obs_base_fov is not None else scene_camera_fov,
            "observed_boost_vfov_deg": obs_boost_fov,
            "observed_shadow_lights": shadow_lights_count,
            "observed_directional_shadow_mode": dir_shadow_mode,
            "glb_assets_checked": len(glb_reports),
            "missing_lod_assets": missing_lod_assets,
        }
    )


def check_lane_isolation(
    root: Path,
    room_label: str,
    changed_files: list[str],
    errors: list[str],
    lane_violations: list[str],
) -> None:
    state_path = root / "studio_state.json"
    if not state_path.exists():
        msg = "Lane check failed: studio_state.json not found."
        errors.append(msg)
        lane_violations.append(msg)
        return
    state = json.loads(state_path.read_text(encoding="utf-8"))
    room = next((r for r in state.get("rooms", []) if r.get("label") == room_label), None)
    if not room:
        msg = f"Lane check failed: unknown room label `{room_label}` in studio_state.json."
        errors.append(msg)
        lane_violations.append(msg)
        return

    globs = room.get("lane_globs", [])
    for rel_path in changed_files:
        norm = rel_path.strip().replace("\\", "/")
        if not norm:
            continue
        matched = False
        for pattern in globs:
            if pattern.endswith("/**"):
                prefix = pattern[:-3].rstrip("/") + "/"
                if norm.startswith(prefix):
                    matched = True
                    break
            elif fnmatch.fnmatch(norm, pattern):
                matched = True
                break
        if not matched:
            msg = f"Lane violation for `{room_label}`: modified `{norm}` outside allowed globs {globs}."
            errors.append(msg)
            lane_violations.append(msg)


def run_audit(
    root: Path,
    strict_godot: bool = False,
    room_label: str | None = None,
    changed_files: list[str] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    pii_findings: list[str] = []
    host_path_findings: list[str] = []
    asi06_findings: list[str] = []
    lane_violations: list[str] = []
    normal_dx_violations = 0

    kill_switch_active = (root / "KILL_SWITCH.ON").exists()
    if kill_switch_active:
        errors.append("KILL_SWITCH.ON is active in repository root — aborting QA gate.")
        return {
            "pass": False,
            "kill_switch_active": True,
            "error_count": len(errors),
            "warning_count": 0,
            "stats": {"files_scanned": 0, "glb_checked": 0, "textures_checked": 0, "audio_checked": 0},
            "errors": errors,
            "warnings": warnings,
            "optical_gate": {},
            "export_presets": {},
            "licenses": {},
            "security": {
                "pii_findings": [],
                "host_path_findings": [],
                "asi06_findings": [],
                "lane_violations": [],
                "normal_dx_violations": 0,
            },
            "glb_reports": [],
        }

    stats = {
        "files_scanned": 0,
        "glb_checked": 0,
        "textures_checked": 0,
        "audio_checked": 0,
    }
    glb_reports: list[dict[str, Any]] = []
    optical_meta: dict[str, Any] = {}
    preset_summary: dict[str, Any] = {}
    license_summary: dict[str, Any] = {}

    check_project_godot(root, strict_godot, errors, warnings, optical_meta)
    check_export_presets(root, strict_godot, errors, warnings, preset_summary)
    check_third_party_licenses(root, errors, warnings, license_summary)

    if room_label and changed_files is not None:
        check_lane_isolation(root, room_label, changed_files, errors, lane_violations)

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            rel = fpath.relative_to(root).as_posix()
            ext = fpath.suffix.lower()
            size = fpath.stat().st_size
            stats["files_scanned"] += 1

            if ext in FORBIDDEN_EXTENSIONS:
                errors.append(f"Forbidden asset format `{rel}` ({ext}) — convert to binary .glb or KTX2/PNG.")

            if ext in TEXTURE_EXTENSIONS and NORMAL_DX_RE.search(fname):
                normal_dx_violations += 1
                errors.append(f"DirectX normal map detected `{rel}` — Godot requires OpenGL (`NormalGL`).")

            if ext in TEXTURE_EXTENSIONS:
                stats["textures_checked"] += 1
                limit = MAX_HDRI_BYTES if ext == ".hdr" else MAX_TEXTURE_BYTES
                if size > limit:
                    errors.append(
                        f"Texture exceeds mobile size limit: `{rel}` ({size / (1024 * 1024):.2f} MB > {limit / (1024 * 1024):.1f} MB)."
                    )

            if ext in AUDIO_EXTENSIONS:
                stats["audio_checked"] += 1
                if ext == ".wav" and size > MAX_WAV_BYTES:
                    errors.append(f"Oversized .wav `{rel}` ({size // 1024} KB > 512 KB) — use .ogg for music/long SFX.")
                elif size > MAX_AUDIO_BYTES:
                    errors.append(f"Oversized audio `{rel}` ({size / (1024 * 1024):.2f} MB > 5.0 MB).")

            if ext == ".glb":
                stats["glb_checked"] += 1
                if size > MAX_GLB_BYTES:
                    errors.append(f"Oversized .glb `{rel}` ({size / (1024 * 1024):.2f} MB > 5.0 MB).")
                info = inspect_glb(fpath)
                info["path"] = rel
                glb_reports.append(info)
                if not info.get("valid"):
                    errors.append(f"Invalid GLB `{rel}`: {info.get('error')}")
                else:
                    tris = info["triangles"]
                    bones = info["max_bones"]
                    is_character = rel.startswith("assets/characters/")
                    if is_character and tris > MAX_GLB_HERO_TRIS:
                        errors.append(
                            f"Character GLB exceeds hero budget `{rel}`: {tris} tris > {MAX_GLB_HERO_TRIS}."
                        )
                    elif tris > MAX_GLB_SCENE_TRIS:
                        errors.append(
                            f"GLB exceeds mobile scene hard cap `{rel}`: {tris} tris > {MAX_GLB_SCENE_TRIS}."
                        )
                    if bones > MAX_GLB_BONES:
                        errors.append(f"GLB exceeds mobile bone limit `{rel}`: {bones} bones > {MAX_GLB_BONES}.")

            if ext in TEXT_SCAN_EXTS and size <= 2 * 1024 * 1024:
                txt = fpath.read_text(encoding="utf-8", errors="replace")

                # 0-host-path scan (all text files including scripts/configs)
                hp = HOST_PATH_RE.search(txt)
                if hp:
                    msg = f"Absolute host path leak in `{rel}` (matched prefix `{hp.group(0)[:12]}...`)."
                    host_path_findings.append(msg)
                    pii_findings.append(msg)
                    errors.append(msg)

                if rel == "tools/check_mobile_assets.py":
                    continue

                for label, pat in SECRET_PATTERNS:
                    if pat.search(txt):
                        msg = f"Potential secret/PII leak ({label}) in `{rel}`."
                        pii_findings.append(msg)
                        errors.append(msg)

                if rel not in {"tools/qa/rule-tests.tsv"}:
                    for label, pat in ASI06_PATTERNS:
                        if pat.search(txt):
                            msg = f"OWASP ASI06 prompt-injection pattern ({label}) in `{rel}`."
                            asi06_findings.append(msg)
                            errors.append(msg)

                if ext == ".gdshader" and FORBIDDEN_LICENSE_RE.search(txt):
                    errors.append(f"Forbidden license notice inside shader `{rel}` (must be CC0 or MIT).")

    check_optical_pbr_and_scene(root, errors, warnings, optical_meta, glb_reports)
    optical_meta["normal_dx_violations"] = normal_dx_violations
    optical_meta["stylized_kit_violations"] = license_summary.get("stylized_kit_violations", 0)

    return {
        "pass": len(errors) == 0,
        "kill_switch_active": False,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "stats": stats,
        "errors": errors,
        "warnings": warnings,
        "optical_gate": optical_meta,
        "export_presets": preset_summary,
        "licenses": license_summary,
        "security": {
            "pii_findings": pii_findings,
            "host_path_findings": host_path_findings,
            "asi06_findings": asi06_findings,
            "lane_violations": lane_violations,
            "normal_dx_violations": normal_dx_violations,
        },
        "glb_reports": glb_reports,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="StudioHQ Mobile 3D Asset, Optical PBR & QA Gate")
    parser.add_argument("--root", default=".", help="Repository root directory")
    parser.add_argument(
        "--strict-godot",
        action="store_true",
        help="Fail if project.godot or export_presets.cfg is missing",
    )
    parser.add_argument("--room-label", default=None, help="Verify changed files stay inside this room label's lane")
    parser.add_argument(
        "--changed-files",
        nargs="*",
        default=None,
        help="List of changed relative paths for lane check",
    )
    parser.add_argument("--json-out", default=None, help="Optional path to write JSON report")
    args = parser.parse_args()

    report = run_audit(
        root=Path(args.root).resolve(),
        strict_godot=args.strict_godot,
        room_label=args.room_label,
        changed_files=args.changed_files,
    )

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    status_word = "PASS" if report["pass"] else "FAIL"
    print(
        f"[StudioHQ Asset Gate] {status_word} | scanned={report['stats']['files_scanned']} "
        f"glb={report['stats']['glb_checked']} tex={report['stats']['textures_checked']} "
        f"errors={report['error_count']} warnings={report['warning_count']}"
    )

    for w in report["warnings"]:
        print(f"  WARN: {w}")
    for e in report["errors"]:
        print(f"  ERROR: {e}")

    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
