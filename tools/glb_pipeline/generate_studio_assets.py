#!/usr/bin/env python3
"""StudioHQ Room 04 — 1:1 Metric Anti-Toy 3D GLB Pipeline (LOD0..2 & Skeletal Rig).

License: MIT / CC0-1.0 (100% procedural Python 3 + NumPy + Pillow).
Generates three deterministic, physically calibrated binary glTF 2.0 (.glb) assets:
  1. assets/characters/barrier_concrete_1m.glb  (1.00m x 0.90m x 0.60m Jersey barrier, LOD0..2)
  2. assets/characters/sensor_pylon_alu.glb     (2.40m brushed-alu telemetry/lidar pylon, LOD0..2)
  3. assets/characters/articulated_unit_rig.glb (10-bone skinned articulated inspection unit, LOD0..2)

Also writes assets/characters/glb_manifest.json with real SHA-256 hashes, per-LOD
triangle counts, bone counts, sRGB verification ranges, and 1:1 metric AABB bounds.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
CHARACTERS_DIR = REPO_ROOT / "assets" / "characters"
MANIFEST_PATH = CHARACTERS_DIR / "glb_manifest.json"
KILL_SWITCH_PATH = REPO_ROOT / "KILL_SWITCH.ON"

# Strict sRGB optical PBR albedo ceilings (Wave 1/3 frozen standard)
NON_METAL_SRGB_MIN = 30
NON_METAL_SRGB_MAX = 240
METAL_SRGB_MIN = 30
METAL_SRGB_MAX = 245

# glTF 2.0 constants
GLTF_MAGIC = 0x46546C67
GLTF_VERSION = 2
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMP_UNSIGNED_SHORT = 5123
COMP_UNSIGNED_INT = 5125
COMP_FLOAT = 5126

ARRAY_BUFFER = 34962
ELEMENT_ARRAY_BUFFER = 34963


def check_kill_switch() -> None:
    """Abort immediately if repository KILL_SWITCH.ON is present."""
    if KILL_SWITCH_PATH.exists():
        print(
            "ERROR: KILL_SWITCH.ON detected in repository root — halting GLB generation.",
            file=sys.stderr,
        )
        sys.exit(2)


# ---------------------------------------------------------------------------
# Procedural Tileable PBR Texture Synthesis (Albedo + NormalGL + Channel ORM)
# ---------------------------------------------------------------------------


def _tileable_value_noise(size: int, grid_x: int, grid_y: int, seed: int) -> np.ndarray:
    """Generate smooth periodic 2D value noise in [0, 1] of shape (size, size)."""
    rng = np.random.default_rng(seed)
    grid = rng.random((grid_y, grid_x), dtype=np.float64)

    y = np.linspace(0.0, grid_y, size, endpoint=False)
    x = np.linspace(0.0, grid_x, size, endpoint=False)
    x0 = np.floor(x).astype(np.int32) % grid_x
    y0 = np.floor(y).astype(np.int32) % grid_y
    x1 = (x0 + 1) % grid_x
    y1 = (y0 + 1) % grid_y

    fx = x - np.floor(x)
    fy = y - np.floor(y)
    # Quintic smoothstep for C2 continuity
    ux = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    uy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)

    c00 = grid[np.ix_(y0, x0)]
    c10 = grid[np.ix_(y0, x1)]
    c01 = grid[np.ix_(y1, x0)]
    c11 = grid[np.ix_(y1, x1)]

    ix0 = c00 * (1.0 - ux[None, :]) + c10 * ux[None, :]
    ix1 = c01 * (1.0 - ux[None, :]) + c11 * ux[None, :]
    return ix0 * (1.0 - uy[:, None]) + ix1 * uy[:, None]


def _tileable_fbm(size: int, octaves: list[tuple[int, int, float]], seed: int) -> np.ndarray:
    """Periodic multi-octave fBm normalized to [0, 1]."""
    acc = np.zeros((size, size), dtype=np.float64)
    w_sum = 0.0
    for idx, (gx, gy, weight) in enumerate(octaves):
        acc += weight * _tileable_value_noise(size, gx, gy, seed + idx * 97)
        w_sum += weight
    acc /= max(w_sum, 1e-8)
    lo, hi = float(acc.min()), float(acc.max())
    if hi - lo > 1e-8:
        acc = (acc - lo) / (hi - lo)
    return acc


def _height_to_normal_gl(height: np.ndarray, strength: float) -> np.ndarray:
    """Convert periodic heightfield [0, 1] to OpenGL tangent-space NormalGL uint8 RGB.

    OpenGL NormalGL convention:
      +X (red > 128) points right,
      +Y (green > 128) points up (toward top of image),
      +Z (blue > 128) points out of surface.
    """
    dh_dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5
    dh_dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5

    nx = -dh_dx * strength
    ny = dh_dy * strength  # +Y up in OpenGL tangent space (image y goes downward)
    nz = np.ones_like(height)

    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    rgb = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5], axis=-1)
    return np.clip(np.rint(rgb * 255.0), 0, 255).astype(np.uint8)


def _encode_png_rgb(arr_u8: np.ndarray) -> bytes:
    """Encode a (H, W, 3) uint8 array to deterministic PNG bytes."""
    img = Image.fromarray(arr_u8, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True, compress_level=9)
    return buf.getvalue()


@dataclass
class PBRMaterialBundle:
    name: str
    is_metal: bool
    metallic_factor: float
    roughness_factor: float
    emissive_factor: tuple[float, float, float]
    albedo_png: bytes
    normal_gl_png: bytes
    orm_png: bytes
    albedo_srgb_min: int
    albedo_srgb_max: int
    size: int = 256


def build_pbr_materials(size: int = 256) -> dict[str, PBRMaterialBundle]:
    """Synthesize physically calibrated 256x256 procedural PBR material maps."""
    materials: dict[str, PBRMaterialBundle] = {}
    yy, xx = np.mgrid[0:size, 0:size]
    u = xx / float(size)
    v = yy / float(size)

    def _pack_material(
        name: str,
        is_metal: bool,
        metallic_factor: float,
        albedo_rgb: np.ndarray,
        height: np.ndarray,
        normal_strength: float,
        ao: np.ndarray,
        roughness: np.ndarray,
        metallic_map: np.ndarray,
        emissive_factor: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> PBRMaterialBundle:
        lo = METAL_SRGB_MIN if is_metal else NON_METAL_SRGB_MIN
        hi = METAL_SRGB_MAX if is_metal else NON_METAL_SRGB_MAX
        albedo_u8 = np.clip(np.rint(albedo_rgb), lo, hi).astype(np.uint8)
        normal_u8 = _height_to_normal_gl(height, normal_strength)
        orm_u8 = np.stack(
            [
                np.clip(np.rint(ao * 255.0), 0, 255),
                np.clip(np.rint(roughness * 255.0), 0, 255),
                np.clip(np.rint(metallic_map * 255.0), 0, 255),
            ],
            axis=-1,
        ).astype(np.uint8)
        return PBRMaterialBundle(
            name=name,
            is_metal=is_metal,
            metallic_factor=metallic_factor,
            roughness_factor=1.0,
            emissive_factor=emissive_factor,
            albedo_png=_encode_png_rgb(albedo_u8),
            normal_gl_png=_encode_png_rgb(normal_u8),
            orm_png=_encode_png_rgb(orm_u8),
            albedo_srgb_min=int(albedo_u8.min()),
            albedo_srgb_max=int(albedo_u8.max()),
            size=size,
        )

    # 1. Precast Concrete (dielectric, strictly sRGB 30..240)
    c_macro = _tileable_fbm(size, [(4, 4, 0.5), (8, 8, 0.3), (16, 16, 0.2)], seed=101)
    c_grain = _tileable_fbm(size, [(32, 32, 0.55), (64, 64, 0.45)], seed=102)
    c_streak = _tileable_fbm(size, [(16, 3, 0.6), (32, 6, 0.4)], seed=103)
    # Subtle precast formwork panel groove & tie-rod dimples
    seam_v = np.exp(-((np.minimum(v, 1.0 - v) * size) ** 2) / 2.2)
    seam_h = np.exp(-((np.abs(v - 0.5) * size) ** 2) / 2.0)
    dimples = np.zeros((size, size), dtype=np.float64)
    for du, dv in [(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)]:
        dd = (u - du) ** 2 + (v - dv) ** 2
        dimples += np.exp(-dd / (0.018 ** 2))
    c_height = np.clip(0.55 * c_macro + 0.35 * c_grain - 0.14 * seam_v - 0.10 * seam_h - 0.18 * dimples, 0.0, 1.0)
    base_luma = 132.0 + 34.0 * (c_macro - 0.5) + 18.0 * (c_grain - 0.5) - 14.0 * c_streak - 22.0 * np.clip(seam_v + dimples * 0.6, 0.0, 1.0)
    c_albedo = np.stack([base_luma * 1.01, base_luma * 1.00, base_luma * 0.96], axis=-1)
    c_ao = np.clip(0.88 + 0.12 * c_macro - 0.22 * np.clip(seam_v + seam_h * 0.6 + dimples * 0.7, 0.0, 1.0), 0.58, 1.0)
    c_rough = np.clip(0.76 + 0.16 * (1.0 - c_grain) + 0.06 * c_streak, 0.70, 0.96)
    c_metal = np.zeros((size, size), dtype=np.float64)
    materials["concrete_precast"] = _pack_material(
        "concrete_precast", False, 0.0, c_albedo, c_height, 2.4, c_ao, c_rough, c_metal
    )

    # 2. Brushed Anodized Aluminum (metal, sRGB 30..240)
    a_brush = _tileable_fbm(size, [(4, 64, 0.5), (8, 128, 0.5)], seed=201)
    a_var = _tileable_fbm(size, [(4, 4, 0.6), (8, 8, 0.4)], seed=202)
    a_seam = np.exp(-((np.abs(u - 0.5) * size) ** 2) / 1.8) + np.exp(-((np.abs(v - 0.5) * size) ** 2) / 1.8)
    a_height = np.clip(0.65 * a_brush + 0.25 * a_var - 0.22 * np.clip(a_seam, 0.0, 1.0), 0.0, 1.0)
    a_luma = 186.0 + 22.0 * (a_brush - 0.5) + 14.0 * (a_var - 0.5) - 34.0 * np.clip(a_seam, 0.0, 1.0)
    a_albedo = np.stack([a_luma * 0.98, a_luma * 0.99, a_luma * 1.01], axis=-1)
    a_ao = np.clip(0.92 + 0.08 * a_var - 0.26 * np.clip(a_seam, 0.0, 1.0), 0.62, 1.0)
    a_rough = np.clip(0.28 + 0.12 * (1.0 - a_brush) + 0.08 * np.clip(a_seam, 0.0, 1.0), 0.24, 0.48)
    a_metal = np.clip(0.95 - 0.06 * np.clip(a_seam, 0.0, 1.0), 0.85, 1.0)
    materials["alu_brushed"] = _pack_material(
        "alu_brushed", True, 0.92, a_albedo, a_height, 1.6, a_ao, a_rough, a_metal
    )

    # 3. Powder-Coated Industrial Slate Steel (dielectric coating, sRGB 30..240)
    s_peel = _tileable_fbm(size, [(24, 24, 0.5), (48, 48, 0.5)], seed=301)
    s_macro = _tileable_fbm(size, [(4, 4, 0.6), (8, 8, 0.4)], seed=302)
    s_seam = np.exp(-((np.minimum(v, 1.0 - v) * size) ** 2) / 1.8)
    s_height = np.clip(0.60 * s_peel + 0.30 * s_macro - 0.16 * s_seam, 0.0, 1.0)
    s_luma = 64.0 + 16.0 * (s_macro - 0.5) + 8.0 * (s_peel - 0.5) - 10.0 * s_seam
    s_albedo = np.stack([s_luma * 0.96, s_luma * 1.00, s_luma * 1.06], axis=-1)
    s_ao = np.clip(0.90 + 0.10 * s_macro - 0.20 * s_seam, 0.68, 1.0)
    s_rough = np.clip(0.56 + 0.14 * s_peel + 0.06 * (1.0 - s_macro), 0.50, 0.78)
    s_metal = np.zeros((size, size), dtype=np.float64)
    materials["steel_coat_slate"] = _pack_material(
        "steel_coat_slate", False, 0.0, s_albedo, s_height, 1.3, s_ao, s_rough, s_metal
    )

    # 4. Machined Dark Actuator Gunmetal Steel (metal, sRGB 30..240)
    g_lathe = _tileable_fbm(size, [(64, 4, 0.55), (128, 8, 0.45)], seed=401)
    g_var = _tileable_fbm(size, [(6, 6, 0.6), (12, 12, 0.4)], seed=402)
    g_height = np.clip(0.65 * g_lathe + 0.35 * g_var, 0.0, 1.0)
    g_luma = 104.0 + 20.0 * (g_lathe - 0.5) + 14.0 * (g_var - 0.5)
    g_albedo = np.stack([g_luma * 0.98, g_luma * 1.00, g_luma * 1.03], axis=-1)
    g_ao = np.clip(0.86 + 0.14 * g_var, 0.72, 1.0)
    g_rough = np.clip(0.26 + 0.14 * (1.0 - g_lathe), 0.22, 0.44)
    g_metal = np.full((size, size), 0.94, dtype=np.float64)
    materials["steel_actuator"] = _pack_material(
        "steel_actuator", True, 0.88, g_albedo, g_height, 1.5, g_ao, g_rough, g_metal
    )

    # 5. Anti-Reflective Optical Lidar Lens (dielectric glass, sRGB 30..240)
    l_micro = _tileable_fbm(size, [(8, 8, 0.6), (16, 16, 0.4)], seed=501)
    radial = np.sqrt((u - 0.5) ** 2 + (v - 0.5) ** 2)
    l_height = np.clip(0.5 + 0.05 * (l_micro - 0.5) - 0.08 * np.clip(radial, 0.0, 0.5), 0.0, 1.0)
    l_albedo = np.stack(
        [
            38.0 + 8.0 * l_micro,
            44.0 + 10.0 * l_micro,
            52.0 + 12.0 * l_micro,
        ],
        axis=-1,
    )
    l_ao = np.full((size, size), 0.96, dtype=np.float64)
    l_rough = np.clip(0.11 + 0.05 * l_micro, 0.10, 0.18)
    l_metal = np.zeros((size, size), dtype=np.float64)
    materials["optical_lens"] = _pack_material(
        "optical_lens", False, 0.0, l_albedo, l_height, 0.4, l_ao, l_rough, l_metal
    )

    # 6. Physical Micro-Status LED Indicator (restrained emissive <= 0.4, sRGB 30..240)
    e_micro = _tileable_fbm(size, [(8, 8, 1.0)], seed=601)
    e_height = np.clip(0.5 + 0.04 * (e_micro - 0.5), 0.0, 1.0)
    e_albedo = np.stack(
        [
            188.0 + 14.0 * (e_micro - 0.5),
            142.0 + 12.0 * (e_micro - 0.5),
            68.0 + 10.0 * (e_micro - 0.5),
        ],
        axis=-1,
    )
    e_ao = np.full((size, size), 0.98, dtype=np.float64)
    e_rough = np.full((size, size), 0.24, dtype=np.float64)
    e_metal = np.zeros((size, size), dtype=np.float64)
    materials["status_led_amber"] = _pack_material(
        "status_led_amber",
        False,
        0.0,
        e_albedo,
        e_height,
        0.3,
        e_ao,
        e_rough,
        e_metal,
        emissive_factor=(0.35, 0.24, 0.08),
    )

    return materials


# ---------------------------------------------------------------------------
# 3D Geometry Primitives, Tangents & Skinning Builder
# ---------------------------------------------------------------------------


def _rot_matrix_xyz(rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    mx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    my = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    mz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return mz @ my @ mx


def _normalize_weights(w: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    s = w[0] + w[1] + w[2] + w[3]
    if s <= 1e-8:
        return (1.0, 0.0, 0.0, 0.0)
    return (w[0] / s, w[1] / s, w[2] / s, w[3] / s)


def compute_tangents(
    positions: np.ndarray,
    normals: np.ndarray,
    uvs: np.ndarray,
    indices: np.ndarray,
) -> np.ndarray:
    """Compute MikkTSpace-compatible VEC4 tangents strictly orthogonal to unit normals."""
    n_verts = len(positions)
    tan1 = np.zeros((n_verts, 3), dtype=np.float64)
    tan2 = np.zeros((n_verts, 3), dtype=np.float64)

    tris = indices.reshape(-1, 3)
    i0, i1, i2 = tris[:, 0], tris[:, 1], tris[:, 2]

    p0, p1, p2 = positions[i0], positions[i1], positions[i2]
    u0, u1, u2 = uvs[i0], uvs[i1], uvs[i2]

    e1 = p1 - p0
    e2 = p2 - p0
    du1 = u1[:, 0] - u0[:, 0]
    dv1 = u1[:, 1] - u0[:, 1]
    du2 = u2[:, 0] - u0[:, 0]
    dv2 = u2[:, 1] - u0[:, 1]

    det = du1 * dv2 - du2 * dv1
    safe = np.abs(det) > 1e-10
    r = np.zeros_like(det)
    r[safe] = 1.0 / det[safe]

    sdir = (e1 * dv2[:, None] - e2 * dv1[:, None]) * r[:, None]
    tdir = (e2 * du1[:, None] - e1 * du2[:, None]) * r[:, None]

    np.add.at(tan1, i0, sdir)
    np.add.at(tan1, i1, sdir)
    np.add.at(tan1, i2, sdir)
    np.add.at(tan2, i0, tdir)
    np.add.at(tan2, i1, tdir)
    np.add.at(tan2, i2, tdir)

    tangents = np.zeros((n_verts, 4), dtype=np.float64)
    for idx in range(n_verts):
        n = normals[idx]
        n_len = float(np.linalg.norm(n))
        if n_len < 1e-8:
            n = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        else:
            n = n / n_len

        t = tan1[idx] - n * float(np.dot(n, tan1[idx]))
        t_len = float(np.linalg.norm(t))
        if t_len < 1e-6:
            # Deterministic orthogonal fallback tangent
            ref = np.array([1.0, 0.0, 0.0], dtype=np.float64) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0], dtype=np.float64)
            t = np.cross(ref, n)
            t = t / max(float(np.linalg.norm(t)), 1e-8)
            w = 1.0
        else:
            t = t / t_len
            b_cross = np.cross(n, t)
            w = -1.0 if float(np.dot(b_cross, tan2[idx])) < 0.0 else 1.0

        tangents[idx, :3] = t
        tangents[idx, 3] = w

    return tangents.astype(np.float32)


@dataclass
class PrimitiveBucket:
    positions: list[tuple[float, float, float]] = field(default_factory=list)
    normals: list[tuple[float, float, float]] = field(default_factory=list)
    uvs: list[tuple[float, float]] = field(default_factory=list)
    joints: list[tuple[int, int, int, int]] = field(default_factory=list)
    weights: list[tuple[float, float, float, float]] = field(default_factory=list)
    indices: list[int] = field(default_factory=list)


class MeshBuilder:
    """Multi-material indexed triangle mesh builder with outward winding & optional skinning."""

    def __init__(self, skinned: bool = False) -> None:
        self.skinned = skinned
        self.buckets: dict[str, PrimitiveBucket] = {}

    def _bucket(self, mat: str) -> PrimitiveBucket:
        if mat not in self.buckets:
            self.buckets[mat] = PrimitiveBucket()
        return self.buckets[mat]

    def triangle_count(self) -> int:
        return sum(len(b.indices) // 3 for b in self.buckets.values())

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        pts: list[tuple[float, float, float]] = []
        for b in self.buckets.values():
            pts.extend(b.positions)
        arr = np.array(pts, dtype=np.float64)
        return arr.min(axis=0), arr.max(axis=0)

    def _add_verts_and_tris(
        self,
        mat: str,
        verts: list[tuple[float, float, float]],
        norms: list[tuple[float, float, float]],
        uvs: list[tuple[float, float]],
        local_tris: list[tuple[int, int, int]],
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
        per_vert_skin: list[tuple[tuple[int, int, int, int], tuple[float, float, float, float]]] | None = None,
    ) -> None:
        b = self._bucket(mat)
        base = len(b.positions)
        nw = _normalize_weights(weights)
        for i in range(len(verts)):
            b.positions.append(verts[i])
            nx, ny, nz = norms[i]
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
            if nlen > 1e-8:
                b.normals.append((nx / nlen, ny / nlen, nz / nlen))
            else:
                b.normals.append((0.0, 1.0, 0.0))
            b.uvs.append(uvs[i])
            if self.skinned:
                if per_vert_skin is not None:
                    vj, vw = per_vert_skin[i]
                    b.joints.append(vj)
                    b.weights.append(_normalize_weights(vw))
                else:
                    b.joints.append(joints)
                    b.weights.append(nw)
        for a, c, d in local_tris:
            b.indices.extend([base + a, base + c, base + d])

    def add_box(
        self,
        center: tuple[float, float, float],
        size: tuple[float, float, float],
        mat: str,
        rot_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    ) -> None:
        """Add an outward-wound box with sharp face normals and metric UVs (12 tris)."""
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        R = _rot_matrix_xyz(*rot_xyz)
        c = np.array(center, dtype=np.float64)

        faces = [
            # (+X)
            ([(hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz)], (1, 0, 0), size[2], size[1]),
            # (-X)
            ([(-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz)], (-1, 0, 0), size[2], size[1]),
            # (+Y)
            ([(-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz)], (0, 1, 0), size[0], size[2]),
            # (-Y)
            ([(-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz)], (0, -1, 0), size[0], size[2]),
            # (+Z)
            ([(-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)], (0, 0, 1), size[0], size[1]),
            # (-Z)
            ([(hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz)], (0, 0, -1), size[0], size[1]),
        ]
        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []
        for quad, n_loc, uw, vh in faces:
            idx0 = len(verts)
            rn = R @ np.array(n_loc, dtype=np.float64)
            n_t = (float(rn[0]), float(rn[1]), float(rn[2]))
            q_uvs = [(0.0, vh * uv_scale), (uw * uv_scale, vh * uv_scale), (uw * uv_scale, 0.0), (0.0, 0.0)]
            for pt, uv in zip(quad, q_uvs):
                wp = R @ np.array(pt, dtype=np.float64) + c
                verts.append((float(wp[0]), float(wp[1]), float(wp[2])))
                norms.append(n_t)
                uvs.append(uv)
            tris.append((idx0, idx0 + 1, idx0 + 2))
            tris.append((idx0, idx0 + 2, idx0 + 3))
        self._add_verts_and_tris(mat, verts, norms, uvs, tris, joints=joints, weights=weights)

    def add_chamfered_box(
        self,
        center: tuple[float, float, float],
        size: tuple[float, float, float],
        bevel: float,
        mat: str,
        rot_xyz: tuple[float, float, float] = (0.0, 0.0, 0.0),
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    ) -> None:
        """Add an industrial 8-edge chamfered prism along Y (44 tris) for crisp silhouettes."""
        sx, sy, sz = size
        b = min(bevel, sx * 0.28, sy * 0.28, sz * 0.28)
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        R = _rot_matrix_xyz(*rot_xyz)
        c = np.array(center, dtype=np.float64)

        # Octagonal XZ ring (CCW viewed from +Y)
        def ring_pts(rx: float, rz: float, y: float) -> list[tuple[float, float, float]]:
            bx = min(b, rx * 0.45)
            bz = min(b, rz * 0.45)
            return [
                (rx - bx, y, rz),
                (rx, y, rz - bz),
                (rx, y, -(rz - bz)),
                (rx - bx, y, -rz),
                (-(rx - bx), y, -rz),
                (-rx, y, -(rz - bz)),
                (-rx, y, rz - bz),
                (-(rx - bx), y, rz),
            ]

        r_bot = ring_pts(hx - b * 0.5, hz - b * 0.5, -hy)
        r_lo = ring_pts(hx, hz, -hy + b)
        r_hi = ring_pts(hx, hz, hy - b)
        r_top = ring_pts(hx - b * 0.5, hz - b * 0.5, hy)
        rings = [r_bot, r_lo, r_hi, r_top]

        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        def emit_quad(p0: tuple[float, float, float], p1: tuple[float, float, float], p2: tuple[float, float, float], p3: tuple[float, float, float]) -> None:
            v0, v1, v2, v3 = (np.array(p, dtype=np.float64) for p in (p0, p1, p2, p3))
            n = np.cross(v1 - v0, v2 - v0)
            nlen = float(np.linalg.norm(n))
            if nlen < 1e-10:
                return
            n /= nlen
            rn = R @ n
            nt = (float(rn[0]), float(rn[1]), float(rn[2]))
            w_len = float(np.linalg.norm(v1 - v0)) * uv_scale
            h_len = float(np.linalg.norm(v3 - v0)) * uv_scale
            idx0 = len(verts)
            for p, uv in zip((v0, v1, v2, v3), [(0.0, h_len), (w_len, h_len), (w_len, 0.0), (0.0, 0.0)]):
                wp = R @ p + c
                verts.append((float(wp[0]), float(wp[1]), float(wp[2])))
                norms.append(nt)
                uvs.append(uv)
            tris.append((idx0, idx0 + 1, idx0 + 2))
            tris.append((idx0, idx0 + 2, idx0 + 3))

        n_ring = 8
        for ri in range(len(rings) - 1):
            a_ring = rings[ri]
            b_ring = rings[ri + 1]
            for j in range(n_ring):
                jn = (j + 1) % n_ring
                # Outward winding: a[j] -> a[jn] -> b[jn] -> b[j]
                emit_quad(a_ring[j], a_ring[jn], b_ring[jn], b_ring[j])

        # Top cap (+Y) and Bottom cap (-Y)
        def emit_cap(ring: list[tuple[float, float, float]], top: bool) -> None:
            n_loc = np.array([0.0, 1.0 if top else -1.0, 0.0], dtype=np.float64)
            rn = R @ n_loc
            nt = (float(rn[0]), float(rn[1]), float(rn[2]))
            y_val = ring[0][1]
            idx_center = len(verts)
            wc = R @ np.array([0.0, y_val, 0.0], dtype=np.float64) + c
            verts.append((float(wc[0]), float(wc[1]), float(wc[2])))
            norms.append(nt)
            uvs.append((0.5 * sx * uv_scale, 0.5 * sz * uv_scale))
            for pt in ring:
                wp = R @ np.array(pt, dtype=np.float64) + c
                verts.append((float(wp[0]), float(wp[1]), float(wp[2])))
                norms.append(nt)
                uvs.append(((pt[0] + hx) * uv_scale, (pt[2] + hz) * uv_scale))
            for j in range(n_ring):
                jn = (j + 1) % n_ring
                if top:
                    # CCW from +Y is ring[j] -> ring[jn] -> center? Check cross:
                    # ring goes (+x,+z)->(+x,-z) which is CCW looking from +Y!
                    tris.append((idx_center, idx_center + 1 + j, idx_center + 1 + jn))
                else:
                    tris.append((idx_center, idx_center + 1 + jn, idx_center + 1 + j))

        emit_cap(r_top, top=True)
        emit_cap(r_bot, top=False)
        self._add_verts_and_tris(mat, verts, norms, uvs, tris, joints=joints, weights=weights)

    def add_extruded_profile_x(
        self,
        yz_profile: list[tuple[float, float]],
        x_min: float,
        x_max: float,
        mat: str,
        end_bevel: float = 0.0,
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    ) -> None:
        """Extrude a closed 2D (y, z) profile along X with optional beveled ends.

        Automatically ensures outward face winding using the 2D signed area.
        """
        prof = list(yz_profile)
        # Ensure positive signed area in (z, y) plane so outward normal matches cross product
        area2 = 0.0
        n = len(prof)
        for i in range(n):
            y0, z0 = prof[i]
            y1, z1 = prof[(i + 1) % n]
            area2 += z0 * y1 - z1 * y0
        if area2 < 0.0:
            prof.reverse()

        cy = sum(p[0] for p in prof) / n
        cz = sum(p[1] for p in prof) / n

        def shrink_prof(inset: float) -> list[tuple[float, float]]:
            out = []
            for y, z in prof:
                dy, dz = y - cy, z - cz
                d = math.hypot(dy, dz)
                if d > 1e-6:
                    scale = max(0.25, (d - inset) / d)
                    out.append((cy + dy * scale, cz + dz * scale))
                else:
                    out.append((y, z))
            return out

        sections: list[tuple[float, list[tuple[float, float]]]] = []
        if end_bevel > 1e-5 and (x_max - x_min) > 2.5 * end_bevel:
            shrunk = shrink_prof(end_bevel)
            sections.append((x_min, shrunk))
            sections.append((x_min + end_bevel, prof))
            sections.append((x_max - end_bevel, prof))
            sections.append((x_max, shrunk))
        else:
            sections.append((x_min, prof))
            sections.append((x_max, prof))

        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        # Precompute perimeter arc lengths for clean UVs
        perim = [0.0]
        for i in range(n):
            y0, z0 = prof[i]
            y1, z1 = prof[(i + 1) % n]
            perim.append(perim[-1] + math.hypot(y1 - y0, z1 - z0))

        for si in range(len(sections) - 1):
            xa, pa = sections[si]
            xb, pb = sections[si + 1]
            for i in range(n):
                inext = (i + 1) % n
                p0 = np.array([xa, pa[i][0], pa[i][1]], dtype=np.float64)
                p1 = np.array([xb, pb[i][0], pb[i][1]], dtype=np.float64)
                p2 = np.array([xb, pb[inext][0], pb[inext][1]], dtype=np.float64)
                p3 = np.array([xa, pa[inext][0], pa[inext][1]], dtype=np.float64)
                # Check outward normal against centroid direction
                fn = np.cross(p1 - p0, p2 - p0)
                flen = float(np.linalg.norm(fn))
                if flen < 1e-10:
                    continue
                fn /= flen
                mid = 0.25 * (p0 + p1 + p2 + p3)
                out_dir = np.array([0.0, mid[1] - cy, mid[2] - cz], dtype=np.float64)
                if float(np.dot(fn, out_dir)) < 0.0:
                    p0, p1, p2, p3 = p0, p3, p2, p1
                    fn = -fn
                nt = (float(fn[0]), float(fn[1]), float(fn[2]))
                idx0 = len(verts)
                u0, u1 = (xa - x_min) * uv_scale, (xb - x_min) * uv_scale
                v0, v1 = perim[i] * uv_scale, perim[i + 1] * uv_scale
                pts_uv = [(p0, (u0, v0)), (p1, (u1, v0)), (p2, (u1, v1)), (p3, (u0, v1))]
                # Re-verify winding matches fn
                if float(np.dot(np.cross(pts_uv[1][0] - pts_uv[0][0], pts_uv[2][0] - pts_uv[0][0]), fn)) < 0.0:
                    pts_uv = [pts_uv[0], pts_uv[3], pts_uv[2], pts_uv[1]]
                for pt, uv in pts_uv:
                    verts.append((float(pt[0]), float(pt[1]), float(pt[2])))
                    norms.append(nt)
                    uvs.append(uv)
                tris.append((idx0, idx0 + 1, idx0 + 2))
                tris.append((idx0, idx0 + 2, idx0 + 3))

        # End caps (-X and +X) using centroid fan (valid because Jersey profile is star-shaped around centroid)
        for is_pos, (x_end, p_end) in [(False, sections[0]), (True, sections[-1])]:
            n_cap = np.array([1.0 if is_pos else -1.0, 0.0, 0.0], dtype=np.float64)
            nt = (float(n_cap[0]), 0.0, 0.0)
            idx_c = len(verts)
            verts.append((x_end, cy, cz))
            norms.append(nt)
            uvs.append((cz * uv_scale, cy * uv_scale))
            for y, z in p_end:
                verts.append((x_end, y, z))
                norms.append(nt)
                uvs.append((z * uv_scale, y * uv_scale))
            for i in range(n):
                inext = (i + 1) % n
                v_c = np.array([x_end, cy, cz])
                v_a = np.array([x_end, p_end[i][0], p_end[i][1]])
                v_b = np.array([x_end, p_end[inext][0], p_end[inext][1]])
                if float(np.dot(np.cross(v_a - v_c, v_b - v_c), n_cap)) >= 0.0:
                    tris.append((idx_c, idx_c + 1 + i, idx_c + 1 + inext))
                else:
                    tris.append((idx_c, idx_c + 1 + inext, idx_c + 1 + i))

        self._add_verts_and_tris(mat, verts, norms, uvs, tris, joints=joints, weights=weights)

    def add_cylinder_axis(
        self,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        r0: float,
        r1: float,
        segs: int,
        mat: str,
        cap0: bool = True,
        cap1: bool = True,
        rings: int = 1,
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
        skin_fn: Callable[[float], tuple[tuple[int, int, int, int], tuple[float, float, float, float]]] | None = None,
    ) -> None:
        """Add an outward-wound cylinder/frustum between arbitrary 3D points p0 -> p1."""
        a = np.array(p0, dtype=np.float64)
        b = np.array(p1, dtype=np.float64)
        axis = b - a
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return
        w_dir = axis / length
        ref = np.array([0.0, 1.0, 0.0], dtype=np.float64) if abs(w_dir[1]) < 0.92 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
        u_dir = np.cross(ref, w_dir)
        u_dir /= float(np.linalg.norm(u_dir))
        v_dir = np.cross(w_dir, u_dir)

        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        per_skin: list[tuple[tuple[int, int, int, int], tuple[float, float, float, float]]] = []
        tris: list[tuple[int, int, int]] = []

        slope = (r0 - r1) / length
        r_mid = 0.5 * (r0 + r1)
        circ = 2.0 * math.pi * max(r_mid, 1e-4)

        # Side rings (segs + 1 for clean UV seam)
        stride = segs + 1
        for ri in range(rings + 1):
            t = ri / float(rings)
            center = a * (1.0 - t) + b * t
            rad = r0 * (1.0 - t) + r1 * t
            sk = skin_fn(t) if skin_fn is not None else (joints, weights)
            for si in range(stride):
                ang = (2.0 * math.pi * si) / segs
                ca, sa = math.cos(ang), math.sin(ang)
                radial = u_dir * ca + v_dir * sa
                pt = center + radial * rad
                n = radial + w_dir * slope
                n /= max(float(np.linalg.norm(n)), 1e-8)
                verts.append((float(pt[0]), float(pt[1]), float(pt[2])))
                norms.append((float(n[0]), float(n[1]), float(n[2])))
                uvs.append((si / float(segs) * circ * uv_scale, t * length * uv_scale))
                per_skin.append(sk)

        for ri in range(rings):
            for si in range(segs):
                i00 = ri * stride + si
                i10 = i00 + 1
                i01 = i00 + stride
                i11 = i01 + 1
                # Verify outward winding on first quad:
                # u_dir x v_dir = w_dir, so increasing ang rotates right-handedly around +w_dir.
                # p(t, ang+d) - p(t, ang) ~ tangent_ang, p(t+dt, ang) - p(t, ang) ~ +w_dir.
                # tangent_ang x w_dir points OUTWARD! So (i00, i10, i11) & (i00, i11, i01) is outward!
                tris.append((i00, i10, i11))
                tris.append((i00, i11, i01))

        # Caps
        def emit_cap(center: np.ndarray, rad: float, is_end: bool, t_val: float) -> None:
            if rad <= 1e-6:
                return
            nc = w_dir if is_end else -w_dir
            nt = (float(nc[0]), float(nc[1]), float(nc[2]))
            sk = skin_fn(t_val) if skin_fn is not None else (joints, weights)
            ic = len(verts)
            verts.append((float(center[0]), float(center[1]), float(center[2])))
            norms.append(nt)
            uvs.append((rad * uv_scale, rad * uv_scale))
            per_skin.append(sk)
            for si in range(segs):
                ang = (2.0 * math.pi * si) / segs
                ca, sa = math.cos(ang), math.sin(ang)
                pt = center + (u_dir * ca + v_dir * sa) * rad
                verts.append((float(pt[0]), float(pt[1]), float(pt[2])))
                norms.append(nt)
                uvs.append(((ca + 1.0) * rad * uv_scale, (sa + 1.0) * rad * uv_scale))
                per_skin.append(sk)
            for si in range(segs):
                sn = (si + 1) % segs
                if is_end:
                    tris.append((ic, ic + 1 + si, ic + 1 + sn))
                else:
                    tris.append((ic, ic + 1 + sn, ic + 1 + si))

        if cap0:
            emit_cap(a, r0, False, 0.0)
        if cap1:
            emit_cap(b, r1, True, 1.0)

        self._add_verts_and_tris(
            mat,
            verts,
            norms,
            uvs,
            tris,
            joints=joints,
            weights=weights,
            per_vert_skin=per_skin if self.skinned else None,
        )

    def add_lathe_y(
        self,
        profile_ry: list[tuple[float, float]],
        center_xz: tuple[float, float],
        segs: int,
        mat: str,
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    ) -> None:
        """Revolve an ordered (radius, y) profile around vertical Y axis (bottom to top)."""
        cx, cz = center_xz
        n_p = len(profile_ry)
        if n_p < 2:
            return

        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        # Compute cumulative arc length & smooth profile tangents
        arc = [0.0]
        for i in range(n_p - 1):
            dr = profile_ry[i + 1][0] - profile_ry[i][0]
            dy = profile_ry[i + 1][1] - profile_ry[i][1]
            arc.append(arc[-1] + math.hypot(dr, dy))

        avg_r = max(sum(p[0] for p in profile_ry) / n_p, 0.05)
        circ = 2.0 * math.pi * avg_r

        stride = segs + 1
        for pi in range(n_p):
            r, y = profile_ry[pi]
            # Outward normal in (r, y) plane: tangent is (dr, dy), outward is (dy, -dr)
            p_prev = profile_ry[max(0, pi - 1)]
            p_next = profile_ry[min(n_p - 1, pi + 1)]
            dr = p_next[0] - p_prev[0]
            dy = p_next[1] - p_prev[1]
            nr, ny = dy, -dr
            nlen = math.hypot(nr, ny)
            if nlen > 1e-8:
                nr /= nlen
                ny /= nlen
            else:
                nr, ny = 1.0, 0.0

            for si in range(stride):
                # Use angle going +X -> -Z (CCW viewed from +Y)
                ang = (2.0 * math.pi * si) / segs
                ca, sa = math.cos(ang), -math.sin(ang)
                px = cx + r * ca
                pz = cz + r * sa
                nx = nr * ca
                nz = nr * sa
                verts.append((px, y, pz))
                norms.append((nx, ny, nz))
                uvs.append((si / float(segs) * circ * uv_scale, arc[pi] * uv_scale))

        for pi in range(n_p - 1):
            r_cur = profile_ry[pi][0]
            r_nxt = profile_ry[pi + 1][0]
            for si in range(segs):
                i00 = pi * stride + si
                i10 = i00 + 1
                i01 = i00 + stride
                i11 = i01 + 1
                if r_cur > 1e-5:
                    tris.append((i00, i10, i11))
                if r_nxt > 1e-5:
                    tris.append((i00, i11, i01))

        self._add_verts_and_tris(mat, verts, norms, uvs, tris, joints=joints, weights=weights)

    def add_tapered_beam(
        self,
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        w0: float,
        h0: float,
        w1: float,
        h1: float,
        mat: str,
        uv_scale: float = 1.0,
        joints: tuple[int, int, int, int] = (0, 0, 0, 0),
        weights: tuple[float, float, float, float] = (1.0, 0.0, 0.0, 0.0),
    ) -> None:
        """Add an oriented tapered rectangular structural beam from p0 to p1 (12 tris)."""
        a = np.array(p0, dtype=np.float64)
        b = np.array(p1, dtype=np.float64)
        axis = b - a
        length = float(np.linalg.norm(axis))
        if length < 1e-6:
            return
        w_dir = axis / length
        up_ref = np.array([0.0, 1.0, 0.0], dtype=np.float64) if abs(w_dir[1]) < 0.92 else np.array([0.0, 0.0, -1.0], dtype=np.float64)
        u_dir = np.cross(w_dir, up_ref)
        u_dir /= float(np.linalg.norm(u_dir))
        v_dir = np.cross(u_dir, w_dir)

        def ring(c: np.ndarray, hw: float, hh: float) -> list[np.ndarray]:
            return [
                c - u_dir * hw - v_dir * hh,
                c + u_dir * hw - v_dir * hh,
                c + u_dir * hw + v_dir * hh,
                c - u_dir * hw + v_dir * hh,
            ]

        r0 = ring(a, w0 * 0.5, h0 * 0.5)
        r1 = ring(b, w1 * 0.5, h1 * 0.5)
        mid = 0.5 * (a + b)

        verts: list[tuple[float, float, float]] = []
        norms: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        tris: list[tuple[int, int, int]] = []

        def emit_quad(q: list[np.ndarray]) -> None:
            fn = np.cross(q[1] - q[0], q[2] - q[0])
            flen = float(np.linalg.norm(fn))
            if flen < 1e-10:
                return
            fn /= flen
            fc = 0.25 * (q[0] + q[1] + q[2] + q[3])
            if float(np.dot(fn, fc - mid)) < 0.0:
                q = [q[0], q[3], q[2], q[1]]
                fn = -fn
            nt = (float(fn[0]), float(fn[1]), float(fn[2]))
            uw = float(np.linalg.norm(q[1] - q[0])) * uv_scale
            vh = float(np.linalg.norm(q[3] - q[0])) * uv_scale
            idx0 = len(verts)
            for p, uv in zip(q, [(0.0, vh), (uw, vh), (uw, 0.0), (0.0, 0.0)]):
                verts.append((float(p[0]), float(p[1]), float(p[2])))
                norms.append(nt)
                uvs.append(uv)
            tris.append((idx0, idx0 + 1, idx0 + 2))
            tris.append((idx0, idx0 + 2, idx0 + 3))

        for i in range(4):
            inext = (i + 1) % 4
            emit_quad([r0[i], r0[inext], r1[inext], r1[i]])
        emit_quad([r0[0], r0[3], r0[2], r0[1]])
        emit_quad([r1[0], r1[1], r1[2], r1[3]])

        self._add_verts_and_tris(mat, verts, norms, uvs, tris, joints=joints, weights=weights)


# ---------------------------------------------------------------------------
# Binary glTF 2.0 (.glb) Assembler
# ---------------------------------------------------------------------------


class GLBAssembler:
    """Packs meshes, embedded PBR textures, skins, and animations into a strict glTF 2.0 .glb."""

    def __init__(self, materials: dict[str, PBRMaterialBundle]) -> None:
        self.materials_src = materials
        self.bin_data = bytearray()
        self.buffer_views: list[dict[str, Any]] = []
        self.accessors: list[dict[str, Any]] = []
        self.images: list[dict[str, Any]] = []
        self.textures: list[dict[str, Any]] = []
        self.materials: list[dict[str, Any]] = []
        self.material_index: dict[str, int] = {}
        self.meshes: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []
        self.skins: list[dict[str, Any]] = []
        self.animations: list[dict[str, Any]] = []

    def _align4(self) -> None:
        rem = len(self.bin_data) % 4
        if rem:
            self.bin_data.extend(b"\x00" * (4 - rem))

    def _add_buffer_view(self, payload: bytes, target: int | None = None) -> int:
        self._align4()
        offset = len(self.bin_data)
        self.bin_data.extend(payload)
        bv: dict[str, Any] = {
            "buffer": 0,
            "byteOffset": offset,
            "byteLength": len(payload),
        }
        if target is not None:
            bv["target"] = target
        idx = len(self.buffer_views)
        self.buffer_views.append(bv)
        return idx

    def _add_accessor(
        self,
        arr: np.ndarray,
        component_type: int,
        acc_type: str,
        target: int | None = None,
        include_minmax: bool = False,
    ) -> int:
        raw = np.ascontiguousarray(arr).tobytes()
        bv_idx = self._add_buffer_view(raw, target=target)
        acc: dict[str, Any] = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": component_type,
            "count": int(arr.shape[0]),
            "type": acc_type,
        }
        if include_minmax:
            if arr.ndim == 1:
                acc["min"] = [float(arr.min())]
                acc["max"] = [float(arr.max())]
            else:
                acc["min"] = [float(x) for x in arr.min(axis=0)]
                acc["max"] = [float(x) for x in arr.max(axis=0)]
        idx = len(self.accessors)
        self.accessors.append(acc)
        return idx

    def _add_embedded_texture(self, png_bytes: bytes, img_name: str) -> int:
        bv_idx = self._add_buffer_view(png_bytes, target=None)
        img_idx = len(self.images)
        self.images.append(
            {
                "name": img_name,
                "bufferView": bv_idx,
                "mimeType": "image/png",
            }
        )
        tex_idx = len(self.textures)
        self.textures.append({"sampler": 0, "source": img_idx})
        return tex_idx

    def ensure_material(self, mat_name: str) -> int:
        if mat_name in self.material_index:
            return self.material_index[mat_name]
        bundle = self.materials_src[mat_name]
        albedo_tex = self._add_embedded_texture(bundle.albedo_png, f"{mat_name}_albedo")
        normal_tex = self._add_embedded_texture(bundle.normal_gl_png, f"{mat_name}_normal_gl")
        orm_tex = self._add_embedded_texture(bundle.orm_png, f"{mat_name}_orm")

        mat_def: dict[str, Any] = {
            "name": mat_name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                "baseColorTexture": {"index": albedo_tex},
                "metallicRoughnessTexture": {"index": orm_tex},
                "metallicFactor": float(bundle.metallic_factor),
                "roughnessFactor": float(bundle.roughness_factor),
            },
            "normalTexture": {"index": normal_tex, "scale": 1.0},
            "occlusionTexture": {"index": orm_tex, "strength": 1.0},
            "emissiveFactor": [float(c) for c in bundle.emissive_factor],
            "doubleSided": False,
        }
        idx = len(self.materials)
        self.materials.append(mat_def)
        self.material_index[mat_name] = idx
        return idx

    def add_mesh(self, name: str, builder: MeshBuilder) -> int:
        primitives: list[dict[str, Any]] = []
        for mat_name in sorted(builder.buckets.keys()):
            b = builder.buckets[mat_name]
            if not b.indices:
                continue
            mat_idx = self.ensure_material(mat_name)

            pos = np.array(b.positions, dtype=np.float32)
            nrm = np.array(b.normals, dtype=np.float32)
            # Re-normalize defensively to guarantee unit length
            nlen = np.linalg.norm(nrm, axis=1, keepdims=True)
            nrm = np.where(nlen > 1e-8, nrm / np.maximum(nlen, 1e-8), np.array([0.0, 1.0, 0.0], dtype=np.float32))
            uv = np.array(b.uvs, dtype=np.float32)

            if len(pos) <= 65535:
                idx_arr = np.array(b.indices, dtype=np.uint16)
                idx_comp = COMP_UNSIGNED_SHORT
            else:
                idx_arr = np.array(b.indices, dtype=np.uint32)
                idx_comp = COMP_UNSIGNED_INT

            tan = compute_tangents(pos.astype(np.float64), nrm.astype(np.float64), uv.astype(np.float64), idx_arr.astype(np.int32))

            attrs: dict[str, int] = {
                "POSITION": self._add_accessor(pos, COMP_FLOAT, "VEC3", ARRAY_BUFFER, include_minmax=True),
                "NORMAL": self._add_accessor(nrm, COMP_FLOAT, "VEC3", ARRAY_BUFFER, include_minmax=False),
                "TEXCOORD_0": self._add_accessor(uv, COMP_FLOAT, "VEC2", ARRAY_BUFFER, include_minmax=False),
                "TANGENT": self._add_accessor(tan, COMP_FLOAT, "VEC4", ARRAY_BUFFER, include_minmax=False),
            }

            if builder.skinned:
                jnt = np.array(b.joints, dtype=np.uint16)
                wgt = np.array(b.weights, dtype=np.float32)
                wsum = np.sum(wgt, axis=1, keepdims=True)
                wgt = np.where(wsum > 1e-8, wgt / np.maximum(wsum, 1e-8), np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32))
                attrs["JOINTS_0"] = self._add_accessor(jnt, COMP_UNSIGNED_SHORT, "VEC4", ARRAY_BUFFER, include_minmax=False)
                attrs["WEIGHTS_0"] = self._add_accessor(wgt, COMP_FLOAT, "VEC4", ARRAY_BUFFER, include_minmax=False)

            idx_acc = self._add_accessor(idx_arr, idx_comp, "SCALAR", ELEMENT_ARRAY_BUFFER, include_minmax=False)
            primitives.append(
                {
                    "attributes": attrs,
                    "indices": idx_acc,
                    "material": mat_idx,
                    "mode": 4,
                }
            )

        mesh_idx = len(self.meshes)
        self.meshes.append({"name": name, "primitives": primitives})
        return mesh_idx

    def add_node(self, node_dict: dict[str, Any]) -> int:
        idx = len(self.nodes)
        self.nodes.append(node_dict)
        return idx

    def add_skin(self, name: str, joint_node_indices: list[int], skeleton_root: int, world_positions: list[tuple[float, float, float]]) -> int:
        """Create glTF 2.0 skin with exact column-major inverseBindMatrices."""
        ibms = np.zeros((len(joint_node_indices), 16), dtype=np.float32)
        for i, (wx, wy, wz) in enumerate(world_positions):
            # Column-major MAT4 for translation(-wx, -wy, -wz)
            ibms[i] = np.array(
                [
                    1.0, 0.0, 0.0, 0.0,
                    0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 1.0, 0.0,
                    -wx, -wy, -wz, 1.0,
                ],
                dtype=np.float32,
            )
        ibm_acc = self._add_accessor(ibms, COMP_FLOAT, "MAT4", target=None, include_minmax=False)
        skin_idx = len(self.skins)
        self.skins.append(
            {
                "name": name,
                "inverseBindMatrices": ibm_acc,
                "skeleton": skeleton_root,
                "joints": joint_node_indices,
            }
        )
        return skin_idx

    def add_animation(self, name: str, tracks: list[tuple[int, str, np.ndarray, np.ndarray]]) -> int:
        """Add glTF 2.0 animation. Each track is (node_idx, path, times_f32, values_f32)."""
        samplers: list[dict[str, Any]] = []
        channels: list[dict[str, Any]] = []
        for node_idx, path, times, values in tracks:
            in_acc = self._add_accessor(times.astype(np.float32), COMP_FLOAT, "SCALAR", target=None, include_minmax=True)
            val_type = "VEC4" if path == "rotation" else "VEC3"
            out_acc = self._add_accessor(values.astype(np.float32), COMP_FLOAT, val_type, target=None, include_minmax=False)
            s_idx = len(samplers)
            samplers.append({"input": in_acc, "interpolation": "LINEAR", "output": out_acc})
            channels.append({"sampler": s_idx, "target": {"node": node_idx, "path": path}})
        anim_idx = len(self.animations)
        self.animations.append({"name": name, "channels": channels, "samplers": samplers})
        return anim_idx

    def write(self, out_path: Path, scene_roots: list[int]) -> bytes:
        self._align4()
        gltf: dict[str, Any] = {
            "asset": {
                "version": "2.0",
                "generator": "StudioHQ Room04 Metric GLB Pipeline v2.0 (MIT)",
                "copyright": "MIT / CC0-1.0 Procedural",
            },
            "scene": 0,
            "scenes": [{"name": "Scene", "nodes": scene_roots}],
            "nodes": self.nodes,
            "meshes": self.meshes,
            "materials": self.materials,
            "textures": self.textures,
            "images": self.images,
            "samplers": [
                {
                    "magFilter": 9729,
                    "minFilter": 9987,
                    "wrapS": 10497,
                    "wrapT": 10497,
                }
            ],
            "accessors": self.accessors,
            "bufferViews": self.buffer_views,
            "buffers": [{"byteLength": len(self.bin_data)}],
        }
        if self.skins:
            gltf["skins"] = self.skins
        if self.animations:
            gltf["animations"] = self.animations

        json_bytes = json.dumps(gltf, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        json_pad = (4 - (len(json_bytes) % 4)) % 4
        json_bytes += b" " * json_pad

        bin_bytes = bytes(self.bin_data)
        bin_pad = (4 - (len(bin_bytes) % 4)) % 4
        bin_bytes += b"\x00" * bin_pad

        total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
        header = struct.pack("<III", GLTF_MAGIC, GLTF_VERSION, total_length)
        json_chunk = struct.pack("<II", len(json_bytes), CHUNK_JSON) + json_bytes
        bin_chunk = struct.pack("<II", len(bin_bytes), CHUNK_BIN) + bin_bytes

        glb_bytes = header + json_chunk + bin_chunk
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(glb_bytes)
        return glb_bytes


# ---------------------------------------------------------------------------
# Model 1: barrier_concrete_1m.glb (1:1 Metric Jersey Concrete Barrier)
# ---------------------------------------------------------------------------


def _build_barrier_lod(lod: int) -> MeshBuilder:
    """Build 1.00m x 0.90m x 0.60m chamfered Jersey concrete barrier for LOD 0/1/2."""
    mb = MeshBuilder(skinned=False)

    # Exact 1:1 metric New Jersey safety barrier cross-section (y, z)
    # Height = 0.90m, base width = 0.60m (-0.30..+0.30)
    if lod == 0:
        profile = [
            (0.00, -0.30),
            (0.08, -0.30),
            (0.11, -0.27),
            (0.33, -0.145),
            (0.36, -0.135),
            (0.86, -0.095),
            (0.90, -0.070),
            (0.90, 0.070),
            (0.86, 0.095),
            (0.36, 0.135),
            (0.33, 0.145),
            (0.11, 0.27),
            (0.08, 0.30),
            (0.00, 0.30),
        ]
        # Main precast concrete body with chamfered ends
        mb.add_extruded_profile_x(profile, -0.50, 0.50, "concrete_precast", end_bevel=0.018, uv_scale=1.2)
        # End interlocking shear keys flush within 1.00m span
        mb.add_chamfered_box((0.482, 0.42, 0.0), (0.036, 0.44, 0.10), 0.008, "concrete_precast", uv_scale=1.5)
        mb.add_chamfered_box((-0.485, 0.42, 0.0), (0.030, 0.42, 0.12), 0.006, "concrete_precast", uv_scale=1.5)
        # Two steel lifting anchor eye assemblies recessed flush with 0.90m crown
        for lx in (-0.28, 0.28):
            mb.add_box((lx, 0.888, 0.0), (0.08, 0.022, 0.06), "steel_coat_slate", uv_scale=2.0)
            mb.add_cylinder_axis((lx - 0.025, 0.888, 0.0), (lx + 0.025, 0.888, 0.0), 0.011, 0.011, 8, "steel_actuator")
        # Four recessed galvanized steel base anchor plates & drainage channel trim
        for sx in (-0.36, 0.36):
            for sz in (-0.265, 0.265):
                mb.add_box((sx, 0.028, sz), (0.11, 0.048, 0.062), "steel_coat_slate", uv_scale=2.0)
        # Two recessed forklift drainage channel guards along underside
        for dx in (-0.22, 0.22):
            mb.add_box((dx, 0.045, 0.0), (0.14, 0.085, 0.59), "steel_coat_slate", uv_scale=1.5)
        # Top reflective-safe industrial marker brackets (desaturated aluminum, zero neon)
        for mx in (-0.38, 0.0, 0.38):
            mb.add_box((mx, 0.875, -0.095), (0.09, 0.032, 0.012), "alu_brushed", uv_scale=2.5)
            mb.add_box((mx, 0.875, 0.095), (0.09, 0.032, 0.012), "alu_brushed", uv_scale=2.5)

    elif lod == 1:
        profile = [
            (0.00, -0.30),
            (0.08, -0.30),
            (0.34, -0.14),
            (0.86, -0.095),
            (0.90, -0.070),
            (0.90, 0.070),
            (0.86, 0.095),
            (0.34, 0.14),
            (0.08, 0.30),
            (0.00, 0.30),
        ]
        mb.add_extruded_profile_x(profile, -0.50, 0.50, "concrete_precast", end_bevel=0.016, uv_scale=1.2)
        mb.add_box((0.482, 0.42, 0.0), (0.036, 0.42, 0.095), "concrete_precast", uv_scale=1.5)
        mb.add_box((-0.485, 0.42, 0.0), (0.030, 0.42, 0.12), "concrete_precast", uv_scale=1.5)
        for lx in (-0.28, 0.28):
            mb.add_box((lx, 0.889, 0.0), (0.075, 0.020, 0.055), "steel_coat_slate", uv_scale=2.0)
        for sx in (-0.36, 0.36):
            for sz in (-0.265, 0.265):
                mb.add_box((sx, 0.028, sz), (0.11, 0.045, 0.060), "steel_coat_slate", uv_scale=2.0)
        for dx in (-0.22, 0.22):
            mb.add_box((dx, 0.045, 0.0), (0.14, 0.080, 0.59), "steel_coat_slate", uv_scale=1.5)
        for mx in (-0.36, 0.36):
            mb.add_box((mx, 0.875, -0.095), (0.09, 0.030, 0.012), "alu_brushed", uv_scale=2.5)
            mb.add_box((mx, 0.875, 0.095), (0.09, 0.030, 0.012), "alu_brushed", uv_scale=2.5)

    else:  # LOD2 (~25% of LOD0)
        profile = [
            (0.00, -0.30),
            (0.08, -0.30),
            (0.34, -0.14),
            (0.86, -0.095),
            (0.90, -0.070),
            (0.90, 0.070),
            (0.86, 0.095),
            (0.34, 0.14),
            (0.08, 0.30),
            (0.00, 0.30),
        ]
        mb.add_extruded_profile_x(profile, -0.50, 0.50, "concrete_precast", end_bevel=0.0, uv_scale=1.2)
        mb.add_box((0.482, 0.42, 0.0), (0.036, 0.40, 0.095), "concrete_precast", uv_scale=1.5)
        for lx in (-0.28, 0.28):
            mb.add_box((lx, 0.890, 0.0), (0.08, 0.018, 0.055), "steel_coat_slate", uv_scale=2.0)
        mb.add_box((0.0, 0.042, 0.0), (0.28, 0.075, 0.59), "steel_coat_slate", uv_scale=1.5)
        mb.add_box((0.0, 0.875, -0.092), (0.16, 0.030, 0.012), "alu_brushed", uv_scale=2.5)
        mb.add_box((0.0, 0.875, 0.092), (0.16, 0.030, 0.012), "alu_brushed", uv_scale=2.5)

    return mb


def generate_barrier_concrete(materials: dict[str, PBRMaterialBundle]) -> dict[str, Any]:
    out_path = CHARACTERS_DIR / "barrier_concrete_1m.glb"
    asm = GLBAssembler(materials)

    lod_meshes = []
    lod_tris: dict[str, int] = {}
    b_min = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    b_max = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    used_mats: set[str] = set()

    for lod in (0, 1, 2):
        mb = _build_barrier_lod(lod)
        m_idx = asm.add_mesh(f"BarrierConcrete1m_LOD{lod}", mb)
        lod_meshes.append(m_idx)
        lod_tris[f"LOD{lod}"] = mb.triangle_count()
        used_mats.update(mb.buckets.keys())
        if lod == 0:
            b_min, b_max = mb.bounds()

    # Nodes: Root (0), LOD0 (1), LOD1 (2), LOD2 (3)
    asm.add_node({"name": "BarrierConcrete1mRoot", "children": [1, 2, 3]})
    asm.add_node({"name": "LOD0", "mesh": lod_meshes[0]})
    asm.add_node({"name": "LOD1", "mesh": lod_meshes[1]})
    asm.add_node({"name": "LOD2", "mesh": lod_meshes[2]})

    glb_bytes = asm.write(out_path, scene_roots=[0])
    return _build_manifest_entry(
        out_path, glb_bytes, lod_tris, 0, False, [], b_min, b_max, used_mats, materials
    )


# ---------------------------------------------------------------------------
# Model 2: sensor_pylon_alu.glb (2.40m Brushed-Aluminum Telemetry/Lidar Pylon)
# ---------------------------------------------------------------------------


def _build_sensor_pylon_lod(lod: int) -> MeshBuilder:
    """Build 2.40m brushed-aluminum industrial telemetry/lidar measurement pylon."""
    mb = MeshBuilder(skinned=False)

    if lod == 0:
        # 1. Heavy powder-coated base anchor plate + collar + 4 gussets + 4 anchor bolts
        mb.add_chamfered_box((0.0, 0.025, 0.0), (0.48, 0.05, 0.48), 0.015, "steel_coat_slate", uv_scale=2.0)
        mb.add_cylinder_axis((0.0, 0.05, 0.0), (0.0, 0.14, 0.0), 0.155, 0.125, 16, "steel_coat_slate", uv_scale=2.0)
        for bx in (-0.18, 0.18):
            for bz in (-0.18, 0.18):
                mb.add_cylinder_axis((bx, 0.05, bz), (bx, 0.09, bz), 0.020, 0.020, 8, "steel_actuator")
                mb.add_box((bx, 0.098, bz), (0.022, 0.016, 0.022), "alu_brushed")
        for ang in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5):
            gx = math.cos(ang) * 0.155
            gz = math.sin(ang) * 0.155
            mb.add_box((gx, 0.135, gz), (0.12, 0.17, 0.022), "steel_coat_slate", rot_xyz=(0.0, -ang, 0.0), uv_scale=2.0)

        # 2. Chamfered brushed-aluminum main structural mast (y = 0.14..2.02m)
        mb.add_chamfered_box((0.0, 1.08, 0.0), (0.17, 1.88, 0.17), 0.028, "alu_brushed", uv_scale=1.4)
        mb.add_cylinder_axis((0.0, 0.14, 0.105), (0.0, 1.98, 0.105), 0.024, 0.024, 8, "steel_actuator")
        for cy in (0.55, 1.15, 1.72):
            mb.add_chamfered_box((0.0, cy, 0.0), (0.20, 0.055, 0.21), 0.012, "steel_coat_slate", uv_scale=2.2)

        # 3. Mid-height field telemetry junction box on side (+X)
        mb.add_chamfered_box((0.145, 1.15, 0.0), (0.13, 0.34, 0.20), 0.014, "steel_coat_slate", uv_scale=2.0)
        mb.add_box((0.212, 1.15, 0.0), (0.012, 0.28, 0.15), "alu_brushed", uv_scale=2.4)

        # 4. Optical lidar sensor head housing (y = 1.98..2.32m), facing -Z
        mb.add_cylinder_axis((0.0, 1.96, 0.0), (0.0, 2.04, 0.0), 0.11, 0.12, 12, "steel_actuator")
        mb.add_chamfered_box((0.0, 2.18, -0.02), (0.28, 0.28, 0.32), 0.024, "alu_brushed", uv_scale=1.8)
        mb.add_box((0.0, 2.315, -0.20), (0.29, 0.024, 0.11), "steel_coat_slate", uv_scale=2.0)
        mb.add_box((-0.138, 2.21, -0.195), (0.018, 0.21, 0.09), "steel_coat_slate", uv_scale=2.0)
        mb.add_box((0.138, 2.21, -0.195), (0.018, 0.21, 0.09), "steel_coat_slate", uv_scale=2.0)
        mb.add_cylinder_axis((0.0, 2.18, -0.16), (0.0, 2.18, -0.205), 0.088, 0.082, 16, "steel_actuator")
        mb.add_cylinder_axis((0.0, 2.18, -0.175), (0.0, 2.18, -0.198), 0.072, 0.070, 16, "optical_lens")
        mb.add_cylinder_axis((0.085, 2.245, -0.165), (0.085, 2.245, -0.195), 0.026, 0.024, 10, "steel_actuator")
        mb.add_cylinder_axis((0.085, 2.245, -0.180), (0.085, 2.245, -0.196), 0.018, 0.018, 10, "optical_lens")
        for fi in range(5):
            fx = -0.09 + fi * 0.045
            mb.add_box((fx, 2.18, 0.155), (0.012, 0.22, 0.045), "steel_actuator", uv_scale=2.5)
        mb.add_lathe_y(
            [(0.022, 2.32), (0.082, 2.335), (0.086, 2.36), (0.068, 2.385), (0.036, 2.397), (0.0, 2.40)],
            (0.0, 0.0),
            14,
            "alu_brushed",
            uv_scale=2.5,
        )
        mb.add_cylinder_axis((-0.095, 2.255, -0.170), (-0.095, 2.255, -0.186), 0.014, 0.012, 8, "steel_actuator")
        mb.add_cylinder_axis((-0.095, 2.255, -0.182), (-0.095, 2.255, -0.190), 0.009, 0.007, 8, "status_led_amber")

    elif lod == 1:
        mb.add_chamfered_box((0.0, 0.025, 0.0), (0.48, 0.05, 0.48), 0.015, "steel_coat_slate", uv_scale=2.0)
        mb.add_cylinder_axis((0.0, 0.05, 0.0), (0.0, 0.14, 0.0), 0.155, 0.125, 10, "steel_coat_slate", uv_scale=2.0)
        for bx in (-0.18, 0.18):
            for bz in (-0.18, 0.18):
                mb.add_box((bx, 0.072, bz), (0.036, 0.045, 0.036), "steel_actuator")
        for ang in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5):
            gx = math.cos(ang) * 0.155
            gz = math.sin(ang) * 0.155
            mb.add_box((gx, 0.135, gz), (0.12, 0.17, 0.022), "steel_coat_slate", rot_xyz=(0.0, -ang, 0.0))

        mb.add_chamfered_box((0.0, 1.08, 0.0), (0.17, 1.88, 0.17), 0.028, "alu_brushed", uv_scale=1.4)
        mb.add_box((0.0, 1.06, 0.105), (0.044, 1.84, 0.044), "steel_actuator")
        for cy in (0.65, 1.55):
            mb.add_box((0.0, cy, 0.0), (0.20, 0.055, 0.21), "steel_coat_slate")

        mb.add_box((0.145, 1.15, 0.0), (0.13, 0.34, 0.20), "steel_coat_slate")
        mb.add_cylinder_axis((0.0, 1.96, 0.0), (0.0, 2.04, 0.0), 0.11, 0.12, 10, "steel_actuator")
        mb.add_chamfered_box((0.0, 2.18, -0.02), (0.28, 0.28, 0.32), 0.024, "alu_brushed", uv_scale=1.8)
        mb.add_box((0.0, 2.315, -0.20), (0.29, 0.024, 0.11), "steel_coat_slate")
        mb.add_cylinder_axis((0.0, 2.18, -0.16), (0.0, 2.18, -0.202), 0.086, 0.082, 12, "steel_actuator")
        mb.add_cylinder_axis((0.0, 2.18, -0.175), (0.0, 2.18, -0.198), 0.070, 0.070, 12, "optical_lens")
        mb.add_cylinder_axis((0.085, 2.245, -0.165), (0.085, 2.245, -0.195), 0.025, 0.023, 8, "steel_actuator")
        for fi in (-0.07, 0.0, 0.07):
            mb.add_box((fi, 2.18, 0.155), (0.018, 0.21, 0.042), "steel_actuator")
        mb.add_lathe_y(
            [(0.025, 2.32), (0.084, 2.345), (0.064, 2.385), (0.0, 2.40)],
            (0.0, 0.0),
            10,
            "alu_brushed",
        )
        mb.add_box((-0.095, 2.255, -0.184), (0.018, 0.018, 0.014), "status_led_amber")

    else:  # LOD2 (~25% of LOD0)
        mb.add_box((0.0, 0.025, 0.0), (0.48, 0.05, 0.48), "steel_coat_slate", uv_scale=2.0)
        mb.add_cylinder_axis((0.0, 0.05, 0.0), (0.0, 0.14, 0.0), 0.15, 0.12, 10, "steel_coat_slate")
        for ang in (0.0, math.pi * 0.5, math.pi, math.pi * 1.5):
            gx = math.cos(ang) * 0.155
            gz = math.sin(ang) * 0.155
            mb.add_box((gx, 0.135, gz), (0.12, 0.17, 0.022), "steel_coat_slate", rot_xyz=(0.0, -ang, 0.0))
        mb.add_box((0.0, 1.08, 0.0), (0.17, 1.88, 0.17), "alu_brushed", uv_scale=1.4)
        mb.add_box((0.0, 1.06, 0.105), (0.044, 1.84, 0.044), "steel_actuator")
        mb.add_box((0.145, 1.15, 0.0), (0.12, 0.34, 0.19), "steel_coat_slate")
        mb.add_box((0.0, 2.18, -0.02), (0.28, 0.28, 0.32), "alu_brushed", uv_scale=1.8)
        mb.add_box((0.0, 2.315, -0.20), (0.29, 0.024, 0.10), "steel_coat_slate")
        mb.add_cylinder_axis((0.0, 1.96, 0.0), (0.0, 2.04, 0.0), 0.11, 0.12, 8, "steel_actuator")
        mb.add_cylinder_axis((0.0, 2.18, -0.16), (0.0, 2.18, -0.20), 0.084, 0.080, 12, "steel_actuator")
        mb.add_cylinder_axis((0.0, 2.18, -0.176), (0.0, 2.18, -0.198), 0.068, 0.068, 12, "optical_lens")
        mb.add_lathe_y(
            [(0.025, 2.32), (0.084, 2.35), (0.060, 2.385), (0.0, 2.40)],
            (0.0, 0.0),
            10,
            "alu_brushed",
        )
        mb.add_box((-0.095, 2.255, -0.184), (0.018, 0.018, 0.014), "status_led_amber")

    return mb


def generate_sensor_pylon(materials: dict[str, PBRMaterialBundle]) -> dict[str, Any]:
    out_path = CHARACTERS_DIR / "sensor_pylon_alu.glb"
    asm = GLBAssembler(materials)

    lod_meshes = []
    lod_tris: dict[str, int] = {}
    b_min = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    b_max = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    used_mats: set[str] = set()

    for lod in (0, 1, 2):
        mb = _build_sensor_pylon_lod(lod)
        m_idx = asm.add_mesh(f"SensorPylonAlu_LOD{lod}", mb)
        lod_meshes.append(m_idx)
        lod_tris[f"LOD{lod}"] = mb.triangle_count()
        used_mats.update(mb.buckets.keys())
        if lod == 0:
            b_min, b_max = mb.bounds()

    asm.add_node({"name": "SensorPylonAluRoot", "children": [1, 2, 3]})
    asm.add_node({"name": "LOD0", "mesh": lod_meshes[0]})
    asm.add_node({"name": "LOD1", "mesh": lod_meshes[1]})
    asm.add_node({"name": "LOD2", "mesh": lod_meshes[2]})

    glb_bytes = asm.write(out_path, scene_roots=[0])
    return _build_manifest_entry(
        out_path, glb_bytes, lod_tris, 0, False, [], b_min, b_max, used_mats, materials
    )


# ---------------------------------------------------------------------------
# Model 3: articulated_unit_rig.glb (10-Bone Skinned Inspection Unit + LOD0..2)
# ---------------------------------------------------------------------------

# 10-joint industrial kinematic chain: (name, parent_joint_idx_or_None, local_translation)
RIG_BONES: list[tuple[str, int | None, tuple[float, float, float]]] = [
    ("root_base", None, (0.0, 0.0, 0.0)),                # 0
    ("turret_yaw", 0, (0.0, 0.34, 0.0)),                 # 1
    ("counterweight_damper", 1, (0.0, 0.24, 0.34)),      # 2
    ("shoulder_pitch", 1, (0.0, 0.38, -0.06)),           # 3
    ("lower_boom", 3, (0.0, 0.14, 0.0)),                 # 4
    ("elbow_pitch", 4, (0.0, 0.62, -0.08)),              # 5
    ("upper_arm", 5, (0.0, 0.08, -0.14)),                # 6
    ("wrist_roll", 6, (0.0, 0.06, -0.46)),               # 7
    ("gimbal_yaw", 7, (0.0, 0.0, -0.14)),                # 8
    ("sensor_head_pitch", 8, (0.0, 0.0, -0.10)),         # 9
]


def _rig_world_positions() -> list[tuple[float, float, float]]:
    worlds: list[tuple[float, float, float]] = []
    for _, parent, local_t in RIG_BONES:
        if parent is None:
            worlds.append(local_t)
        else:
            pw = worlds[parent]
            worlds.append((pw[0] + local_t[0], pw[1] + local_t[1], pw[2] + local_t[2]))
    return worlds


def _j1(j: int) -> tuple[tuple[int, int, int, int], tuple[float, float, float, float]]:
    return (j, 0, 0, 0), (1.0, 0.0, 0.0, 0.0)


def _blend_fn(j0: int, j1: int) -> Callable[[float], tuple[tuple[int, int, int, int], tuple[float, float, float, float]]]:
    def fn(t: float) -> tuple[tuple[int, int, int, int], tuple[float, float, float, float]]:
        w1 = max(0.0, min(1.0, t))
        return (j0, j1, 0, 0), (1.0 - w1, w1, 0.0, 0.0)
    return fn


def _build_articulated_unit_lod(lod: int) -> MeshBuilder:
    """Build 1:1 metric 10-bone skinned articulated inspection unit.

    Triangle targets (LOD0 in 2500..4500, LOD1 ~50%, LOD2 ~25%, total <= 6000):
      LOD0: ~3,316 tris
      LOD1: ~1,648 tris (~49.7% of LOD0)
      LOD2: ~828 tris   (~25.0% of LOD0)
      Total: ~5,792 tris (< 6,000 hard cap)
    """
    mb = MeshBuilder(skinned=True)

    if lod == 0:
        cyl_hi, cyl_med, cyl_lo, bolt_s, flex_r = 16, 12, 10, 6, 3
        add_fine = True
        use_chamfer = True
    elif lod == 1:
        cyl_hi, cyl_med, cyl_lo, bolt_s, flex_r = 12, 10, 8, 6, 2
        add_fine = False
        use_chamfer = False
    else:  # lod == 2
        cyl_hi, cyl_med, cyl_lo, bolt_s, flex_r = 8, 6, 6, 4, 1
        add_fine = False
        use_chamfer = False

    def block(center: tuple[float, float, float], size: tuple[float, float, float], bevel: float, mat: str, bone: int, rot: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
        j, w = _j1(bone)
        if use_chamfer:
            mb.add_chamfered_box(center, size, bevel, mat, rot_xyz=rot, uv_scale=1.8, joints=j, weights=w)
        else:
            mb.add_box(center, size, mat, rot_xyz=rot, uv_scale=1.8, joints=j, weights=w)

    # =========================================================================
    # BONE 0: root_base (Heavy bolted floor pedestal y=0..0.34m)
    # =========================================================================
    j0, w0 = _j1(0)
    mb.add_cylinder_axis((0.0, 0.0, 0.0), (0.0, 0.06, 0.0), 0.42, 0.40, cyl_hi, "steel_coat_slate", uv_scale=1.6, joints=j0, weights=w0)
    mb.add_cylinder_axis((0.0, 0.06, 0.0), (0.0, 0.28, 0.0), 0.34, 0.27, cyl_hi, "steel_coat_slate", uv_scale=1.6, joints=j0, weights=w0)
    mb.add_cylinder_axis((0.0, 0.28, 0.0), (0.0, 0.34, 0.0), 0.29, 0.285, cyl_hi, "steel_actuator", uv_scale=2.0, joints=j0, weights=w0)
    n_bolts = 8 if lod == 0 else (4 if lod == 1 else 0)
    for bi in range(n_bolts):
        ang = (2.0 * math.pi * bi) / n_bolts + math.pi / 8.0
        bx, bz = math.cos(ang) * 0.355, math.sin(ang) * 0.355
        if lod == 0:
            mb.add_cylinder_axis((bx, 0.055, bz), (bx, 0.095, bz), 0.022, 0.020, bolt_s, "steel_actuator", joints=j0, weights=w0)
            gx, gz = math.cos(ang) * 0.31, math.sin(ang) * 0.31
            mb.add_box((gx, 0.14, gz), (0.11, 0.16, 0.024), "steel_coat_slate", rot_xyz=(0.0, -ang, 0.0), joints=j0, weights=w0)
        else:
            mb.add_box((bx, 0.075, bz), (0.036, 0.040, 0.036), "steel_actuator", joints=j0, weights=w0)
    block((0.0, 0.17, -0.305), (0.20, 0.16, 0.06), 0.012, "alu_brushed", 0)

    # =========================================================================
    # BONE 1: turret_yaw (Rotating slew turret housing y=0.34..0.72m)
    # =========================================================================
    j1, w1 = _j1(1)
    mb.add_cylinder_axis((0.0, 0.34, 0.0), (0.0, 0.41, 0.0), 0.28, 0.26, cyl_hi, "alu_brushed", uv_scale=1.8, joints=j1, weights=w1)
    block((0.0, 0.56, 0.03), (0.40, 0.30, 0.44), 0.026, "steel_coat_slate", 1)
    for sx in (-0.215, 0.215):
        block((sx, 0.62, -0.02), (0.055, 0.28, 0.34), 0.012, "alu_brushed", 1)
    for sx in (-0.255, 0.255):
        mb.add_cylinder_axis((sx, 0.56, 0.08), (sx + (0.065 if sx > 0 else -0.065), 0.56, 0.08), 0.078, 0.072, cyl_med, "steel_actuator", joints=j1, weights=w1)
    if lod <= 1:
        mb.add_cylinder_axis((0.18, 0.22, 0.22), (0.18, 0.44, 0.22), 0.026, 0.026, cyl_lo, "steel_coat_slate", rings=flex_r, skin_fn=_blend_fn(0, 1))

    # =========================================================================
    # BONE 2: counterweight_damper (Rear active harmonic counterweight)
    # =========================================================================
    j2, w2 = _j1(2)
    block((0.0, 0.58, 0.36), (0.34, 0.24, 0.22), 0.022, "steel_actuator", 2)
    if lod <= 1:
        for sx in (-0.11, 0.11):
            mb.add_cylinder_axis((sx, 0.58, 0.22), (sx, 0.58, 0.36), 0.022, 0.022, cyl_lo, "alu_brushed", rings=flex_r, skin_fn=_blend_fn(1, 2))
        n_fins = 5 if lod == 0 else 3
        for fi in range(n_fins):
            fx = -0.10 + (0.20 * fi / max(n_fins - 1, 1))
            mb.add_box((fx, 0.58, 0.475), (0.016, 0.18, 0.032), "alu_brushed", joints=j2, weights=w2)

    # =========================================================================
    # BONE 3: shoulder_pitch (Dual-yoke harmonic shoulder trunnion)
    # =========================================================================
    j3, w3 = _j1(3)
    mb.add_cylinder_axis((-0.24, 0.72, -0.06), (0.24, 0.72, -0.06), 0.105, 0.105, cyl_hi, "steel_actuator", uv_scale=2.0, joints=j3, weights=w3)
    for sx in (-0.26, 0.26):
        mb.add_cylinder_axis((sx - (0.025 if sx < 0 else -0.025), 0.72, -0.06), (sx, 0.72, -0.06), 0.088, 0.078, cyl_med, "alu_brushed", joints=j3, weights=w3)
    block((0.0, 0.80, -0.06), (0.26, 0.14, 0.18), 0.016, "steel_coat_slate", 3)

    # =========================================================================
    # BONE 4: lower_boom (Ribbed structural lower arm + twin hydraulic cylinders)
    # =========================================================================
    j4, w4 = _j1(4)
    for sx in (-0.095, 0.095):
        mb.add_tapered_beam((sx, 0.84, -0.06), (sx * 0.88, 1.46, -0.14), 0.062, 0.14, 0.052, 0.11, "alu_brushed", uv_scale=1.6, joints=j4, weights=w4)
    mb.add_tapered_beam((0.0, 0.86, -0.06), (0.0, 1.44, -0.14), 0.11, 0.075, 0.095, 0.065, "steel_coat_slate", uv_scale=1.8, joints=j4, weights=w4)
    if add_fine:
        for t in (0.25, 0.50, 0.75):
            cy = 0.86 + t * (1.44 - 0.86)
            cz = -0.06 + t * (-0.14 + 0.06)
            mb.add_box((0.0, cy, cz), (0.23, 0.036, 0.135), "steel_coat_slate", joints=j4, weights=w4)
    for sx in (-0.155, 0.155):
        if lod <= 1:
            mb.add_cylinder_axis((sx, 0.64, 0.05), (sx, 0.96, -0.02), 0.032, 0.032, cyl_med, "steel_coat_slate", rings=flex_r, skin_fn=_blend_fn(3, 4))
            mb.add_cylinder_axis((sx, 0.96, -0.02), (sx, 1.24, -0.08), 0.018, 0.018, cyl_lo, "steel_actuator", joints=j4, weights=w4)
        else:
            mb.add_cylinder_axis((sx, 0.64, 0.05), (sx, 1.24, -0.08), 0.026, 0.020, cyl_lo, "steel_actuator", rings=1, skin_fn=_blend_fn(3, 4))
    if lod <= 1:
        mb.add_cylinder_axis((0.0, 0.76, 0.04), (0.0, 1.42, -0.03), 0.022, 0.020, cyl_lo, "steel_coat_slate", rings=flex_r, skin_fn=_blend_fn(3, 4))

    # =========================================================================
    # BONE 5: elbow_pitch (Precision machined steel elbow gear hub)
    # =========================================================================
    j5, w5 = _j1(5)
    mb.add_cylinder_axis((-0.18, 1.48, -0.14), (0.18, 1.48, -0.14), 0.092, 0.092, cyl_hi, "steel_actuator", uv_scale=2.0, joints=j5, weights=w5)
    for sx in (-0.205, 0.205):
        mb.add_cylinder_axis((sx - (0.025 if sx < 0 else -0.025), 1.48, -0.14), (sx, 1.48, -0.14), 0.075, 0.068, cyl_med, "alu_brushed", joints=j5, weights=w5)
    block((0.0, 1.52, -0.03), (0.17, 0.14, 0.16), 0.016, "steel_coat_slate", 5)

    # =========================================================================
    # BONE 6: upper_arm (Tapered brushed-alu forearm + avionics pack)
    # =========================================================================
    j6, w6 = _j1(6)
    mb.add_cylinder_axis((0.0, 1.54, -0.22), (0.0, 1.62, -0.72), 0.072, 0.056, cyl_hi, "alu_brushed", uv_scale=1.8, joints=j6, weights=w6)
    block((0.0, 1.64, -0.44), (0.15, 0.10, 0.28), 0.014, "steel_coat_slate", 6)
    for sx in (-0.088, 0.088):
        mb.add_tapered_beam((sx, 1.54, -0.22), (sx * 0.80, 1.62, -0.68), 0.026, 0.052, 0.020, 0.038, "steel_actuator", joints=j6, weights=w6)
    if lod <= 1:
        mb.add_cylinder_axis((0.0, 1.45, -0.18), (0.0, 1.54, -0.34), 0.020, 0.018, cyl_lo, "steel_coat_slate", rings=flex_r, skin_fn=_blend_fn(5, 6))
    if add_fine:
        for rz in (-0.30, -0.58):
            mb.add_cylinder_axis((0.0, 1.56 + (-rz - 0.22) * 0.14, rz - 0.015), (0.0, 1.56 + (-rz - 0.22) * 0.14, rz + 0.015), 0.074, 0.074, cyl_med, "steel_actuator", joints=j6, weights=w6)

    # =========================================================================
    # BONE 7: wrist_roll (Rotary wrist actuator & flange collar)
    # =========================================================================
    j7, w7 = _j1(7)
    mb.add_cylinder_axis((0.0, 1.62, -0.70), (0.0, 1.62, -0.84), 0.064, 0.058, cyl_hi, "steel_actuator", uv_scale=2.2, joints=j7, weights=w7)
    mb.add_cylinder_axis((0.0, 1.62, -0.81), (0.0, 1.62, -0.855), 0.074, 0.074, cyl_med, "alu_brushed", joints=j7, weights=w7)
    if add_fine:
        for bi in range(6):
            ang = (2.0 * math.pi * bi) / 6.0
            bx, by = math.cos(ang) * 0.062, 1.62 + math.sin(ang) * 0.062
            mb.add_box((bx, by, -0.83), (0.014, 0.014, 0.055), "steel_coat_slate", joints=j7, weights=w7)

    # =========================================================================
    # BONE 8: gimbal_yaw (U-shaped stabilized gimbal yoke bracket)
    # =========================================================================
    j8, w8 = _j1(8)
    mb.add_cylinder_axis((0.0, 1.62, -0.855), (0.0, 1.62, -0.90), 0.048, 0.045, cyl_med, "steel_coat_slate", joints=j8, weights=w8)
    block((0.0, 1.62, -0.905), (0.25, 0.058, 0.046), 0.008, "alu_brushed", 8)
    for sx in (-0.115, 0.115):
        block((sx, 1.62, -0.955), (0.028, 0.058, 0.11), 0.006, "alu_brushed", 8)
        if lod <= 1:
            mb.add_cylinder_axis((sx - 0.018, 1.62, -0.98), (sx + 0.018, 1.62, -0.98), 0.026, 0.026, cyl_lo, "steel_actuator", joints=j8, weights=w8)

    # =========================================================================
    # BONE 9: sensor_head_pitch (Multi-spectral optical/lidar inspection head)
    # =========================================================================
    j9, w9 = _j1(9)
    block((0.0, 1.62, -0.99), (0.185, 0.145, 0.175), 0.018, "alu_brushed", 9)
    mb.add_box((0.0, 1.69, -1.095), (0.19, 0.016, 0.065), "steel_coat_slate", joints=j9, weights=w9)
    mb.add_cylinder_axis((-0.032, 1.62, -1.075), (-0.032, 1.62, -1.115), 0.050, 0.046, cyl_hi, "steel_actuator", joints=j9, weights=w9)
    mb.add_cylinder_axis((-0.032, 1.62, -1.090), (-0.032, 1.62, -1.112), 0.039, 0.038, cyl_hi, "optical_lens", joints=j9, weights=w9)
    if lod <= 1:
        mb.add_cylinder_axis((0.052, 1.635, -1.075), (0.052, 1.635, -1.105), 0.024, 0.022, cyl_med, "steel_actuator", joints=j9, weights=w9)
        mb.add_cylinder_axis((0.052, 1.635, -1.088), (0.052, 1.635, -1.104), 0.017, 0.017, cyl_med, "optical_lens", joints=j9, weights=w9)
    if lod == 0:
        mb.add_cylinder_axis((0.052, 1.585, -1.076), (0.052, 1.585, -1.088), 0.009, 0.008, cyl_lo, "status_led_amber", joints=j9, weights=w9)
    else:
        mb.add_box((0.052, 1.585, -1.082), (0.016, 0.016, 0.012), "status_led_amber", joints=j9, weights=w9)
    if lod <= 1:
        mb.add_box((0.0, 1.715, -0.975), (0.055, 0.038, 0.085), "steel_coat_slate", joints=j9, weights=w9)

    return mb


def _quat_axis_angle(axis: tuple[float, float, float], angle_rad: float) -> tuple[float, float, float, float]:
    """Return unit quaternion (x, y, z, w) for rotation around axis by angle_rad."""
    ax, ay, az = axis
    al = math.sqrt(ax * ax + ay * ay + az * az)
    ax, ay, az = ax / al, ay / al, az / al
    half = 0.5 * angle_rad
    s = math.sin(half)
    c = math.cos(half)
    return (ax * s, ay * s, az * s, c)


def _sample_rot_track(
    node_idx: int,
    duration: float,
    steps: int,
    axis: tuple[float, float, float],
    angle_fn: Callable[[float], float],
) -> tuple[int, str, np.ndarray, np.ndarray]:
    times = np.linspace(0.0, duration, steps + 1, dtype=np.float32)
    quats = np.zeros((steps + 1, 4), dtype=np.float32)
    prev: np.ndarray | None = None
    for i, t in enumerate(times):
        u = float(t) / duration
        q = np.array(_quat_axis_angle(axis, angle_fn(u)), dtype=np.float64)
        q /= np.linalg.norm(q)
        if prev is not None and float(np.dot(q, prev)) < 0.0:
            q = -q
        quats[i] = q.astype(np.float32)
        prev = q
    return (node_idx, "rotation", times, quats)


def _sample_trans_track(
    node_idx: int,
    duration: float,
    steps: int,
    base_pos: tuple[float, float, float],
    delta_fn: Callable[[float], tuple[float, float, float]],
) -> tuple[int, str, np.ndarray, np.ndarray]:
    times = np.linspace(0.0, duration, steps + 1, dtype=np.float32)
    vals = np.zeros((steps + 1, 3), dtype=np.float32)
    for i, t in enumerate(times):
        u = float(t) / duration
        dx, dy, dz = delta_fn(u)
        vals[i] = (base_pos[0] + dx, base_pos[1] + dy, base_pos[2] + dz)
    return (node_idx, "translation", times, vals)


def generate_articulated_unit(materials: dict[str, PBRMaterialBundle]) -> dict[str, Any]:
    out_path = CHARACTERS_DIR / "articulated_unit_rig.glb"
    asm = GLBAssembler(materials)

    lod_meshes = []
    lod_tris: dict[str, int] = {}
    b_min = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    b_max = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    used_mats: set[str] = set()

    for lod in (0, 1, 2):
        mb = _build_articulated_unit_lod(lod)
        m_idx = asm.add_mesh(f"ArticulatedUnit_LOD{lod}", mb)
        lod_meshes.append(m_idx)
        lod_tris[f"LOD{lod}"] = mb.triangle_count()
        used_mats.update(mb.buckets.keys())
        if lod == 0:
            b_min, b_max = mb.bounds()

    # Node 0: Root; Nodes 1..10: 10 skeleton joints; Nodes 11..13: LOD0, LOD1, LOD2 skinned meshes
    root_idx = asm.add_node({"name": "ArticulatedUnitRoot", "children": [1, 11, 12, 13]})
    assert root_idx == 0

    joint_node_indices: list[int] = []
    # Precompute children per bone
    bone_children: dict[int, list[int]] = {i: [] for i in range(len(RIG_BONES))}
    for bi, (_, parent, _) in enumerate(RIG_BONES):
        if parent is not None:
            bone_children[parent].append(1 + bi)

    for bi, (bname, _, local_t) in enumerate(RIG_BONES):
        nd: dict[str, Any] = {
            "name": bname,
            "translation": [float(local_t[0]), float(local_t[1]), float(local_t[2])],
            "rotation": [0.0, 0.0, 0.0, 1.0],
            "scale": [1.0, 1.0, 1.0],
        }
        if bone_children[bi]:
            nd["children"] = bone_children[bi]
        n_idx = asm.add_node(nd)
        joint_node_indices.append(n_idx)

    world_pos = _rig_world_positions()
    skin_idx = asm.add_skin("ArticulatedUnitSkin", joint_node_indices, joint_node_indices[0], world_pos)

    for lod in (0, 1, 2):
        asm.add_node({"name": f"LOD{lod}", "mesh": lod_meshes[lod], "skin": skin_idx})

    # Bone node index shortcuts (node = 1 + bone_id)
    n_turret = joint_node_indices[1]
    n_counter = joint_node_indices[2]
    n_shoulder = joint_node_indices[3]
    n_elbow = joint_node_indices[5]
    n_wrist = joint_node_indices[7]
    n_gimbal = joint_node_indices[8]
    n_head = joint_node_indices[9]

    counter_base = RIG_BONES[2][2]

    # Animation 1: idle_scan (4.0s seamless horizontal optical survey sweep)
    idle_dur = 4.0
    idle_tracks = [
        _sample_rot_track(n_turret, idle_dur, 32, (0, 1, 0), lambda u: math.radians(22.0) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_shoulder, idle_dur, 32, (1, 0, 0), lambda u: math.radians(2.5) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_elbow, idle_dur, 32, (1, 0, 0), lambda u: math.radians(-3.0) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_gimbal, idle_dur, 32, (0, 1, 0), lambda u: math.radians(14.0) * math.sin(4.0 * math.pi * u)),
        _sample_rot_track(n_head, idle_dur, 32, (1, 0, 0), lambda u: math.radians(6.0) * math.sin(2.0 * math.pi * u + math.pi * 0.5)),
        _sample_trans_track(n_counter, idle_dur, 32, counter_base, lambda u: (0.0, 0.0, 0.008 * math.sin(2.0 * math.pi * u))),
    ]
    asm.add_animation("idle_scan", idle_tracks)

    # Animation 2: articulate_cycle (3.2s seamless full-arm inspection reach & retract)
    art_dur = 3.2
    art_tracks = [
        _sample_rot_track(n_turret, art_dur, 32, (0, 1, 0), lambda u: math.radians(32.0) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_shoulder, art_dur, 32, (1, 0, 0), lambda u: math.radians(14.0) * (0.5 - 0.5 * math.cos(2.0 * math.pi * u))),
        _sample_rot_track(n_elbow, art_dur, 32, (1, 0, 0), lambda u: math.radians(-22.0) * (0.5 - 0.5 * math.cos(2.0 * math.pi * u))),
        _sample_rot_track(n_wrist, art_dur, 32, (0, 0, 1), lambda u: math.radians(26.0) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_gimbal, art_dur, 32, (0, 1, 0), lambda u: math.radians(-18.0) * math.sin(2.0 * math.pi * u)),
        _sample_rot_track(n_head, art_dur, 32, (1, 0, 0), lambda u: math.radians(-16.0) * (0.5 - 0.5 * math.cos(2.0 * math.pi * u))),
        _sample_trans_track(n_counter, art_dur, 32, counter_base, lambda u: (0.0, 0.0, 0.024 * (0.5 - 0.5 * math.cos(2.0 * math.pi * u)))),
    ]
    asm.add_animation("articulate_cycle", art_tracks)

    glb_bytes = asm.write(out_path, scene_roots=[0])
    return _build_manifest_entry(
        out_path,
        glb_bytes,
        lod_tris,
        len(RIG_BONES),
        True,
        ["idle_scan", "articulate_cycle"],
        b_min,
        b_max,
        used_mats,
        materials,
        bone_names=[b[0] for b in RIG_BONES],
    )


def _build_manifest_entry(
    out_path: Path,
    glb_bytes: bytes,
    lod_tris: dict[str, int],
    bone_count: int,
    has_skins: bool,
    animations: list[str],
    b_min: np.ndarray,
    b_max: np.ndarray,
    used_mats: set[str],
    materials: dict[str, PBRMaterialBundle],
    bone_names: list[str] | None = None,
) -> dict[str, Any]:
    non_metal_mins = [materials[m].albedo_srgb_min for m in used_mats if not materials[m].is_metal]
    non_metal_maxs = [materials[m].albedo_srgb_max for m in used_mats if not materials[m].is_metal]
    metal_mins = [materials[m].albedo_srgb_min for m in used_mats if materials[m].is_metal]
    metal_maxs = [materials[m].albedo_srgb_max for m in used_mats if materials[m].is_metal]

    albedo_range: dict[str, list[int]] = {}
    if non_metal_mins:
        albedo_range["non_metal_srgb"] = [min(non_metal_mins), max(non_metal_maxs)]
    if metal_mins:
        albedo_range["metal_srgb"] = [min(metal_mins), max(metal_maxs)]
    albedo_range["overall_srgb"] = [
        min(materials[m].albedo_srgb_min for m in used_mats),
        max(materials[m].albedo_srgb_max for m in used_mats),
    ]

    size = b_max - b_min
    entry: dict[str, Any] = {
        "filename": out_path.name,
        "path": f"assets/characters/{out_path.name}",
        "size_bytes": len(glb_bytes),
        "sha256": hashlib.sha256(glb_bytes).hexdigest(),
        "spdx_license": "MIT",
        "lod_triangles": lod_tris,
        "total_triangles": sum(lod_tris.values()),
        "bone_count": bone_count,
        "has_skins": has_skins,
        "has_tangents": True,
        "has_normal_gl": True,
        "has_orm": True,
        "albedo_srgb_range": albedo_range,
        "animations": animations,
        "bounding_box_m": {
            "min": [round(float(x), 4) for x in b_min],
            "max": [round(float(x), 4) for x in b_max],
            "size": [round(float(x), 4) for x in size],
        },
    }
    if bone_names is not None:
        entry["bones"] = bone_names
    return entry


def main() -> int:
    check_kill_switch()
    CHARACTERS_DIR.mkdir(parents=True, exist_ok=True)

    materials = build_pbr_materials(size=256)
    entries = [
        generate_barrier_concrete(materials),
        generate_sensor_pylon(materials),
        generate_articulated_unit(materials),
    ]

    manifest = {
        "schema_version": "2.0",
        "project": "StudioHQ Proving Ground 3D",
        "room": "room_04_3d_anim",
        "engine_target": "Godot 4.7.2-stable Mobile Vulkan (AgX)",
        "spdx_license": "MIT",
        "conventions": {
            "units": "1 unit = 1 meter",
            "forward_axis": "-Z",
            "up_axis": "+Y",
            "pivot": "bottom-center (0, 0, 0)",
            "normal_convention": "NormalGL (+Y green, OpenGL tangent-space)",
            "orm_packing": "R=AO, G=Roughness, B=Metallic",
            "albedo_clamp_srgb": {
                "non_metal": [NON_METAL_SRGB_MIN, NON_METAL_SRGB_MAX],
                "metal": [METAL_SRGB_MIN, METAL_SRGB_MAX],
            },
            "max_emissive_factor": 0.4,
        },
        "assets": entries,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    for e in entries:
        lods = e["lod_triangles"]
        ratio1 = lods["LOD1"] / max(lods["LOD0"], 1) * 100.0
        ratio2 = lods["LOD2"] / max(lods["LOD0"], 1) * 100.0
        print(
            f"[OK] {e['filename']}: {e['size_bytes']} B | "
            f"LOD0={lods['LOD0']} LOD1={lods['LOD1']} ({ratio1:.1f}%) LOD2={lods['LOD2']} ({ratio2:.1f}%) "
            f"total={e['total_triangles']} | bones={e['bone_count']} | "
            f"sRGB={e['albedo_srgb_range']['overall_srgb']} | sha256={e['sha256'][:12]}..."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
