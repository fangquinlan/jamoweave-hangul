"""Generate compatible Hangul master outlines from cubic source contours.

The solver samples stroke walls and white gaps, fits weighted linear constraints,
then checks and, when necessary, backs off the proposed deformation. Regular,
initial, vowel, final and tone glyphs retain the source coordinate conventions.
See ALGORITHM.md for the anisotropic-distance derivation and validation limits.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Tuple, Optional

import numpy as np
from scipy.sparse import coo_matrix
from shapely.geometry import Polygon, LineString, Point


class CubicOutline:
    """Topology-preserving representation of a CFF glyph's cubic/linear contours."""

    def __init__(self, X, is_cubic, p0, p1, p2, p3, contour_of_seg, contour_pt_ranges, n_contours):
        self.X = np.asarray(X, dtype=float)
        self.is_cubic = np.asarray(is_cubic, dtype=bool)
        self.p0 = np.asarray(p0, dtype=int)
        self.p1 = np.asarray(p1, dtype=int)
        self.p2 = np.asarray(p2, dtype=int)
        self.p3 = np.asarray(p3, dtype=int)
        self.contour_of_seg = np.asarray(contour_of_seg, dtype=int)
        self.contour_pt_ranges = list(contour_pt_ranges)
        self.n_contours = n_contours

    @property
    def n_pts(self) -> int:
        return len(self.X)

    @property
    def n_segs(self) -> int:
        return len(self.is_cubic)

    @classmethod
    def from_recording(cls, value) -> "CubicOutline":
        X: List[Tuple[float, float]] = []
        is_cubic: List[bool] = []
        p0: List[int] = []
        p1: List[int] = []
        p2: List[int] = []
        p3: List[int] = []
        contour_of_seg: List[int] = []
        contour_pt_ranges: List[Tuple[int, int]] = []

        c_idx = 0
        c_start_pt = 0
        start_idx = None
        cur_idx = None

        def close_current():
            nonlocal c_idx, start_idx, cur_idx
            if start_idx is None:
                return
            if cur_idx != start_idx:
                pa = X[cur_idx]
                pb = X[start_idx]
                if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) > 1e-6:
                    is_cubic.append(False)
                    p0.append(cur_idx)
                    p1.append(cur_idx)
                    p2.append(start_idx)
                    p3.append(start_idx)
                    contour_of_seg.append(c_idx)
            contour_pt_ranges.append((c_start_pt, len(X)))
            c_idx += 1
            start_idx = None
            cur_idx = None

        for op, pts in value:
            if op == "moveTo":
                if start_idx is not None:
                    close_current()
                c_start_pt = len(X)
                start_idx = len(X)
                X.append((float(pts[0][0]), float(pts[0][1])))
                cur_idx = start_idx
            elif op == "lineTo":
                pt = (float(pts[0][0]), float(pts[0][1]))
                if math.hypot(pt[0] - X[cur_idx][0], pt[1] - X[cur_idx][1]) < 1e-6:
                    continue
                if start_idx is not None and math.hypot(pt[0] - X[start_idx][0], pt[1] - X[start_idx][1]) < 1e-6:
                    end_idx = start_idx
                else:
                    end_idx = len(X)
                    X.append(pt)
                is_cubic.append(False)
                p0.append(cur_idx)
                p1.append(cur_idx)
                p2.append(end_idx)
                p3.append(end_idx)
                contour_of_seg.append(c_idx)
                cur_idx = end_idx
            elif op == "curveTo":
                c1 = (float(pts[0][0]), float(pts[0][1]))
                c2 = (float(pts[1][0]), float(pts[1][1]))
                ep = (float(pts[2][0]), float(pts[2][1]))
                i1 = len(X); X.append(c1)
                i2 = len(X); X.append(c2)
                if start_idx is not None and math.hypot(ep[0] - X[start_idx][0], ep[1] - X[start_idx][1]) < 1e-6:
                    i3 = start_idx
                else:
                    i3 = len(X); X.append(ep)
                is_cubic.append(True)
                p0.append(cur_idx)
                p1.append(i1)
                p2.append(i2)
                p3.append(i3)
                contour_of_seg.append(c_idx)
                cur_idx = i3
            elif op in ("closePath", "endPath"):
                close_current()
            else:
                raise ValueError(f"Unsupported pen op: {op}")

        if start_idx is not None:
            close_current()

        X_arr = np.array(X, dtype=float) if X else np.zeros((0, 2), dtype=float)
        return cls(X_arr, is_cubic, p0, p1, p2, p3, contour_of_seg, contour_pt_ranges, c_idx)

    def eval_seg(self, m: int, t: np.ndarray, X=None) -> np.ndarray:
        X = self.X if X is None else X
        t = np.asarray(t, dtype=float)
        if not self.is_cubic[m]:
            return (1.0 - t)[:, None] * X[self.p0[m]] + t[:, None] * X[self.p3[m]]
        mt = 1.0 - t
        return (
            (mt ** 3)[:, None] * X[self.p0[m]]
            + (3.0 * mt ** 2 * t)[:, None] * X[self.p1[m]]
            + (3.0 * mt * t ** 2)[:, None] * X[self.p2[m]]
            + (t ** 3)[:, None] * X[self.p3[m]]
        )

    def eval_tangent(self, m: int, t: float, X=None) -> np.ndarray:
        X = self.X if X is None else X
        if not self.is_cubic[m]:
            v = X[self.p3[m]] - X[self.p0[m]]
        else:
            mt = 1.0 - t
            v = (
                3.0 * mt ** 2 * (X[self.p1[m]] - X[self.p0[m]])
                + 6.0 * mt * t * (X[self.p2[m]] - X[self.p1[m]])
                + 3.0 * t ** 2 * (X[self.p3[m]] - X[self.p2[m]])
            )
            if math.hypot(v[0], v[1]) < 1e-7:
                v = X[self.p3[m]] - X[self.p0[m]]
        n = math.hypot(v[0], v[1])
        return v / n if n > 1e-9 else np.array([1.0, 0.0])

    def seg_weights(self, m: int, t: float) -> Tuple[Tuple[int, ...], Tuple[float, ...]]:
        if not self.is_cubic[m]:
            return (int(self.p0[m]), int(self.p3[m])), (1.0 - t, t)
        mt = 1.0 - t
        return (
            (int(self.p0[m]), int(self.p1[m]), int(self.p2[m]), int(self.p3[m])),
            (mt ** 3, 3.0 * mt ** 2 * t, 3.0 * mt * t ** 2, t ** 3),
        )

    def flatten(self, X=None, curve_steps: int = 8) -> List[np.ndarray]:
        X = self.X if X is None else X
        rings = []
        ts_c = np.linspace(0.0, 1.0, curve_steps, endpoint=False)
        for k in range(self.n_contours):
            segs = np.nonzero(self.contour_of_seg == k)[0]
            if len(segs) == 0:
                continue
            pts = []
            for m in segs:
                if self.is_cubic[m]:
                    pts.append(self.eval_seg(m, ts_c, X))
                else:
                    pts.append(X[self.p0[m]:self.p0[m] + 1])
            ring = np.vstack(pts)
            if len(ring) >= 3:
                rings.append(ring)
        return rings

    def flatten_with_origin(self, X=None, curve_steps: int = 12):
        X = self.X if X is None else X
        A_list, B_list = [], []
        seg_ids, t0_list, t1_list, c_ids = [], [], [], []
        ts_c = np.linspace(0.0, 1.0, curve_steps + 1)
        for m in range(self.n_segs):
            c = int(self.contour_of_seg[m])
            if self.is_cubic[m]:
                pts = self.eval_seg(m, ts_c, X)
                for j in range(curve_steps):
                    A_list.append(pts[j])
                    B_list.append(pts[j + 1])
                    seg_ids.append(m)
                    t0_list.append(ts_c[j])
                    t1_list.append(ts_c[j + 1])
                    c_ids.append(c)
            else:
                A_list.append(X[self.p0[m]])
                B_list.append(X[self.p3[m]])
                seg_ids.append(m)
                t0_list.append(0.0)
                t1_list.append(1.0)
                c_ids.append(c)
        if not A_list:
            return (np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0, int),
                    np.zeros(0, float), np.zeros(0, float), np.zeros(0, int))
        return (
            np.array(A_list, float),
            np.array(B_list, float),
            np.array(seg_ids, int),
            np.array(t0_list, float),
            np.array(t1_list, float),
            np.array(c_ids, int),
        )

    def bbox(self, X=None) -> np.ndarray:
        rings = self.flatten(X, curve_steps=10)
        if not rings:
            return np.array([0.0, 0.0, 0.0, 0.0])
        allp = np.vstack(rings)
        return np.array([allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max()])


def signed_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def find_self_intersections(o: CubicOutline, X_new: np.ndarray, contour_k: int, steps: int = 8):
    """Find non-adjacent segment pairs (m1, t1, m2, t2) on contour_k that intersect in X_new."""
    segs = np.nonzero(o.contour_of_seg == contour_k)[0]
    M = len(segs)
    if M < 3:
        return []
    lines = []
    ts_c = np.linspace(0.0, 1.0, steps + 1)
    for m in segs:
        if o.is_cubic[m]:
            pts = o.eval_seg(m, ts_c, X_new)
        else:
            pts = np.vstack([X_new[o.p0[m]], X_new[o.p3[m]]])
        lines.append((int(m), LineString(pts), pts))
    hits = []
    for a in range(M):
        m1, l1, pts1 = lines[a]
        for b in range(a + 2, M):
            if a == 0 and b == M - 1:
                continue
            m2, l2, pts2 = lines[b]
            if l1.intersects(l2):
                pts1_0 = o.eval_seg(m1, np.linspace(0.0, 1.0, 9), o.X) if o.is_cubic[m1] else o.eval_seg(m1, np.linspace(0.0, 1.0, 5), o.X)
                pts2_0 = o.eval_seg(m2, np.linspace(0.0, 1.0, 9), o.X) if o.is_cubic[m2] else o.eval_seg(m2, np.linspace(0.0, 1.0, 5), o.X)
                t1_grid = np.linspace(0.0, 1.0, len(pts1_0))
                t2_grid = np.linspace(0.0, 1.0, len(pts2_0))
                diff = pts2_0[None, :, :] - pts1_0[:, None, :]
                dist2 = diff[:, :, 0] ** 2 + diff[:, :, 1] ** 2
                idx_min = int(np.argmin(dist2))
                i1, i2 = divmod(idx_min, len(pts2_0))
                v0 = pts2_0[i2] - pts1_0[i1]
                d0 = float(math.hypot(v0[0], v0[1]))
                if d0 > 1.0:
                    hits.append((m1, float(t1_grid[i1]), m2, float(t2_grid[i2]), v0 / d0, d0))
    return hits


def validate_outline(o: CubicOutline, X_new: np.ndarray, geom: dict) -> Tuple[bool, str, int]:
    """Return (is_valid, reason, bad_contour_idx_or_minus1)."""
    rings = o.flatten(X_new, curve_steps=10)
    orig_areas = geom["areas"]
    if len(rings) != len(orig_areas):
        return False, "contour_count_mismatch", -1
    polys = []
    for k, (r, a0) in enumerate(zip(rings, orig_areas)):
        a1 = signed_area(r)
        if abs(a0) > 50.0 and a0 * a1 <= 0:
            return False, f"contour_{k}_inverted", k
        if abs(a0) > 100.0 and abs(a1) < 25.0:
            return False, f"contour_{k}_collapsed", k
        poly = Polygon(r)
        if geom["orig_contour_valid"][k] and not poly.is_valid:
            return False, f"contour_{k}_self_intersect", k
        polys.append(poly)

    for hk, parent_k in geom["hole_parents"].items():
        hp = polys[hk]
        op = polys[parent_k]
        if not (op.contains(hp) or (op.intersection(hp).area > 0.98 * hp.area)):
            return False, f"hole_{hk}_escaped", hk

    for i, j in geom["disjoint_outer_pairs"]:
        pi, pj = polys[i], polys[j]
        if pi.intersects(pj):
            if pi.intersection(pj).area > 15.0:
                return False, f"outer_collision_{i}_{j}", -1
    return True, "ok", -1


@dataclass
class SolverParams:
    t_ref_v: float = 86.0
    t_ref_h: float = 74.0
    y_center: float = 323.5
    # Structural & geometric weights
    w_axis_align: float = 550.0
    w_oval_sym: float = 750.0       # Encourages symmetric four-cubic ovals
    w_oval_wall: float = 120.0      # Clean wall-thickness drive on paired oval rings
    w_oval_center: float = 250.0    # Concentricity of outer + inner oval rings
    w_stem_normal: float = 52.0
    w_stem_tangent: float = 0.0     # Disabled: curved arcs (ㅇ, ㄱ) must expand freely along tangent!
    w_slope_align: float = 280.0    # Preserves exact slope of near-vertical/near-horizontal straight legs (ㅍ!)
    w_curved_slope: float = 32.0    # Preserves gentle upward sweep on curved horizontal bars (ㄷ/ㄴ/ㄹ/ㅍ bottom bar!)
    w_tjunc_align: float = 120.0    # Aligns collinear stem walls across T-junctions & outer/hole contours (꿻, 뼐!)
    w_handle_prop: float = 24.0
    w_handle_vec: float = 14.0
    w_smooth_g1: float = 55.0
    w_micro_step: float = 32.0
    w_apex_bevel: float = 85.0      # Keeps ㅿ triangle tips razor-sharp instead of blunting to 96u!
    w_gap_soft: float = 0.22
    w_gap_soft_wh: float = 1.25
    w_gap_floor: float = 360.0
    w_guard_floor: float = 450.0
    w_throat_floor: float = 520.0   # Prevents internal Y-junction/crotch pinching (뢪 bottom ㅈ!)
    w_tick_soft: float = 0.0        # One-sided floor only so ticks lengthen naturally at Thin/Light!
    w_tick_floor: float = 220.0     # Active-set floor so ticks NEVER shrink into stubby pimples!
    w_edge_len: float = 0.08
    w_cap_dir: float = 14.0
    w_cap_len: float = 26.0         # Scales slanted stroke end-caps (eliminates 쫎 triangular beak!)
    w_outer_frame: float = 24.0
    w_sub_frame: float = 12.0       # Gentle anchor for outer contour apices inside multi-contour glyphs (ㅿ!)
    w_sub_bbox: float = 4.5         # Gentle per-contour bbox anchor (stops ㅐ from blowing past ㅅ in 탨 or crushing ㅊ in 챜!)
    w_twin_align: float = 65.0      # Locks twin/side-by-side outer contours sharing yMax/yMin (ㄸ in 뗿, ㅆ in 쌁, ㅉ in 쨀!)
    w_prior_outer: float = 0.42
    w_prior_inner: float = 0.04
    w_slot_pin: float = 700.0
    w_dot_rigidity: float = 400.0
    # Gap floor & frame expansion calibrated on Naver NanumBarunGothic
    gap_floor_min_abs: float = 24.0
    gap_floor_rel: float = 0.28
    outer_expand_v: float = 0.14
    outer_expand_h: float = 0.15
    max_iters: int = 8
    max_repair_passes: int = 5


def _detect_oval_4cubic(o: CubicOutline, k: int, X: np.ndarray, area_abs: float):
    """Detect if contour `k` is a clean 4-cubic-arc super-ellipse (ㅇ, ㅎ/ㆁ/ᅙ hole, ㆍ)."""
    segs = np.nonzero(o.contour_of_seg == k)[0]
    if len(segs) != 4:
        return None
    if not np.all(o.is_cubic[segs]):
        return None
    on_ids = [int(o.p0[m]) for m in segs]
    if len(set(on_ids)) != 4:
        return None
    pts_on = X[on_ids]
    x0, x1 = float(pts_on[:, 0].min()), float(pts_on[:, 0].max())
    y0, y1 = float(pts_on[:, 1].min()), float(pts_on[:, 1].max())
    w, h = x1 - x0, y1 - y0
    if w < 18.0 or h < 18.0:
        return None
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    ell_area = math.pi * (w * 0.5) * (h * 0.5)
    ell_fit = area_abs / max(ell_area, 1.0)
    if not (0.90 <= ell_fit <= 1.15):
        return None
    i_E = on_ids[int(np.argmax(pts_on[:, 0]))]
    i_W = on_ids[int(np.argmin(pts_on[:, 0]))]
    i_N = on_ids[int(np.argmax(pts_on[:, 1]))]
    i_S = on_ids[int(np.argmin(pts_on[:, 1]))]
    if len({i_E, i_W, i_N, i_S}) != 4:
        return None
    if abs(X[i_N, 0] - cx) > 0.12 * w or abs(X[i_S, 0] - cx) > 0.12 * w:
        return None
    if abs(X[i_E, 1] - cy) > 0.12 * h or abs(X[i_W, 1] - cy) > 0.12 * h:
        return None

    arc_specs = []
    for m in segs:
        a, h1, h2, b = int(o.p0[m]), int(o.p1[m]), int(o.p2[m]), int(o.p3[m])
        a_is_ew = a in (i_E, i_W)
        b_is_ew = b in (i_E, i_W)
        if a_is_ew == b_is_ew:
            return None
        dx_ab = X[b, 0] - X[a, 0]
        dy_ab = X[b, 1] - X[a, 1]
        if abs(dx_ab) < 8.0 or abs(dy_ab) < 8.0:
            return None
        if a_is_ew:
            ky = (X[h1, 1] - X[a, 1]) / dy_ab
            kx = (X[h2, 0] - X[b, 0]) / (-dx_ab)
            arc_specs.append(("EW_to_NS", a, h1, h2, b, float(np.clip(ky, 0.35, 0.85)), float(np.clip(kx, 0.35, 0.85))))
        else:
            kx = (X[h1, 0] - X[a, 0]) / dx_ab
            ky = (X[h2, 1] - X[b, 1]) / (-dy_ab)
            arc_specs.append(("NS_to_EW", a, h1, h2, b, float(np.clip(kx, 0.35, 0.85)), float(np.clip(ky, 0.35, 0.85))))

    return {
        "contour": k,
        "i_E": i_E, "i_W": i_W, "i_N": i_N, "i_S": i_S,
        "cx": cx, "cy": cy, "rx": 0.5 * w, "ry": 0.5 * h,
        "arcs": arc_specs,
    }


def _normalize_target_thickness(d: float, k_dir: float, t_ref_dir: float) -> float:
    """Compress cross-stroke thickness variance smoothly toward font reference at Thin & Heavy.
    - Regular (k=1.0): blend = 0.0 -> 100% exact original.
    - Thin (k=0.31): blend = 0.55 -> uniform crisp hairlines across ᄣ/ㅗ/ᇰ & all Jamo!
    - Heavy (k=1.76): blend = 0.32 -> avoids fat 93u stems exploding over 73u stems!
    """
    if abs(k_dir - 1.0) < 1e-4:
        return d
    # Never inflate genuine delicate micro-strokes (< 48u) into full stems
    if d < 48.0:
        return k_dir * d
    if k_dir < 1.0:
        blend = 0.55 * min(1.0, (1.0 - k_dir) / 0.50)
    else:
        blend = 0.32 * min(1.0, (k_dir - 1.0) / 0.60)
    d_eff = (1.0 - blend) * d + blend * t_ref_dir
    return k_dir * d_eff


def analyze_glyph_geometry(o: CubicOutline, P: SolverParams):
    X = o.X
    rings = o.flatten(X, curve_steps=10)
    areas = [signed_area(r) for r in rings]
    if not areas:
        return None

    raw_polys = []
    orig_contour_valid = []
    for r in rings:
        p = Polygon(r)
        is_v = bool(p.is_valid)
        orig_contour_valid.append(is_v)
        if not is_v:
            p = p.buffer(0)
        raw_polys.append(p)

    n_c = len(rings)
    depth = [0] * n_c
    hole_parents = {}
    holes_of = {k: [] for k in range(n_c)}
    for k in range(n_c):
        pt = raw_polys[k].representative_point()
        containers = []
        for j in range(n_c):
            if j == k:
                continue
            if abs(areas[j]) > abs(areas[k]) * 1.02 and raw_polys[j].contains(pt):
                containers.append(j)
        depth[k] = len(containers)
        if depth[k] % 2 == 1:
            parent = min(containers, key=lambda j: abs(areas[j]))
            hole_parents[k] = parent
            holes_of[parent].append(k)

    is_hole_contour = [depth[k] % 2 == 1 for k in range(n_c)]
    contour_in_sign = []
    for k in range(n_c):
        is_ccw = areas[k] >= 0
        contour_in_sign.append((1.0 if is_ccw else -1.0) if not is_hole_contour[k] else (-1.0 if is_ccw else 1.0))

    outer_keys = [k for k in range(n_c) if not is_hole_contour[k]]
    disjoint_outer_pairs = []
    for ia in range(len(outer_keys)):
        for ib in range(ia + 1, len(outer_keys)):
            ka, kb = outer_keys[ia], outer_keys[ib]
            pa, pb = raw_polys[ka], raw_polys[kb]
            if (not pa.intersects(pb)) or (pa.intersection(pb).area <= 5.0):
                disjoint_outer_pairs.append((ka, kb))

    # Isolated solid dots (ㆍ, 〮, 〯, period)
    dot_contours = set()
    parent_set = set(hole_parents.values())
    for k in outer_keys:
        if k in parent_set:
            continue
        p = raw_polys[k]
        minx, miny, maxx, maxy = p.bounds
        w, h = maxx - minx, maxy - miny
        if w < 1e-3 or h < 1e-3:
            continue
        aspect = w / h
        perim = p.length
        circ = 4.0 * math.pi * p.area / max(perim * perim, 1e-6)
        if 0.72 <= aspect <= 1.38 and max(w, h) <= 2.2 * max(P.t_ref_v, P.t_ref_h) and circ >= 0.76:
            dot_contours.add(k)

    # Detect ALL 4-cubic super-ellipse contours (outer ㅇ, inner holes of ㅇ/ㅎ/ㆁ/ᅙ/ᄫ/ᄬ)!
    oval_contours = {}
    for k in range(n_c):
        if k in dot_contours:
            continue
        ov = _detect_oval_4cubic(o, k, X, abs(areas[k]))
        if ov is not None:
            oval_contours[k] = ov

    # Pair concentric oval rings (outer 4-cubic + inner 4-cubic hole!)
    oval_rings = []
    oval_ring_contours = set()
    for hk, pk in hole_parents.items():
        if hk in oval_contours and pk in oval_contours:
            if sum(1 for h2, p2 in hole_parents.items() if p2 == pk) == 1:
                o_out, o_in = oval_contours[pk], oval_contours[hk]
                tx0 = max(10.0, o_out["rx"] - o_in["rx"])
                ty0 = max(10.0, o_out["ry"] - o_in["ry"])
                oval_rings.append((pk, hk, tx0, ty0))
                oval_ring_contours.add(pk)
                oval_ring_contours.add(hk)

    # Precompute per-contour neighbor segments (prev_seg, next_seg), contour seg counts, end-caps, ticks, apex bevels!
    prev_seg = np.full(o.n_segs, -1, dtype=int)
    next_seg = np.full(o.n_segs, -1, dtype=int)
    contour_seg_cnt = np.zeros(n_c, dtype=int)
    seg_chord_lens = np.zeros(o.n_segs, float)
    for m in range(o.n_segs):
        seg_chord_lens[m] = math.hypot(*(X[o.p3[m]] - X[o.p0[m]]))
    for k in range(n_c):
        segs = np.nonzero(o.contour_of_seg == k)[0]
        M = len(segs)
        contour_seg_cnt[k] = M
        if M < 2:
            continue
        for idx_s in range(M):
            m_cur = int(segs[idx_s])
            prev_seg[m_cur] = int(segs[(idx_s - 1) % M])
            next_seg[m_cur] = int(segs[(idx_s + 1) % M])

    # Detect pure stroke end-caps (`is_end_cap`) and protruding ticks (`tick_sides`)!
    # A linear segment m is a pure stroke end-cap if its two flanking edges are antiparallel
    # (T_prev · T_next < -0.75) and its length is within stem-width range (<= 1.55 * t_ref).
    # It MUST NOT cast or receive lengthwise stem rays (fixes ᇰ m=2 top tick crushing!).
    is_end_cap = np.zeros(o.n_segs, dtype=bool)
    tick_sides = []  # (i0, i3, ax_or_none, u_x, u_y, orig_len)
    apex_bevels = [] # (i0, i3, dx, dy, orig_len) — short triangle/corner bevels (ㅿ!)
    t_max_cap = 1.55 * max(P.t_ref_v, P.t_ref_h)

    for m in range(o.n_segs):
        c = int(o.contour_of_seg[m])
        if c in dot_contours or c in oval_contours:
            continue
        mp, mn = int(prev_seg[m]), int(next_seg[m])
        if mp < 0 or mn < 0 or mp == mn:
            continue
        cln = seg_chord_lens[m]
        is_flat_cubic_cap = False
        if o.is_cubic[m] and contour_seg_cnt[c] > 4 and 14.0 <= cln <= t_max_cap:
            v_c = X[o.p3[m]] - X[o.p0[m]]
            nx_c, ny_c = -v_c[1] / cln, v_c[0] / cln
            d1_c = abs(float((X[o.p1[m], 0] - X[o.p0[m], 0]) * nx_c + (X[o.p1[m], 1] - X[o.p0[m], 1]) * ny_c))
            d2_c = abs(float((X[o.p2[m], 0] - X[o.p0[m], 0]) * nx_c + (X[o.p2[m], 1] - X[o.p0[m], 1]) * ny_c))
            if max(d1_c, d2_c) <= 0.16 * cln:
                is_flat_cubic_cap = True
        if (not o.is_cubic[m] and cln > 1.0) or is_flat_cubic_cap:
            if is_flat_cubic_cap:
                v_c = X[o.p3[m]] - X[o.p0[m]]
                T_cur = v_c / cln
            else:
                T_cur = o.eval_tangent(m, 0.5, X)
            T_p = o.eval_tangent(mp, 0.98, X)
            T_n = o.eval_tangent(mn, 0.02, X)
            dot_pn = float(T_p[0] * T_n[0] + T_p[1] * T_n[1])
            dot_pc = abs(float(T_p[0] * T_cur[0] + T_p[1] * T_cur[1]))
            dot_nc = abs(float(T_n[0] * T_cur[0] + T_n[1] * T_cur[1]))

            # 1) Pure CONVEX OUTER stroke end-cap (linear OR gently-curved cubic like 쫗 m=40 / ㅉ / ㅆ!):
            csign_c = contour_in_sign[c]
            cross_pc = float(T_p[0] * T_cur[1] - T_p[1] * T_cur[0]) * csign_c
            cross_cn = float(T_cur[0] * T_n[1] - T_cur[1] * T_n[0]) * csign_c
            rect_ok = True
            if contour_seg_cnt[c] == 4:
                avg_side = 0.5 * (seg_chord_lens[mp] + seg_chord_lens[mn])
                if cln >= 0.72 * avg_side:
                    rect_ok = False
            if rect_ok and (not is_hole_contour[c]) and cln <= t_max_cap and dot_pn < -0.75 and dot_pc < 0.85 and dot_nc < 0.85 and cross_pc > 0.42 and cross_cn > 0.42:
                is_end_cap[m] = True
                # Only treat as a protruding tick on connected contours (> 4 segs, linear perpendicular caps like ㆁ, ㅏ, ㅗ!)
                if (not o.is_cubic[m]) and contour_seg_cnt[c] > 4 and dot_pc < 0.45 and dot_nc < 0.45:
                    for ms in (mp, mn):
                        if not o.is_cubic[ms]:
                            ls = seg_chord_lens[ms]
                            if 24.0 <= ls <= 175.0:
                                ms_other = int(prev_seg[ms]) if ms == mp else int(next_seg[ms])
                                if ms_other >= 0 and ms_other != m:
                                    i0s, i3s = int(o.p0[ms]), int(o.p3[ms])
                                    v = X[i3s] - X[i0s]
                                    ux, uy = v[0] / ls, v[1] / ls
                                    tick_sides.append((i0s, i3s, ux, uy, ls))

            # 2) Sharp triangle / acute-corner bevel (linear only, e.g. ㅿ top apex L=26u & bottom corners L=17u!):
            elif (not o.is_cubic[m]) and 3.0 < cln <= 36.0 and dot_pn > -0.60 and (dot_pc > 0.18 or dot_nc > 0.18):
                i0, i3 = int(o.p0[m]), int(o.p3[m])
                apex_bevels.append((i0, i3, X[i3, 0] - X[i0, 0], X[i3, 1] - X[i0, 1], cln))

    # Flatten segments for ray casting & scanlines
    segA, segB, seg_parent, seg_t0, seg_t1, seg_c = o.flatten_with_origin(X, curve_steps=12)
    segD = segB - segA
    seg_len = np.hypot(segD[:, 0], segD[:, 1])
    valid_seg = seg_len > 1e-6
    segA, segB, segD = segA[valid_seg], segB[valid_seg], segD[valid_seg]
    seg_parent = seg_parent[valid_seg]
    seg_t0, seg_t1, seg_c = seg_t0[valid_seg], seg_t1[valid_seg], seg_c[valid_seg]
    seg_len = seg_len[valid_seg]
    segT = segD / seg_len[:, None]
    seg_in_signs = np.array([contour_in_sign[c] for c in seg_c], dtype=float)
    segN_in = np.stack([-segT[:, 1], segT[:, 0]], axis=1) * seg_in_signs[:, None]

    # Sample points along non-dot segments
    samples_m, samples_t, samples_p = [], [], []
    samples_n_in, samples_T, samples_ds, samples_sign, samples_c = [], [], [], [], []
    for m in range(o.n_segs):
        c = int(o.contour_of_seg[m])
        if c in dot_contours:
            continue
        csign = contour_in_sign[c]
        if o.is_cubic[m]:
            pts_tmp = o.eval_seg(m, np.linspace(0.0, 1.0, 9), X)
            alen = float(np.sum(np.hypot(np.diff(pts_tmp[:, 0]), np.diff(pts_tmp[:, 1]))))
            if alen < 6.0:
                continue
            n_samp = max(4, min(14, int(round(alen / 22.0))))
            ts = np.linspace(0.02, 0.98, n_samp)
        else:
            alen = float(seg_chord_lens[m])
            if alen < 6.0:
                continue
            n_samp = max(2, min(10, int(round(alen / 30.0))))
            ts = (np.arange(n_samp) + 0.5) / n_samp
        pts = o.eval_seg(m, ts, X)
        ds = alen / n_samp
        for j, t_val in enumerate(ts):
            T = o.eval_tangent(m, float(t_val), X)
            n_in = np.array([-T[1], T[0]]) * csign
            samples_m.append(m)
            samples_t.append(float(t_val))
            samples_p.append(pts[j])
            samples_n_in.append(n_in)
            samples_T.append(T)
            samples_ds.append(ds)
            samples_sign.append(csign)
            samples_c.append(c)

    def cast_rays(origins, dirs, max_dist):
        R = len(origins)
        K = len(segA)
        if R == 0 or K == 0:
            return np.full(R, -1, int), np.full(R, np.inf), np.zeros(R)
        denom = dirs[:, None, 0] * segD[None, :, 1] - dirs[:, None, 1] * segD[None, :, 0]
        diff_x = segA[None, :, 0] - origins[:, None, 0]
        diff_y = segA[None, :, 1] - origins[:, None, 1]
        num_u = diff_x * segD[None, :, 1] - diff_y * segD[None, :, 0]
        num_v = diff_x * dirs[:, None, 1] - diff_y * dirs[:, None, 0]
        with np.errstate(divide="ignore", invalid="ignore"):
            u = num_u / denom
            v = num_v / denom
        ok = (np.abs(denom) > 1e-8) & (u > 1.5) & (u < max_dist) & (v >= -1e-5) & (v <= 1.0 + 1e-5)
        u_masked = np.where(ok, u, np.inf)
        best_k = np.argmin(u_masked, axis=1)
        best_u = u_masked[np.arange(R), best_k]
        best_v = np.clip(v[np.arange(R), best_k], 0.0, 1.0)
        hit = np.isfinite(best_u)
        best_k = np.where(hit, best_k, -1)
        return best_k, best_u, best_v

    stem_pairs = []
    out_gap_pairs = []
    # Store all non-endcap non-oval-ring curved/diagonal sample metadata for Gauss-Newton re-projection!
    # Map (m1, t1) -> orig_d0 if it had an initial stem hit
    init_sample_d0 = {}

    if samples_p:
        P_arr = np.array(samples_p, float)
        N_in_arr = np.array(samples_n_in, float)
        T_arr = np.array(samples_T, float)
        t_max_stem = 1.72 * max(P.t_ref_v, P.t_ref_h)
        t_min_stem = 0.22 * min(P.t_ref_v, P.t_ref_h)

        bk, bu, bv = cast_rays(P_arr, N_in_arr, t_max_stem)
        for i in range(len(P_arr)):
            m1 = samples_m[i]
            # CRITICAL FIX (Issue 3): Stroke end-caps NEVER cast lengthwise stem rays!
            if is_end_cap[m1]:
                continue
            k = int(bk[i])
            if k < 0:
                continue
            d = float(bu[i])
            if d < t_min_stem:
                continue
            m2 = int(seg_parent[k])
            if m2 == m1 or is_end_cap[m2]:
                continue
            # Skip internal rays inside paired oval rings (handled analytically by oval_rings!)
            c1, c2 = samples_c[i], int(seg_c[k])
            if c1 in oval_ring_contours and c2 in oval_ring_contours:
                continue
            n_hit = segN_in[k]
            dot_n = float(N_in_arr[i, 0] * n_hit[0] + N_in_arr[i, 1] * n_hit[1])
            # CRITICAL FIX (Issue 1 & 4): Strict parallel-wall threshold -0.90 (25.8°) instead of -0.78 (38.7°)!
            # Eliminates bogus cross-corner rays on ㅿ triangles and 뢪 ㅈ top-bar-to-neck junctions!
            if dot_n > -0.90:
                continue
            t1 = samples_t[i]
            t2 = float(seg_t0[k] + bv[i] * (seg_t1[k] - seg_t0[k]))
            init_sample_d0[(m1, t1)] = d
            stem_pairs.append((m1, t1, m2, t2, d, N_in_arr[i], T_arr[i], samples_ds[i] * (-dot_n), samples_sign[i]))

        # Per-glyph cross-crotch outlier stem filter: rejects bogus double-leg rays spanning
        # > 1.38x the glyph's own stem thickness (fixes narrow triple-cluster ㅉㅎ in U+F264..F267!)
        if len(stem_pairs) >= 6:
            v_raw = [sp[4] for sp in stem_pairs if abs(sp[5][0]) > 0.75 and sp[4] < 105.0]
            h_raw = [sp[4] for sp in stem_pairs if abs(sp[5][1]) > 0.75 and sp[4] < 105.0]
            all_raw = [sp[4] for sp in stem_pairs if sp[4] < 105.0]
            t_bv = max(float(np.median(v_raw)) if v_raw else (float(np.median(all_raw)) if all_raw else P.t_ref_v), 60.0)
            t_bh = max(float(np.median(h_raw)) if h_raw else (float(np.median(all_raw)) if all_raw else P.t_ref_h), 55.0)
            kept_sp = []
            init_sample_d0 = {}
            for sp in stem_pairs:
                m1_, t1_, _, _, d_, n_, _, _, _ = sp
                if d_ <= 1.38 * math.hypot(t_bv * float(n_[0]), t_bh * float(n_[1])):
                    kept_sp.append(sp)
                    init_sample_d0[(m1_, t1_)] = d_
            stem_pairs = kept_sp

    # Collect diagonal/curved sample points (including uncovered bend segments like 뢪 m=42@0.35..0.95!)
    diag_samples = []  # (m1, t1, ds, csign, c1, d0_or_minus1)
    for i in range(len(samples_p)):
        m1 = samples_m[i]
        c1 = samples_c[i]
        if is_end_cap[m1] or c1 in oval_ring_contours or c1 in dot_contours:
            continue
        T1 = samples_T[i]
        if abs(T1[0]) > 0.12 and abs(T1[1]) > 0.12:
            t1 = samples_t[i]
            diag_samples.append((m1, t1, samples_ds[i], samples_sign[i], c1, init_sample_d0.get((m1, t1), -1.0)))

    if samples_p:

        bk_o, bu_o, bv_o = cast_rays(P_arr, -N_in_arr, 2.5 * max(P.t_ref_v, P.t_ref_h))
        for i in range(len(P_arr)):
            k = int(bk_o[i])
            if k < 0:
                continue
            d = float(bu_o[i])
            if d < 2.0:
                continue
            m1, t1 = samples_m[i], samples_t[i]
            m2 = int(seg_parent[k])
            if m2 == m1:
                continue
            c1, c2 = samples_c[i], int(seg_c[k])
            if c1 == c2 and c1 in oval_contours:
                continue
            n_hit = segN_in[k]
            dot_n = float(N_in_arr[i, 0] * n_hit[0] + N_in_arr[i, 1] * n_hit[1])
            if dot_n > -0.45:
                continue
            t2 = float(seg_t0[k] + bv_o[i] * (seg_t1[k] - seg_t0[k]))
            out_gap_pairs.append((m1, t1, m2, t2, d, -N_in_arr[i], samples_ds[i]))

    # Scanline white gaps AND crowding measurement!
    scan_gaps = {0: [], 1: []}
    crowding_lines = {0: [], 1: []}
    bbox = o.bbox(X)
    seg_wind_sign = np.array([
        (1.0 if areas[c] >= 0 else -1.0) * (-1.0 if is_hole_contour[c] else 1.0)
        for c in seg_c
    ], dtype=float)
    for ax in (0, 1):
        other = 1 - ax
        breaks = [bbox[other], bbox[other + 2]]
        breaks.extend(X[:, other].tolist())
        qs = np.unique(np.round(breaks, 1))
        if len(qs) < 2:
            continue
        lo, hi = qs[:-1], qs[1:]
        h = hi - lo
        keep = h >= 1.5
        lo, h = lo[keep], h[keep]
        if len(lo) == 0:
            continue
        span = max(float(qs[-1] - qs[0]), 1.0)
        lines, lweights = [], []
        for l0, dh in zip(lo, h):
            if dh >= 28.0:
                for frac in (0.25, 0.50, 0.75):
                    lines.append(l0 + frac * dh)
                    lweights.append(dh / 3.0 / span)
            elif dh >= 8.0:
                for frac in (0.28, 0.72):
                    lines.append(l0 + frac * dh)
                    lweights.append(dh / 2.0 / span)
            else:
                lines.append(l0 + 0.5 * dh)
                lweights.append(dh / span)
        lines = np.array(lines, float)
        lweights = np.array(lweights, float)
        qa, qb = segA[:, other], segB[:, other]
        pa, pb = segA[:, ax], segB[:, ax]
        cond = ((qa[None, :] <= lines[:, None]) & (qb[None, :] > lines[:, None])) | (
            (qb[None, :] <= lines[:, None]) & (qa[None, :] > lines[:, None])
        )
        li_idx, ki_idx = np.nonzero(cond)
        if len(li_idx) < 2:
            continue
        denom = qb[ki_idx] - qa[ki_idx]
        frac = (lines[li_idx] - qa[ki_idx]) / denom
        pos = pa[ki_idx] + frac * (pb[ki_idx] - pa[ki_idx])
        going = np.sign(denom) * seg_wind_sign[ki_idx]
        ord_i = np.lexsort((pos, li_idx))
        li_idx, ki_idx, frac, pos, going = li_idx[ord_i], ki_idx[ord_i], frac[ord_i], pos[ord_i], going[ord_i]
        first = np.r_[True, li_idx[1:] != li_idx[:-1]]
        wind = np.cumsum(going)
        st = np.maximum.accumulate(np.where(first, np.arange(len(li_idx)), 0))
        wind = wind - np.where(st > 0, wind[st - 1], 0.0)
        same_l = li_idx[1:] == li_idx[:-1]
        run_d = pos[1:] - pos[:-1]
        is_ink = same_l & (np.abs(wind[:-1]) >= 0.5)
        is_white = same_l & (np.abs(wind[:-1]) < 0.5)

        t_cap_ink = 1.65 * (P.t_ref_v if ax == 0 else P.t_ref_h)
        n_lines = len(lines)
        l_ink = np.zeros(n_lines)
        l_gap = np.zeros(n_lines)
        l_gcnt = np.zeros(n_lines)
        for idx in np.nonzero(is_ink)[0]:
            d = float(run_d[idx])
            if 10.0 < d < t_cap_ink:
                l_ink[li_idx[idx]] += d
        for idx in np.nonzero(is_white)[0]:
            d = float(run_d[idx])
            if d < 1.5:
                continue
            l_gap[li_idx[idx]] += d
            l_gcnt[li_idx[idx]] += 1.0
            k1, k2 = int(ki_idx[idx]), int(ki_idx[idx + 1])
            c1, c2 = int(seg_c[k1]), int(seg_c[k2])
            if c1 == c2 and c1 in oval_contours:
                continue
            m1, m2 = int(seg_parent[k1]), int(seg_parent[k2])
            t1 = float(seg_t0[k1] + frac[idx] * (seg_t1[k1] - seg_t0[k1]))
            t2 = float(seg_t0[k2] + frac[idx + 1] * (seg_t1[k2] - seg_t0[k2]))
            scan_gaps[ax].append((m1, t1, m2, t2, d, float(lweights[li_idx[idx]])))

        for l_i in range(n_lines):
            if l_ink[l_i] > 1.5 * (P.t_ref_v if ax == 0 else P.t_ref_h) and l_gcnt[l_i] >= 1:
                crowding_lines[ax].append((l_ink[l_i], l_gap[l_i], l_gcnt[l_i], float(lweights[l_i])))

    # Count stem hits per segment to identify unbacked slanted stroke end-caps (쫎 m=8!)
    seg_sp_count = np.zeros(o.n_segs, dtype=int)
    for sp in stem_pairs:
        seg_sp_count[sp[0]] += 1
        seg_sp_count[sp[2]] += 1

    # Structural constraints
    vert_pairs, horz_pairs = [], []
    near_axis_slopes = []   # (i0, i3, main_ax, slope_ratio) — preserves nearly-V/H straight legs (ㅍ!)
    curved_bar_slopes = []  # (i0, i3, main_ax, orig_delta_other) — preserves gentle upward sweep on ㅍ bottom bar!
    handle_props, handle_vecs = [], []
    micro_steps, stub_steps, short_diag_lines, edge_guards = [], [], [], []
    apex_bevel_segs = {(a, b) for a, b, _, _, _ in apex_bevels}

    h_bar_edges = []  # (contour, seg_m, i0, i3, y_mid, x_lo, x_hi, n_in_y_sign)
    v_bar_edges = []  # (contour, seg_m, i0, i3, x_mid, y_lo, y_hi, n_in_x_sign)

    for m in range(o.n_segs):
        c = int(o.contour_of_seg[m])
        if c in dot_contours or c in oval_contours:
            continue
        i0, i1, i2, i3 = int(o.p0[m]), int(o.p1[m]), int(o.p2[m]), int(o.p3[m])
        cdx, cdy = X[i3, 0] - X[i0, 0], X[i3, 1] - X[i0, 1]
        cln = seg_chord_lens[m]
        if cln > 0.05:
            edge_guards.append((i0, i3, cdx, cdy, 0.20))

        # Store true inward-normal sign (so outer & hole contours on the SAME wall side align seamlessly!)
        csign_m = contour_in_sign[c]
        if abs(cdx) >= 30.0 and abs(cdy) <= 10.0:
            # Tangent is (+1,0) if cdx>0 else (-1,0); inward normal y = T_x * csign_m
            ny_sign = (1 if cdx > 0 else -1) * (1 if csign_m > 0 else -1)
            h_bar_edges.append((c, m, i0, i3, 0.5 * (X[i0, 1] + X[i3, 1]),
                                min(X[i0, 0], X[i3, 0]), max(X[i0, 0], X[i3, 0]), ny_sign))
        if abs(cdy) >= 30.0 and abs(cdx) <= 10.0:
            # Tangent is (0,+1) if cdy>0 else (0,-1); inward normal x = -T_y * csign_m
            nx_sign = (-1 if cdy > 0 else 1) * (1 if csign_m > 0 else -1)
            v_bar_edges.append((c, m, i0, i3, 0.5 * (X[i0, 0] + X[i3, 0]),
                                min(X[i0, 1], X[i3, 1]), max(X[i0, 1], X[i3, 1]), nx_sign))

        if not o.is_cubic[m]:
            if 0.05 < cln <= 3.0:
                stub_steps.append((i0, i3, cdx, cdy))
            elif abs(cdx) < 0.6 and abs(cdy) > 1.0:
                vert_pairs.append((i0, i3))
            elif abs(cdy) < 0.6 and abs(cdx) > 1.0:
                horz_pairs.append((i0, i3))
            elif abs(cdy) >= 40.0 and 0.6 <= abs(cdx) <= 0.15 * abs(cdy):
                # Nearly-vertical straight stem leg (e.g. ㅍ inner/outer legs with 1°-8° slight taper!)
                near_axis_slopes.append((i0, i3, 1, cdx / cdy))
            elif abs(cdx) >= 40.0 and 0.6 <= abs(cdy) <= 0.15 * abs(cdx):
                near_axis_slopes.append((i0, i3, 0, cdy / cdx))
            elif 3.0 < cln < 14.0:
                if (i0, i3) not in apex_bevel_segs:
                    micro_steps.append((i0, i3, cdx, cdy))
            elif 14.0 <= cln < 1.45 * max(P.t_ref_v, P.t_ref_h):
                if (i0, i3) not in apex_bevel_segs:
                    is_diag_cap = False
                    if seg_sp_count[m] == 0 and cln >= 22.0:
                        mp, mn = int(prev_seg[m]), int(next_seg[m])
                        if mp >= 0 and mn >= 0:
                            T_c = o.eval_tangent(m, 0.5, X)
                            T_p = o.eval_tangent(mp, 0.98, X)
                            T_n = o.eval_tangent(mn, 0.02, X)
                            dp = abs(float(T_p[0] * T_c[0] + T_p[1] * T_c[1]))
                            dn = abs(float(T_n[0] * T_c[0] + T_n[1] * T_c[1]))
                            if is_end_cap[m] or dp < 0.45 or dn < 0.45:
                                is_diag_cap = True
                    short_diag_lines.append((i0, i3, cdx, cdy, cln, is_diag_cap))
        else:
            if is_end_cap[m] and 14.0 <= cln < 1.45 * max(P.t_ref_v, P.t_ref_h):
                short_diag_lines.append((i0, i3, cdx, cdy, cln, True))
            if abs(cdx) >= 70.0 and 5.0 < abs(cdy) <= 0.28 * abs(cdx):
                # Gently sweeping curved horizontal bar (ㄷ/ㄴ/ㄹ/ㅌ/ㅍ bottom-right upward curve!)
                curved_bar_slopes.append((i0, i3, 1, cdy))
            dx1, dy1 = X[i1, 0] - X[i0, 0], X[i1, 1] - X[i0, 1]
            dx2, dy2 = X[i2, 0] - X[i3, 0], X[i2, 1] - X[i3, 1]
            if math.hypot(dx1, dy1) > 1.5:
                edge_guards.append((i0, i1, dx1, dy1, 0.15))
            if math.hypot(dx2, dy2) > 1.5:
                edge_guards.append((i3, i2, dx2, dy2, 0.15))
            if abs(dx1) < 0.6 and abs(dy1) > 1.0: vert_pairs.append((i0, i1))
            elif abs(dy1) < 0.6 and abs(dx1) > 1.0: horz_pairs.append((i0, i1))
            if abs(dx2) < 0.6 and abs(dy2) > 1.0: vert_pairs.append((i3, i2))
            elif abs(dy2) < 0.6 and abs(dx2) > 1.0: horz_pairs.append((i3, i2))

            if cln < 32.0:
                micro_steps.append((i0, i3, cdx, cdy))
                handle_vecs.append((i0, i1, 0, dx1))
                handle_vecs.append((i0, i1, 1, dy1))
                handle_vecs.append((i3, i2, 0, dx2))
                handle_vecs.append((i3, i2, 1, dy2))
            else:
                r1x = dx1 / cdx if abs(cdx) >= 6.0 else 99.0
                r2x = dx2 / (-cdx) if abs(cdx) >= 6.0 else 99.0
                if (abs(cdx) >= 6.0 and 0.0 <= r1x <= 1.0) or (abs(cdx) >= 24.0 and -0.15 <= r1x <= 1.05):
                    handle_props.append((i0, i1, i3, 0, r1x))
                else:
                    handle_vecs.append((i0, i1, 0, dx1))
                if (abs(cdx) >= 6.0 and 0.0 <= r2x <= 1.0) or (abs(cdx) >= 24.0 and -0.15 <= r2x <= 1.05):
                    handle_props.append((i3, i2, i0, 0, r2x))
                else:
                    handle_vecs.append((i3, i2, 0, dx2))

                r1y = dy1 / cdy if abs(cdy) >= 6.0 else 99.0
                r2y = dy2 / (-cdy) if abs(cdy) >= 6.0 else 99.0
                if (abs(cdy) >= 6.0 and 0.0 <= r1y <= 1.0) or (abs(cdy) >= 24.0 and -0.15 <= r1y <= 1.05):
                    handle_props.append((i0, i1, i3, 1, r1y))
                else:
                    handle_vecs.append((i0, i1, 1, dy1))
                if (abs(cdy) >= 6.0 and 0.0 <= r2y <= 1.0) or (abs(cdy) >= 24.0 and -0.15 <= r2y <= 1.05):
                    handle_props.append((i3, i2, i0, 1, r2y))
                else:
                    handle_vecs.append((i3, i2, 1, dy2))

    # Collinear T-Junction Alignment (aligns collinear stem walls across same contour AND outer<->hole contours!
    # Fixes 꿻 hanging knot AND 뼐 ㅃ+ㅕ staggered step & black square block!)
    def _same_component_contours(ca, cb):
        return (ca == cb) or (hole_parents.get(ca) == cb) or (hole_parents.get(cb) == ca) or (
            ca in hole_parents and cb in hole_parents and hole_parents[ca] == hole_parents[cb]
        )

    tjunc_align = []
    for idx_a in range(len(h_bar_edges)):
        ca, ma, ia0, ia3, ya, xa0, xa1, na_sign = h_bar_edges[idx_a]
        if abs(X[ia3, 1] - X[ia0, 1]) <= 4.0 and o.is_cubic[ma]:
            tjunc_align.append((1, ia0, ia3, X[ia3, 1] - X[ia0, 1]))
        for idx_b in range(idx_a + 1, len(h_bar_edges)):
            cb, mb, ib0, ib3, yb, xb0, xb1, nb_sign = h_bar_edges[idx_b]
            if (not _same_component_contours(ca, cb)) or na_sign != nb_sign or abs(ya - yb) > 8.0:
                continue
            gap_x = max(xb0 - xa1, xa0 - xb1)
            if -2.0 <= gap_x <= 2.2 * P.t_ref_v:
                if xb0 >= xa1 - 2.0:
                    pa_end = ia3 if X[ia3, 0] >= X[ia0, 0] else ia0
                    pb_end = ib0 if X[ib0, 0] <= X[ib3, 0] else ib3
                else:
                    pa_end = ia0 if X[ia0, 0] <= X[ia3, 0] else ia3
                    pb_end = ib3 if X[ib3, 0] >= X[ib0, 0] else ib0
                if pa_end != pb_end:
                    tjunc_align.append((1, pa_end, pb_end, X[pb_end, 1] - X[pa_end, 1]))

    for idx_a in range(len(v_bar_edges)):
        ca, ma, ia0, ia3, xa, ya0, ya1, na_sign = v_bar_edges[idx_a]
        if abs(X[ia3, 0] - X[ia0, 0]) <= 4.0 and o.is_cubic[ma]:
            tjunc_align.append((0, ia0, ia3, X[ia3, 0] - X[ia0, 0]))
        for idx_b in range(idx_a + 1, len(v_bar_edges)):
            cb, mb, ib0, ib3, xb, yb0, yb1, nb_sign = v_bar_edges[idx_b]
            if (not _same_component_contours(ca, cb)) or na_sign != nb_sign or abs(xa - xb) > 8.0:
                continue
            gap_y = max(yb0 - ya1, ya0 - yb1)
            if -2.0 <= gap_y <= 2.2 * P.t_ref_h:
                if yb0 >= ya1 - 2.0:
                    pa_end = ia3 if X[ia3, 1] >= X[ia0, 1] else ia0
                    pb_end = ib0 if X[ib0, 1] <= X[ib3, 1] else ib3
                else:
                    pa_end = ia0 if X[ia0, 1] <= X[ia3, 1] else ia3
                    pb_end = ib3 if X[ib3, 1] >= X[ib0, 1] else ib0
                if pa_end != pb_end:
                    tjunc_align.append((0, pa_end, pb_end, X[pb_end, 0] - X[pa_end, 0]))

    # G1 smooth joints
    g1_joints = []
    for k in range(n_c):
        if k in dot_contours or k in oval_contours:
            continue
        segs = np.nonzero(o.contour_of_seg == k)[0]
        if len(segs) < 2:
            continue
        for idx_s in range(len(segs)):
            m1 = int(segs[idx_s])
            m2 = int(segs[(idx_s + 1) % len(segs)])
            if seg_chord_lens[m1] < 24.0 or seg_chord_lens[m2] < 24.0:
                continue
            j = int(o.p3[m1])
            if j != int(o.p0[m2]):
                continue
            h_in = int(o.p2[m1]) if o.is_cubic[m1] else int(o.p0[m1])
            h_out = int(o.p1[m2]) if o.is_cubic[m2] else int(o.p3[m2])
            if not (o.is_cubic[m1] or o.is_cubic[m2]):
                continue
            vin = X[j] - X[h_in]
            vout = X[h_out] - X[j]
            nin, nout = math.hypot(vin[0], vin[1]), math.hypot(vout[0], vout[1])
            if nin < 4.0 or nout < 4.0:
                continue
            cross = abs(vin[0] * vout[1] - vin[1] * vout[0]) / (nin * nout)
            dot = (vin[0] * vout[0] + vin[1] * vout[1]) / (nin * nout)
            if cross < 0.03 and dot > 0.99:
                g1_joints.append((j, h_in, h_out, nin / (nin + nout)))

    # Widened same-contour pinch guards (< 65u) AND Internal Stroke-Throat Guards (25..142u)!
    # Internal throat guards keep Y-junction/crotch chords (like 뢪 p51..p58, dist=103u) from pinching/inverting!
    pinch_guards = []
    throat_guards = []  # (ia, ib, dx, dy, dist)
    t_max_throat = 1.65 * max(P.t_ref_v, P.t_ref_h)
    for k in range(n_c):
        if k in dot_contours or k in oval_contours:
            continue
        segs = np.nonzero(o.contour_of_seg == k)[0]
        on_pts = [int(o.p0[m]) for m in segs]
        M_on = len(on_pts)
        # Pre-check which vertices are curved/diagonal corners (relevant for throat guards)
        poly_k = raw_polys[k]
        hole_polys_k = [raw_polys[hk] for hk in holes_of[k]]
        is_outer_k = not is_hole_contour[k]
        for a_i in range(M_on):
            for b_i in range(a_i + 2, M_on):
                if a_i == 0 and b_i == M_on - 1:
                    continue
                ia, ib = on_pts[a_i], on_pts[b_i]
                if ia == ib:
                    continue
                dx, dy = X[ib, 0] - X[ia, 0], X[ib, 1] - X[ia, 1]
                dist = math.hypot(dx, dy)
                if 1.0 < dist < 65.0:
                    min_frac = 0.72 if dist < 18.0 else 0.28
                    pinch_guards.append((ia, ib, dx, dy, dist, min_frac))
                # Internal diagonal throat chord check (only for outer contours, diagonal chords 25..142u!)
                if is_outer_k and 25.0 <= dist <= t_max_throat and abs(dx) > 10.0 and abs(dy) > 10.0:
                    # Check 3 interior points lie strictly inside ink (inside outer & outside holes)
                    ok_in = True
                    for frac in (0.25, 0.50, 0.75):
                        pt = Point(X[ia, 0] + frac * dx, X[ia, 1] + frac * dy)
                        if not poly_k.contains(pt):
                            ok_in = False
                            break
                        for hp in hole_polys_k:
                            if hp.contains(pt):
                                ok_in = False
                                break
                        if not ok_in:
                            break
                    if ok_in:
                        throat_guards.append((ia, ib, dx, dy, dist))

    # Frame points (global + gentle per-outer-contour sub-frame for isolated peaks like stacked ㅿ!)
    on_curve = np.zeros(o.n_pts, dtype=bool)
    for m in range(o.n_segs):
        on_curve[o.p0[m]] = True
        on_curve[o.p3[m]] = True
    pt_is_hole = np.zeros(o.n_pts, dtype=bool)
    for k, is_h in enumerate(is_hole_contour):
        if is_h:
            a, b = o.contour_pt_ranges[k]
            pt_is_hole[a:b] = True
    dot_pts = set()
    for k in dot_contours:
        a, b = o.contour_pt_ranges[k]
        dot_pts.update(range(a, b))

    outer_on = [i for i in range(o.n_pts) if on_curve[i] and not pt_is_hole[i] and i not in dot_pts]
    frame_pts = {"xMin": [], "xMax": [], "yMin": [], "yMax": []}
    for i in outer_on:
        if abs(X[i, 0] - bbox[0]) <= 3.0: frame_pts["xMin"].append(i)
        if abs(X[i, 0] - bbox[2]) <= 3.0: frame_pts["xMax"].append(i)
        if abs(X[i, 1] - bbox[1]) <= 3.0: frame_pts["yMin"].append(i)
        if abs(X[i, 1] - bbox[3]) <= 3.0: frame_pts["yMax"].append(i)

    # Sub-frame vertical apex anchors + per-contour bbox anchors + side-by-side twin top/bottom alignment
    sub_apex_y = []      # (pt_idx, y_orig)
    sub_bbox_anchors = []  # (ax, [pt_idxs])
    twin_y_align = []    # (i1, i2, y0_diff)
    if len(outer_keys) >= 2:
        fset = {k_f: set(v_f) for k_f, v_f in frame_pts.items()}
        contour_ext = []  # (k, cx, x_lo, x_hi, y_lo, y_hi, top_rep, bot_rep)
        for k in outer_keys:
            if k in dot_contours or k in oval_contours:
                continue
            segs = np.nonzero(o.contour_of_seg == k)[0]
            k_on = [int(o.p0[m]) for m in segs]
            if not k_on:
                continue
            xs = X[k_on, 0]
            ys = X[k_on, 1]
            x_lo, x_hi = float(xs.min()), float(xs.max())
            y_lo, y_hi = float(ys.min()), float(ys.max())
            # Only anchor sharp peaks that are NOT already on global yMax and sit on an apex bevel!
            if abs(y_hi - bbox[3]) > 10.0:
                top_pts = [i for i in k_on if abs(X[i, 1] - y_hi) <= 2.5]
                if 1 <= len(top_pts) <= 2:
                    for i in top_pts:
                        if any(i in (a, b) for a, b in apex_bevel_segs):
                            sub_apex_y.append((i, float(X[i, 1])))
            # Per-contour local bbox anchors (excluding points already pinned by global frame_pts)
            for ax_s, val_s, key_s in ((0, x_lo, "xMin"), (0, x_hi, "xMax"), (1, y_lo, "yMin"), (1, y_hi, "yMax")):
                e_pts = [i for i in k_on if abs(X[i, ax_s] - val_s) <= 3.0 and i not in fset[key_s]]
                if e_pts:
                    sub_bbox_anchors.append((ax_s, e_pts))
            top_reps = [i for i in k_on if abs(X[i, 1] - y_hi) <= 3.0]
            bot_reps = [i for i in k_on if abs(X[i, 1] - y_lo) <= 3.0]
            if top_reps and bot_reps:
                contour_ext.append((k, 0.5 * (x_lo + x_hi), x_lo, x_hi, y_lo, y_hi, top_reps[0], bot_reps[0]))
        # Twin side-by-side outer contour top/bottom alignment (ㄸ, ㅆ, ㅉ, ㅃ, ㄲ, double-codas!)
        for a_i in range(len(contour_ext)):
            k1, cx1, xl1, xh1, yl1, yh1, tr1, br1 = contour_ext[a_i]
            for b_i in range(a_i + 1, len(contour_ext)):
                k2, cx2, xl2, xh2, yl2, yh2, tr2, br2 = contour_ext[b_i]
                # Must be side-by-side (horizontally offset & vertically overlapping)
                if abs(cx1 - cx2) > 60.0 and (min(yh1, yh2) - max(yl1, yl2)) > 40.0:
                    if abs(yh1 - yh2) <= 3.0:
                        twin_y_align.append((tr1, tr2, float(X[tr2, 1] - X[tr1, 1])))
                    if abs(yl1 - yl2) <= 3.0:
                        twin_y_align.append((br1, br2, float(X[br2, 1] - X[br1, 1])))

    # Detect obliquely-clipped short diagonal legs blocked by a neighboring consonant in Regular 400
    # (e.g. left ㅅ/ㅈ right leg in ㅉㅎ / ㅆㅂ / U+F264..F267: cid28153, cid28154, cid28120, cid28111!).
    # Because Regular clips these legs obliquely to clear the adjacent thick consonant, opposite walls
    # stagger longitudinally (missing perpendicular rays -> fat triangular fin on cid28111) AND at Thin
    # weights the leg should naturally extend along u_leg into the newly opened white space!
    clipped_legs = []  # (mp, m_cap, mn, u_leg, n_leg, wall_samples, skew_p, skew_n, lp0, ln0, L_cap)
    cap_min_nb_gap = {}
    for m1_g, _, m2_g, _, d_g, _, _ in out_gap_pairs:
        c1_g, c2_g = int(o.contour_of_seg[m1_g]), int(o.contour_of_seg[m2_g])
        if c1_g != c2_g:
            if d_g < cap_min_nb_gap.get(m1_g, 999.0):
                cap_min_nb_gap[m1_g] = d_g
            if d_g < cap_min_nb_gap.get(m2_g, 999.0):
                cap_min_nb_gap[m2_g] = d_g
    for m_cap in range(o.n_segs):
        if not is_end_cap[m_cap]:
            continue
        mp, mn = int(prev_seg[m_cap]), int(next_seg[m_cap])
        if mp < 0 or mn < 0 or mp == mn:
            continue
        if cap_min_nb_gap.get(m_cap, 999.0) > 45.0:
            continue
        if o.is_cubic[m_cap]:
            v_cc = X[o.p3[m_cap]] - X[o.p0[m_cap]]
            Tc = v_cc / max(float(seg_chord_lens[m_cap]), 1e-6)
        else:
            Tc = o.eval_tangent(m_cap, 0.5, X)
        Tp = o.eval_tangent(mp, 0.98, X)
        Tn = o.eval_tangent(mn, 0.02, X)
        dpc = abs(float(Tp[0] * Tc[0] + Tp[1] * Tc[1]))
        dnc = abs(float(Tn[0] * Tc[0] + Tn[1] * Tc[1]))
        if max(dpc, dnc) < 0.38:
            continue
        u_vec = Tp - Tn
        u_ln = math.hypot(float(u_vec[0]), float(u_vec[1]))
        if u_ln < 1e-6:
            continue
        u_leg = u_vec / u_ln
        if abs(float(u_leg[0])) <= 0.15 or float(u_leg[1]) >= -0.25:
            continue
        n_leg = np.array([-float(u_leg[1]), float(u_leg[0])], dtype=float)
        p_p0, p_p3 = X[o.p0[mp]], X[o.p3[mp]]
        p_n0, p_n3 = X[o.p0[mn]], X[o.p3[mn]]
        if float(np.dot(p_n0 - p_p3, n_leg)) < 0.0:
            n_leg = -n_leg
        lp0 = float(np.dot(p_p3 - p_p0, u_leg))
        ln0 = float(np.dot(p_n0 - p_n3, u_leg))
        if lp0 < 25.0 or ln0 < 25.0:
            continue
        wall_samples = []
        for tf in (0.0, 0.33, 0.67, 1.0):
            pp = o.eval_seg(mp, np.array([tf]), X)[0]
            pn = o.eval_seg(mn, np.array([1.0 - tf]), X)[0]
            d_w = float(np.dot(pn - pp, n_leg))
            if 35.0 <= d_w <= 115.0:
                wall_samples.append((tf, 1.0 - tf, d_w))
        if len(wall_samples) >= 2:
            skew_p = float(np.dot(p_p3 - p_p0, n_leg))
            skew_n = float(np.dot(p_n0 - p_n3, n_leg))
            cap_shear_0 = float(np.dot(p_n0 - p_p3, u_leg))
            clipped_legs.append((mp, m_cap, mn, u_leg, n_leg, wall_samples, skew_p, skew_n, lp0, ln0, float(seg_chord_lens[m_cap]), cap_shear_0))

    v_stems = [d for (_, _, _, _, d, n, _, _, _) in stem_pairs if abs(n[0]) > 0.85]
    h_stems = [d for (_, _, _, _, d, n, _, _, _) in stem_pairs if abs(n[1]) > 0.85]
    for _, _, tx0, ty0 in oval_rings:
        v_stems.append(tx0)
        h_stems.append(ty0)
    glyph_t_v = float(np.median(v_stems)) if v_stems else P.t_ref_v
    glyph_t_h = float(np.median(h_stems)) if h_stems else P.t_ref_h

    return {
        "areas": areas,
        "orig_contour_valid": orig_contour_valid,
        "hole_parents": hole_parents,
        "is_hole_contour": is_hole_contour,
        "pt_is_hole": pt_is_hole,
        "disjoint_outer_pairs": disjoint_outer_pairs,
        "dot_contours": dot_contours,
        "dot_pts": dot_pts,
        "oval_contours": oval_contours,
        "oval_rings": oval_rings,
        "oval_ring_contours": oval_ring_contours,
        "contour_in_sign": contour_in_sign,
        "is_end_cap": is_end_cap,
        "stem_pairs": stem_pairs,
        "diag_samples": diag_samples,
        "out_gap_pairs": out_gap_pairs,
        "scan_gaps": scan_gaps,
        "crowding_lines": crowding_lines,
        "vert_pairs": vert_pairs,
        "horz_pairs": horz_pairs,
        "near_axis_slopes": near_axis_slopes,
        "curved_bar_slopes": curved_bar_slopes,
        "handle_props": handle_props,
        "handle_vecs": handle_vecs,
        "micro_steps": micro_steps,
        "stub_steps": stub_steps,
        "apex_bevels": apex_bevels,
        "tick_sides": tick_sides,
        "clipped_legs": clipped_legs,
        "short_diag_lines": short_diag_lines,
        "tjunc_align": tjunc_align,
        "edge_guards": edge_guards,
        "pinch_guards": pinch_guards,
        "throat_guards": throat_guards,
        "g1_joints": g1_joints,
        "frame_pts": frame_pts,
        "sub_apex_y": sub_apex_y,
        "sub_bbox_anchors": sub_bbox_anchors,
        "twin_y_align": twin_y_align,
        "bbox": bbox,
        "glyph_t_v": glyph_t_v,
        "glyph_t_h": glyph_t_h,
    }


def compute_crowding_cap(geom: dict, k_v: float, k_h: float, s_x: float, s_y: float, is_jamo_part: bool) -> Tuple[float, float]:
    """Compute per-glyph optical density cap on (k_v, k_h) when thickening (k > 1.0)
    + harmonized Jamo-part heavy-weight ceiling so ljmo/vjmo/tjmo inside the same Old-Hangul
    syllable (ꥼᅡᆨ, ᄣᅩᇰ, ᄬᆔᇦ) NEVER show jarring stroke-weight disparity!
    """
    out_k = [k_v, k_h]
    scales = [s_x, s_y]

    # Harmonized smooth monotonic heavy-weight gain for unencoded Jamo parts:
    # Sparse vjmo (ㅏ, ㅗ, ㅠ, ᆔ) and tjmo (ㄱ) always pair with multi-stroke ljmo (ꥼ, ᄣ, ᄬ).
    # Proportional compression of (k - 1.0) keeps Bold(700) < Black(900) strictly monotonic
    # while preventing horizontal bars (ᆔ, ㅜ, ㅠ, ㅗ) from overpowering stacked ljmo/tjmo!
    if is_jamo_part:
        if out_k[0] > 1.0:
            v_gain = 0.62 * (min(s_x, 1.0) ** 0.50)
            out_k[0] = 1.0 + (out_k[0] - 1.0) * v_gain
        if out_k[1] > 1.0:
            h_gain = 0.28 * (min(s_y, 1.0) ** 0.50)
            out_k[1] = 1.0 + (out_k[1] - 1.0) * h_gain

    for ax in (0, 1):
        k = out_k[ax]
        s = scales[ax]
        if k <= 1.02:
            continue
        clines = geom["crowding_lines"][ax]
        if not clines:
            continue
        keep_frac = 0.42 if is_jamo_part else 0.40
        min_gap_u = 23.0 * min(s, 1.0)
        floor_k = (min(s, 1.0) ** 0.16) * 1.12
        caps = []
        weights = []
        for ink_s, gap_s, gcnt, lw in clines:
            margin_bonus = 10.0 * s if not is_jamo_part else 8.0 * s
            gap_scaled = s * gap_s
            need_white = np.maximum(keep_frac * gap_scaled, np.minimum(gap_scaled * 0.85, min_gap_u * gcnt))
            ink_allowed = s * (ink_s + gap_s) + margin_bonus - need_white
            k_cap = max(floor_k, ink_allowed / max(ink_s, 1.0))
            caps.append(k_cap)
            weights.append(lw)
        if caps:
            order = np.argsort(caps)
            caps_s = np.array(caps)[order]
            w_s = np.cumsum(np.array(weights)[order])
            q_idx = min(int(np.searchsorted(w_s, 0.06 * w_s[-1])), len(caps_s) - 1)
            k_lim = float(caps_s[q_idx])
            if k > k_lim:
                out_k[ax] = k_lim + 0.15 * (k - k_lim)

    # Check flat/narrow oval rings using SCALED inner radii (soft blend preserves Bold < Black monotonicity!)
    for k_out, k_in, tx0, ty0 in geom["oval_rings"]:
        ry_in_s = geom["oval_contours"][k_in]["ry"] * s_y
        rx_in_s = geom["oval_contours"][k_in]["rx"] * s_x
        if out_k[1] > 1.05 and ry_in_s < 54.0:
            max_dh_in = max(0.0, ry_in_s - max(15.0 * min(s_y, 1.0), 0.42 * ry_in_s))
            k_h_oval_cap = 1.0 + (max_dh_in / 0.75) / max(ty0, 20.0)
            floor_hy = (min(s_y, 1.0) ** 0.16) * 1.16
            lim_hy = max(floor_hy, k_h_oval_cap)
            if out_k[1] > lim_hy:
                out_k[1] = lim_hy + 0.16 * (out_k[1] - lim_hy)
        if out_k[0] > 1.05 and rx_in_s < 56.0:
            max_dv_in = max(0.0, rx_in_s - max(15.0 * min(s_x, 1.0), 0.42 * rx_in_s))
            k_v_oval_cap = 1.0 + (max_dv_in / 0.75) / max(tx0, 20.0)
            floor_vx = (min(s_x, 1.0) ** 0.16) * 1.12
            lim_vx = max(floor_vx, k_v_oval_cap)
            if out_k[0] > lim_vx:
                out_k[0] = lim_vx + 0.16 * (out_k[0] - lim_vx)
    return out_k[0], out_k[1]


def solve_variation(
    o: CubicOutline,
    geom: dict,
    k_v: float = 1.0,
    k_h: float = 1.0,
    s_x: float = 1.0,
    s_y: float = 1.0,
    x_origin: float = 0.0,
    y_origin: float = 323.5,
    x_shift: float = 0.0,
    slot_bounds: Optional[Tuple[float, float, float, float]] = None,
    is_jamo_part: bool = False,
    P: SolverParams = SolverParams(),
) -> Tuple[np.ndarray, bool, str]:
    N = o.n_pts
    if N == 0 or geom is None:
        return o.X.copy(), True, "empty"

    k_v, k_h = compute_crowding_cap(geom, k_v, k_h, s_x, s_y, is_jamo_part)

    X0 = o.X
    bbox0 = geom["bbox"]
    X_aff = np.empty_like(X0)
    X_aff[:, 0] = x_origin + s_x * (X0[:, 0] - x_origin) + x_shift
    X_aff[:, 1] = y_origin + s_y * (X0[:, 1] - y_origin)

    dv = (k_v - 1.0) * geom["glyph_t_v"]
    dh = (k_h - 1.0) * geom["glyph_t_h"]
    w0 = max(bbox0[2] - bbox0[0], 1.0)
    h0 = max(bbox0[3] - bbox0[1], 1.0)
    exp_scale = 0.55 if is_jamo_part else 1.0
    exp_x = (P.outer_expand_v * exp_scale * dv) if (w0 > 1.85 * geom["glyph_t_v"]) else (0.5 * dv)
    exp_y = (P.outer_expand_h * exp_scale * dh) if (h0 > 1.85 * geom["glyph_t_h"]) else (0.5 * dh)

    bx0 = x_origin + s_x * (bbox0[0] - x_origin) + x_shift - exp_x
    bx1 = x_origin + s_x * (bbox0[2] - x_origin) + x_shift + exp_x
    by0 = y_origin + s_y * (bbox0[1] - y_origin) - exp_y
    by1 = y_origin + s_y * (bbox0[3] - y_origin) + exp_y
    if slot_bounds is not None:
        bx0 = max(bx0, slot_bounds[0])
        by0 = max(by0, slot_bounds[1])
        bx1 = min(bx1, slot_bounds[2])
        by1 = min(by1, slot_bounds[3])

    X_prior = np.empty_like(X_aff)
    X_prior[:, 0] = bx0 + (X0[:, 0] - bbox0[0]) / w0 * (bx1 - bx0)
    X_prior[:, 1] = by0 + (X0[:, 1] - bbox0[1]) / h0 * (by1 - by0)

    rows_i, rows_j, rows_v, rhs, wts = [], [], [], [], []
    n_rows = 0

    def add_eq(cols, vals, target, weight):
        nonlocal n_rows
        if weight <= 0.0:
            return
        rows_i.extend([n_rows] * len(cols))
        rows_j.extend(cols)
        rows_v.extend(vals)
        rhs.append(float(target))
        wts.append(float(weight))
        n_rows += 1

    def add_ineq(cols, vals, floor_val):
        nonlocal n_rows
        r_id = n_rows
        rows_i.extend([r_id] * len(cols))
        rows_j.extend(cols)
        rows_v.extend(vals)
        rhs.append(float(floor_val))
        wts.append(0.0)
        n_rows += 1
        return r_id

    # 0. Isolated solid dots
    k_dot_base = (0.5 * (k_v + k_h)) ** 0.55
    k_dot_x = k_dot_base * (s_x ** 0.28)
    k_dot_y = k_dot_base * (s_y ** 0.28)
    dot_pts = geom["dot_pts"]
    for k in geom["dot_contours"]:
        i0, i1 = o.contour_pt_ranges[k]
        idxs = list(range(i0, i1))
        pts_d = X0[idxs]
        c_old = np.array([0.5 * (pts_d[:, 0].min() + pts_d[:, 0].max()),
                          0.5 * (pts_d[:, 1].min() + pts_d[:, 1].max())])
        c_new = np.array([x_origin + s_x * (c_old[0] - x_origin) + x_shift,
                          y_origin + s_y * (c_old[1] - y_origin)])
        for idx in idxs:
            add_eq([2 * idx], [1.0], c_new[0] + k_dot_x * (X0[idx, 0] - c_old[0]), P.w_dot_rigidity)
            add_eq([2 * idx + 1], [1.0], c_new[1] + k_dot_y * (X0[idx, 1] - c_old[1]), P.w_dot_rigidity)

    # 1. Exact 4-cubic super-ellipse locking on ALL oval contours!
    ineq_entries = []
    for k, ov in geom["oval_contours"].items():
        iE, iW, iN, iS = ov["i_E"], ov["i_W"], ov["i_N"], ov["i_S"]
        add_eq([2 * iN, 2 * iE, 2 * iW], [1.0, -0.5, -0.5], 0.0, P.w_oval_sym)
        add_eq([2 * iS, 2 * iE, 2 * iW], [1.0, -0.5, -0.5], 0.0, P.w_oval_sym)
        add_eq([2 * iE + 1, 2 * iN + 1, 2 * iS + 1], [1.0, -0.5, -0.5], 0.0, P.w_oval_sym)
        add_eq([2 * iW + 1, 2 * iN + 1, 2 * iS + 1], [1.0, -0.5, -0.5], 0.0, P.w_oval_sym)
        for kind, a, h1, h2, b, r1, r2 in ov["arcs"]:
            if kind == "EW_to_NS":
                add_eq([2 * h1, 2 * a], [1.0, -1.0], 0.0, P.w_oval_sym)
                add_eq([2 * h1 + 1, 2 * a + 1, 2 * b + 1], [1.0, -(1.0 - r1), -r1], 0.0, P.w_oval_sym)
                add_eq([2 * h2 + 1, 2 * b + 1], [1.0, -1.0], 0.0, P.w_oval_sym)
                add_eq([2 * h2, 2 * b, 2 * a], [1.0, -(1.0 - r2), -r2], 0.0, P.w_oval_sym)
            else:
                add_eq([2 * h1 + 1, 2 * a + 1], [1.0, -1.0], 0.0, P.w_oval_sym)
                add_eq([2 * h1, 2 * a, 2 * b], [1.0, -(1.0 - r1), -r1], 0.0, P.w_oval_sym)
                add_eq([2 * h2, 2 * b], [1.0, -1.0], 0.0, P.w_oval_sym)
                add_eq([2 * h2 + 1, 2 * b + 1, 2 * a + 1], [1.0, -(1.0 - r2), -r2], 0.0, P.w_oval_sym)
        if geom["is_hole_contour"][k]:
            min_w = min(0.80 * 2.0 * ov["rx"] * s_x, max(28.0 * min(s_x, 1.0), 0.38 * 2.0 * ov["rx"] * s_x))
            min_h = min(0.80 * 2.0 * ov["ry"] * s_y, max(24.0 * min(s_y, 1.0), 0.38 * 2.0 * ov["ry"] * s_y))
            r_id = add_ineq([2 * iE, 2 * iW], [1.0, -1.0], min_w)
            ineq_entries.append((r_id, min_w, P.w_guard_floor))
            r_id = add_ineq([2 * iN + 1, 2 * iS + 1], [1.0, -1.0], min_h)
            ineq_entries.append((r_id, min_h, P.w_guard_floor))

    # Concentric oval rings with target-thickness normalization!
    for k_out, k_in, tx0, ty0 in geom["oval_rings"]:
        oO, oI = geom["oval_contours"][k_out], geom["oval_contours"][k_in]
        add_eq([2 * oI["i_E"], 2 * oI["i_W"], 2 * oO["i_E"], 2 * oO["i_W"]], [0.5, 0.5, -0.5, -0.5], 0.0, P.w_oval_center)
        add_eq([2 * oI["i_N"] + 1, 2 * oI["i_S"] + 1, 2 * oO["i_N"] + 1, 2 * oO["i_S"] + 1], [0.5, 0.5, -0.5, -0.5], 0.0, P.w_oval_center)
        tw_x = _normalize_target_thickness(tx0, k_v, P.t_ref_v)
        tw_y = _normalize_target_thickness(ty0, k_h, P.t_ref_h)
        add_eq([2 * oO["i_E"], 2 * oI["i_E"]], [1.0, -1.0], tw_x, P.w_oval_wall)
        add_eq([2 * oI["i_W"], 2 * oO["i_W"]], [1.0, -1.0], tw_x, P.w_oval_wall)
        add_eq([2 * oO["i_N"] + 1, 2 * oI["i_N"] + 1], [1.0, -1.0], tw_y, P.w_oval_wall)
        add_eq([2 * oI["i_S"] + 1, 2 * oO["i_S"] + 1], [1.0, -1.0], tw_y, P.w_oval_wall)
        dtx = tw_x - tx0
        dty = tw_y - ty0
        share_o = 0.14 if is_jamo_part else 0.18
        target_w_out = 2.0 * oO["rx"] * s_x + 2.0 * share_o * dtx
        target_h_out = 2.0 * oO["ry"] * s_y + 2.0 * share_o * dty
        add_eq([2 * oO["i_E"], 2 * oO["i_W"]], [1.0, -1.0], target_w_out, 14.0)
        add_eq([2 * oO["i_N"] + 1, 2 * oO["i_S"] + 1], [1.0, -1.0], target_h_out, 14.0)

    # 2. Axis-aligned lines, near-axis tapered straight legs (ㅍ!), & sweeping horizontal bars!
    for i0, i1 in geom["vert_pairs"]:
        add_eq([2 * i1, 2 * i0], [1.0, -1.0], 0.0, P.w_axis_align)
    for i0, i1 in geom["horz_pairs"]:
        add_eq([2 * i1 + 1, 2 * i0 + 1], [1.0, -1.0], 0.0, P.w_axis_align)
    for i0, i3, main_ax, ratio in geom["near_axis_slopes"]:
        if main_ax == 1:
            # Nearly-vertical straight leg: (x3 - x0) - (ratio * s_x / s_y) * (y3 - y0) = 0
            r_s = ratio * (s_x / max(s_y, 0.1))
            add_eq([2 * i3, 2 * i0, 2 * i3 + 1, 2 * i0 + 1], [1.0, -1.0, -r_s, r_s], 0.0, P.w_slope_align)
        else:
            # Nearly-horizontal straight bar: (y3 - y0) - (ratio * s_y / s_x) * (x3 - x0) = 0
            r_s = ratio * (s_y / max(s_x, 0.1))
            add_eq([2 * i3 + 1, 2 * i0 + 1, 2 * i3, 2 * i0], [1.0, -1.0, -r_s, r_s], 0.0, P.w_slope_align)
    for i0, i3, other_ax, orig_delta in geom["curved_bar_slopes"]:
        s_o = s_y if other_ax == 1 else s_x
        add_eq([2 * i3 + other_ax, 2 * i0 + other_ax], [1.0, -1.0], orig_delta * s_o, P.w_curved_slope)

    # 3. Collinear T-Junction alignment
    for ax, ia, ib, orig_diff in geom["tjunc_align"]:
        s_ax = s_x if ax == 0 else s_y
        add_eq([2 * ib + ax, 2 * ia + ax], [1.0, -1.0], orig_diff * s_ax, P.w_tjunc_align)

    # 4. Safe cubic handle proportions & anchored handle vectors
    k_min_x = min(k_v, 1.0) ** 0.55 if k_v < 1.0 else 1.0
    k_min_y = min(k_h, 1.0) ** 0.55 if k_h < 1.0 else 1.0
    for i_end, i_h, i_other, ax, ratio in geom["handle_props"]:
        add_eq([2 * i_h + ax, 2 * i_end + ax, 2 * i_other + ax],
               [1.0, -(1.0 - ratio), -ratio], 0.0, P.w_handle_prop)
    for i_end, i_h, ax, delta_orig in geom["handle_vecs"]:
        s_ax = (s_x * k_min_x) if ax == 0 else (s_y * k_min_y)
        add_eq([2 * i_h + ax, 2 * i_end + ax], [1.0, -1.0], delta_orig * s_ax, P.w_handle_vec)

    # 5. Stub segments (<= 3u), Triangle/Corner Apex Bevels (ㅿ!), & Micro-steps (< 14u)
    for i0, i3, dx, dy in geom["stub_steps"]:
        add_eq([2 * i3, 2 * i0], [1.0, -1.0], dx * s_x, P.w_axis_align)
        add_eq([2 * i3 + 1, 2 * i0 + 1], [1.0, -1.0], dy * s_y, P.w_axis_align)
    for i0, i3, dx, dy, cln in geom["apex_bevels"]:
        # Keep triangle tips sharp at BOTH Thin (gentle shrink) and Bold/Black (never blow up from 26u to 96u!)
        sc_x = (k_v ** 0.65) if k_v < 1.0 else min(1.12, 1.0 + 0.15 * (k_v - 1.0))
        sc_y = (k_h ** 0.65) if k_h < 1.0 else min(1.12, 1.0 + 0.15 * (k_h - 1.0))
        add_eq([2 * i3, 2 * i0], [1.0, -1.0], dx * s_x * sc_x, P.w_apex_bevel)
        add_eq([2 * i3 + 1, 2 * i0 + 1], [1.0, -1.0], dy * s_y * sc_y, P.w_apex_bevel)
    for i0, i3, dx, dy in geom["micro_steps"]:
        add_eq([2 * i3, 2 * i0], [1.0, -1.0], dx * s_x * k_min_x, P.w_micro_step)
        add_eq([2 * i3 + 1, 2 * i0 + 1], [1.0, -1.0], dy * s_y * k_min_y, P.w_micro_step)

    # 6. G1 smooth curve junctions
    for j, h_in, h_out, u in geom["g1_joints"]:
        for ax in (0, 1):
            add_eq([2 * j + ax, 2 * h_in + ax, 2 * h_out + ax],
                   [1.0, -(1.0 - u), -u], 0.0, P.w_smooth_g1)

    # 7. Short slanted stroke terminals: keep direction AND scale cap length (fixes 쫎 beak & cubic caps like 쫗!)
    clipped_cap_pairs = set()
    for cl_item in geom.get("clipped_legs", ()):
        m_cap_c = cl_item[1]
        clipped_cap_pairs.add((int(o.p0[m_cap_c]), int(o.p3[m_cap_c])))
    for i0, i1, dx, dy, cln, is_diag_cap in geom["short_diag_lines"]:
        if (i0, i1) in clipped_cap_pairs:
            continue
        tdx, tdy = s_x * dx, s_y * dy
        tln = math.hypot(tdx, tdy)
        if tln > 1e-6:
            ux, uy = tdx / tln, tdy / tln
            nx, ny = -uy, ux
            w_dir = (2.2 * P.w_cap_dir) if is_diag_cap else P.w_cap_dir
            add_eq([2 * i1, 2 * i0, 2 * i1 + 1, 2 * i0 + 1], [nx, -nx, ny, -ny], 0.0, w_dir)
            if is_diag_cap:
                # Cap lies perpendicular to stroke direction -> its length is stroke width along (ux, uy)!
                k_cap = math.hypot(k_v * ux, k_h * uy)
                t_ref_cap = math.hypot(P.t_ref_v * ux, P.t_ref_h * uy)
                target_cap = _normalize_target_thickness(cln, k_cap, t_ref_cap)
                add_eq([2 * i1, 2 * i0, 2 * i1 + 1, 2 * i0 + 1], [ux, -ux, uy, -uy], target_cap, P.w_cap_len)

    # 7b. Protruding short tick preservation (fixes ㆁ top tick & ㅏ horizontal arm!)
    for i0, i3, ux, uy, ls in geom["tick_sides"]:
        tdx, tdy = ux * ls * s_x, uy * ls * s_y
        tln = math.hypot(tdx, tdy)
        if tln < 10.0:
            continue
        ux_s, uy_s = tdx / tln, tdy / tln
        cols, vals = [], []
        if abs(ux_s) > 1e-9: cols.extend([2 * i3, 2 * i0]); vals.extend([ux_s, -ux_s])
        if abs(uy_s) > 1e-9: cols.extend([2 * i3 + 1, 2 * i0 + 1]); vals.extend([uy_s, -uy_s])
        # Softly preserve original protruding length
        add_eq(cols, vals, tln, P.w_tick_soft)
        # Active-set floor: NEVER shrink identifying tick below 74% (or 38u for short ticks like ㆁ!)
        fl_tick = min(0.88 * tln, max(0.74 * tln, 38.0 * min(s_x, s_y, 1.0)))
        r_id = add_ineq(cols, vals, fl_tick)
        ineq_entries.append((r_id, fl_tick, P.w_tick_floor))

    # 7c. Obliquely-clipped short diagonal legs (쫗 / ㅉㅎ / ㅆㅂ / U+F264..F267):
    #     1) Analytical parallel-wall stroke thickness along n_leg (kills fat triangle fin on cid28111!)
    #     2) Orthonormal end-cap un-shearing along u_s when thinning (eliminates sharpened needle tips like 쫗!)
    #     3) Natural Thin-weight extension along u_leg into the newly opened space (stops stubby clipped tips!)
    for mp, m_cap, mn, u_leg, n_leg, wall_samples, skew_p, skew_n, lp0, ln0, L_cap, cap_shear_0 in geom.get("clipped_legs", ()):
        ux_s, uy_s = s_x * float(u_leg[0]), s_y * float(u_leg[1])
        u_sc = math.hypot(ux_s, uy_s)
        if u_sc < 1e-6:
            continue
        ux_s, uy_s = ux_s / u_sc, uy_s / u_sc
        nx_s, ny_s = float(n_leg[0]) / max(s_x, 0.1), float(n_leg[1]) / max(s_y, 0.1)
        n_sc = math.hypot(nx_s, ny_s)
        if n_sc < 1e-6:
            continue
        nx_s, ny_s = nx_s / n_sc, ny_s / n_sc
        k_n = math.hypot(k_v * nx_s, k_h * ny_s)
        t_ref_n = math.hypot(P.t_ref_v * nx_s, P.t_ref_h * ny_s)
        # 1) Parallel-wall stroke thickness across staggered oblique walls
        for tp, tn, d_w in wall_samples:
            tgt_d = _normalize_target_thickness(d_w, k_n, t_ref_n)
            idxp, wtp = o.seg_weights(mp, tp)
            idxn, wtn = o.seg_weights(mn, tn)
            cols, vals = [], []
            for idx, wt in zip(idxn, wtn):
                if abs(nx_s) > 1e-9: cols.append(2 * idx); vals.append(wt * nx_s)
                if abs(ny_s) > 1e-9: cols.append(2 * idx + 1); vals.append(wt * ny_s)
            for idx, wt in zip(idxp, wtp):
                if abs(nx_s) > 1e-9: cols.append(2 * idx); vals.append(-wt * nx_s)
                if abs(ny_s) > 1e-9: cols.append(2 * idx + 1); vals.append(-wt * ny_s)
            add_eq(cols, vals, tgt_d, P.w_stem_normal * 1.05)
        # Keep both leg walls running smoothly along u_s (prevents wall flattening into triangular fin!)
        ip0, ip3 = int(o.p0[mp]), int(o.p3[mp])
        in0, in3 = int(o.p0[mn]), int(o.p3[mn])
        sk_sc = math.hypot(s_x * float(n_leg[0]), s_y * float(n_leg[1]))
        cols_p, vals_p = [2 * ip3, 2 * ip0, 2 * ip3 + 1, 2 * ip0 + 1], [nx_s, -nx_s, ny_s, -ny_s]
        cols_n, vals_n = [2 * in0, 2 * in3, 2 * in0 + 1, 2 * in3 + 1], [nx_s, -nx_s, ny_s, -ny_s]
        add_eq(cols_p, vals_p, skew_p * sk_sc, 24.0)
        add_eq(cols_n, vals_n, skew_n * sk_sc, 24.0)
        # 2) Orthonormal end-cap longitudinal shear control: smoothly un-shears acute oblique knife-cuts
        #    toward a crisp blunt 90-degree tip when thinning (fixes sharpened spear tip on 쫗 m=40!)
        shear_scale = (k_n ** 1.45) if k_n < 1.0 else k_n
        tgt_shear = cap_shear_0 * u_sc * shear_scale
        cols_sh, vals_sh = [2 * in0, 2 * ip3, 2 * in0 + 1, 2 * ip3 + 1], [ux_s, -ux_s, uy_s, -uy_s]
        add_eq(cols_sh, vals_sh, tgt_shear, 44.0)
        # 3) When thinning (k_n < 0.96), naturally extend the clipped leg along u_s into the fresh white space!
        #    Adjust target lengths symmetrically for un-shearing so the leg extends cleanly without tipping!
        if k_n < 0.96:
            ext = (1.0 - k_n) * min(0.80 * P.t_ref_v, 0.65 * L_cap) * u_sc
            d_shear = tgt_shear - cap_shear_0 * u_sc
            # When un-shearing reduces (in0 - ip3)·u_s by d_shear (< 0 if cap_shear_0 > 0), shift ip3 forward
            # by -0.5*d_shear and in0 by +0.5*d_shear so both walls stay consistent with tgt_shear!
            cols_lp, vals_lp = [2 * ip3, 2 * ip0, 2 * ip3 + 1, 2 * ip0 + 1], [ux_s, -ux_s, uy_s, -uy_s]
            cols_ln, vals_ln = [2 * in0, 2 * in3, 2 * in0 + 1, 2 * in3 + 1], [ux_s, -ux_s, uy_s, -uy_s]
            add_eq(cols_lp, vals_lp, lp0 * u_sc + ext - 0.5 * d_shear, 22.0)
            add_eq(cols_ln, vals_ln, ln0 * u_sc + ext + 0.5 * d_shear, 22.0)

    # 8. Outer frame pinning + gentle sub-apex anchor for stacked triangles (ㅿ!)
    fp = geom["frame_pts"]
    if w0 > 1.85 * geom["glyph_t_v"]:
        n_l, n_r = max(len(fp["xMin"]), 1), max(len(fp["xMax"]), 1)
        for i in fp["xMin"]: add_eq([2 * i], [1.0], bx0, P.w_outer_frame / math.sqrt(n_l))
        for i in fp["xMax"]: add_eq([2 * i], [1.0], bx1, P.w_outer_frame / math.sqrt(n_r))
    if h0 > 1.85 * geom["glyph_t_h"]:
        n_b, n_t = max(len(fp["yMin"]), 1), max(len(fp["yMax"]), 1)
        for i in fp["yMin"]: add_eq([2 * i + 1], [1.0], by0, P.w_outer_frame / math.sqrt(n_b))
        for i in fp["yMax"]: add_eq([2 * i + 1], [1.0], by1, P.w_outer_frame / math.sqrt(n_t))
    for i, y_o in geom["sub_apex_y"]:
        y_tgt = y_origin + s_y * (y_o - y_origin)
        add_eq([2 * i + 1], [1.0], y_tgt, P.w_sub_frame)
    for ax_s, e_pts in geom.get("sub_bbox_anchors", ()):
        if (ax_s == 0 and k_v > 1.02) or (ax_s == 1 and k_h > 1.02):
            wsb = P.w_sub_bbox / math.sqrt(len(e_pts))
            for i in e_pts:
                add_eq([2 * i + ax_s], [1.0], X_prior[i, ax_s], wsb)
    for i1, i2, y_diff in geom.get("twin_y_align", ()):
        add_eq([2 * i2 + 1, 2 * i1 + 1], [1.0, -1.0], y_diff * s_y, P.w_twin_align)

    # 9. Exact 2D normal stroke-thickness springs (split into axis-aligned static rows + diagonal re-projectable rows!)
    diag_stem_row_ids = []  # row_ids of diagonal stem_pairs that may be re-projected via Gauss-Newton
    diag_stem_meta = []     # (m1, t1, m2, t2, d, n_in, T1, ds, csign)
    for m1, t1, m2, t2, d, n_in, T1, ds, csign in geom["stem_pairs"]:
        Tx_s, Ty_s = s_x * T1[0], s_y * T1[1]
        Tn = math.hypot(Tx_s, Ty_s)
        if Tn < 1e-8:
            continue
        ux_t, uy_t = Tx_s / Tn, Ty_s / Tn
        nx = -uy_t * csign
        ny = ux_t * csign
        k_dir = math.hypot(k_v * nx, k_h * ny)
        t_ref_dir = math.hypot(P.t_ref_v * nx, P.t_ref_h * ny)
        target_d = _normalize_target_thickness(d, k_dir, t_ref_dir)

        idx1, wt1 = o.seg_weights(m1, t1)
        idx2, wt2 = o.seg_weights(m2, t2)
        cols, vals = [], []
        for idx, wt in zip(idx2, wt2):
            if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(wt * nx)
            if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(wt * ny)
        for idx, wt in zip(idx1, wt1):
            if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(-wt * nx)
            if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(-wt * ny)
        ds_eff = max(ds, 34.0) if (t1 <= 0.06 or t1 >= 0.94) else ds
        w_eq = P.w_stem_normal * (ds_eff / 45.0) / max(d / 80.0, 0.4)
        is_diag = (abs(nx) > 0.12 and abs(ny) > 0.12)
        if is_diag:
            diag_stem_row_ids.append(n_rows)
            diag_stem_meta.append((m1, t1, m2, t2, d, n_in, T1, ds, csign))
        add_eq(cols, vals, target_d, w_eq)

    # 10. Gentle long-edge regularization
    min_long = 1.8 * max(geom["glyph_t_v"], geom["glyph_t_h"])
    for m in range(o.n_segs):
        c = int(o.contour_of_seg[m])
        if c in geom["dot_contours"] or c in geom["oval_contours"]:
            continue
        i0, i3 = int(o.p0[m]), int(o.p3[m])
        dx0 = X_aff[i3, 0] - X_aff[i0, 0]
        dy0 = X_aff[i3, 1] - X_aff[i0, 1]
        if abs(dx0) > min_long: add_eq([2 * i3, 2 * i0], [1.0, -1.0], dx0, P.w_edge_len)
        if abs(dy0) > min_long: add_eq([2 * i3 + 1, 2 * i0 + 1], [1.0, -1.0], dy0, P.w_edge_len)

    # 11. Soft point priors
    pt_is_hole = geom["pt_is_hole"]
    for i in range(N):
        if i in dot_pts:
            continue
        wp = P.w_prior_inner if pt_is_hole[i] else P.w_prior_outer
        add_eq([2 * i], [1.0], X_prior[i, 0], wp)
        add_eq([2 * i + 1], [1.0], X_prior[i, 1], wp)

    # 12. Scanline white-gap springs + active-set floors
    gap_entries = []
    t_eff_v = geom["glyph_t_v"] * k_v
    t_eff_h = geom["glyph_t_h"] * k_h
    wh_factor = max(abs(s_x - 1.0), abs(s_y - 1.0))
    gap_soft_base = P.w_gap_soft + min(wh_factor / 0.20, 1.0) * (P.w_gap_soft_wh - P.w_gap_soft)
    for ax in (0, 1):
        s_ax = s_x if ax == 0 else s_y
        t_eff = t_eff_v if ax == 0 else t_eff_h
        for m1, t1, m2, t2, d, lw in geom["scan_gaps"][ax]:
            idx1, wt1 = o.seg_weights(m1, t1)
            idx2, wt2 = o.seg_weights(m2, t2)
            cols = [2 * i + ax for i in idx2] + [2 * i + ax for i in idx1]
            vals = list(wt2) + [-w for w in wt1]
            rest = s_ax * d
            min_allow = max(P.gap_floor_min_abs * min(s_ax, 1.0), P.gap_floor_rel * min(t_eff, 115.0))
            fl = min(0.86 * rest, min_allow) if rest > 8.0 else 0.78 * rest
            sw = gap_soft_base * lw * 8.0 / max(d / 80.0, 0.4)
            fw = P.w_gap_floor * max(lw * 12.0, 0.35)
            r_id = n_rows
            add_eq(cols, vals, rest, sw)
            gap_entries.append((r_id, fl, fw))

    # 13. Outward-normal clearance inequalities
    oval_set = set(geom["oval_contours"].keys())
    for m1, t1, m2, t2, d, n_out, ds in geom["out_gap_pairs"]:
        nx, ny = n_out[0] / max(s_x, 0.1), n_out[1] / max(s_y, 0.1)
        nn = math.hypot(nx, ny)
        if nn < 1e-8:
            continue
        nx, ny = nx / nn, ny / nn
        # Perpendicular separation after the diagonal affine transform.
        # The normal is transformed by inverse transpose and has pre-normalization length nn.
        d_scaled = d / nn
        t_eff_dir = math.hypot(t_eff_v * nx, t_eff_h * ny)
        min_allow = max(P.gap_floor_min_abs * min(s_x, s_y, 1.0), P.gap_floor_rel * min(t_eff_dir, 115.0))
        fl = min(0.84 * d_scaled, min_allow) if d_scaled > 8.0 else 0.78 * d_scaled
        idx1, wt1 = o.seg_weights(m1, t1)
        idx2, wt2 = o.seg_weights(m2, t2)
        cols, vals = [], []
        for idx, wt in zip(idx2, wt2):
            if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(wt * nx)
            if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(wt * ny)
        for idx, wt in zip(idx1, wt1):
            if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(-wt * nx)
            if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(-wt * ny)
        r_id = add_ineq(cols, vals, fl)
        touches_oval = (int(o.contour_of_seg[m1]) in oval_set) or (int(o.contour_of_seg[m2]) in oval_set)
        fw = (140.0 if touches_oval else P.w_gap_floor) * max(ds / 40.0, 0.35)
        ineq_entries.append((r_id, fl, fw))

    # Edge & handle no-flip guards
    for ia, ib, dx, dy, min_frac in geom["edge_guards"]:
        tdx, tdy = dx * s_x, dy * s_y
        tln = math.hypot(tdx, tdy)
        if tln < 0.05:
            continue
        ux, uy = tdx / tln, tdy / tln
        fl = max(min(min_frac * tln, 5.5), 0.4)
        cols, vals = [], []
        if abs(ux) > 1e-9: cols.extend([2 * ib, 2 * ia]); vals.extend([ux, -ux])
        if abs(uy) > 1e-9: cols.extend([2 * ib + 1, 2 * ia + 1]); vals.extend([uy, -uy])
        r_id = add_ineq(cols, vals, fl)
        ineq_entries.append((r_id, fl, P.w_guard_floor))

    # Same-contour waist / pinch guards (< 65u)
    for ia, ib, dx, dy, dist, min_frac in geom["pinch_guards"]:
        tdx, tdy = dx * s_x, dy * s_y
        tln = math.hypot(tdx, tdy)
        if tln < 1.0:
            continue
        ux, uy = tdx / tln, tdy / tln
        fl = max(min_frac * tln, 5.0) if dist >= 18.0 else min_frac * tln
        cols, vals = [], []
        if abs(ux) > 1e-9: cols.extend([2 * ib, 2 * ia]); vals.extend([ux, -ux])
        if abs(uy) > 1e-9: cols.extend([2 * ib + 1, 2 * ia + 1]); vals.extend([uy, -uy])
        r_id = add_ineq(cols, vals, fl)
        ineq_entries.append((r_id, fl, P.w_guard_floor))

    # Internal Stroke-Throat Guards (25..142u diagonal chords inside ink — fixes 뢪 bottom ㅈ crotch pinch at Thin!)
    # ONLY active when thinning (k < 0.98) so it NEVER stretches bar diagonals at Bold/Black (fixes wavy ㄷ/ㄴ/ㄹ bars!).
    if k_v < 0.98 or k_h < 0.98:
        for ia, ib, dx, dy, dist in geom["throat_guards"]:
            tdx, tdy = dx * s_x, dy * s_y
            tln = math.hypot(tdx, tdy)
            if tln < 10.0:
                continue
            ux, uy = tdx / tln, tdy / tln
            k_dir = math.hypot(k_v * ux, k_h * uy)
            # Soft minimum for the scaled chord through the junction.
            fl = max(0.78 * k_dir * tln, 18.0 * min(s_x, s_y, 1.0) * min(k_dir, 1.0))
            cols, vals = [], []
            if abs(ux) > 1e-9: cols.extend([2 * ib, 2 * ia]); vals.extend([ux, -ux])
            if abs(uy) > 1e-9: cols.extend([2 * ib + 1, 2 * ia + 1]); vals.extend([uy, -uy])
            r_id = add_ineq(cols, vals, fl)
            ineq_entries.append((r_id, fl, P.w_throat_floor))

    # Active-set slot / sidebearing + heavy glyph-envelope bounds
    slot_rows = []
    env_x0 = (bx0 - 6.0) if (k_v > 1.02 and w0 > 1.85 * geom["glyph_t_v"]) else None
    env_x1 = (bx1 + 6.0) if (k_v > 1.02 and w0 > 1.85 * geom["glyph_t_v"]) else None
    env_y0 = (by0 - 6.0) if (k_h > 1.02 and h0 > 1.85 * geom["glyph_t_h"]) else None
    env_y1 = (by1 + 6.0) if (k_h > 1.02 and h0 > 1.85 * geom["glyph_t_h"]) else None
    if slot_bounds is not None:
        sl_x0, sl_y0, sl_x1, sl_y1 = slot_bounds
        env_x0 = max(sl_x0, env_x0) if env_x0 is not None else sl_x0
        env_x1 = min(sl_x1, env_x1) if env_x1 is not None else sl_x1
        env_y0 = max(sl_y0, env_y0) if env_y0 is not None else sl_y0
        env_y1 = min(sl_y1, env_y1) if env_y1 is not None else sl_y1
    active_lims = []
    if env_x0 is not None: active_lims.append((0, env_x0, False))
    if env_x1 is not None: active_lims.append((0, env_x1, True))
    if env_y0 is not None: active_lims.append((1, env_y0, False))
    if env_y1 is not None: active_lims.append((1, env_y1, True))
    if active_lims:
        for i in range(N):
            if i in dot_pts or pt_is_hole[i]:
                continue
            for ax, lim, is_up in active_lims:
                r_id = add_ineq([2 * i + ax], [1.0], lim)
                slot_rows.append((r_id, 2 * i + ax, float(lim), is_up))

    def run_active_set(cur_rows_i, cur_rows_j, cur_rows_v, cur_rhs, cur_wts, cur_n_rows):
        A = coo_matrix((cur_rows_v, (cur_rows_i, cur_rows_j)), shape=(cur_n_rows, 2 * N)).tocsr()
        b = np.array(cur_rhs, dtype=float)
        w = np.array(cur_wts, dtype=float)
        u = X_prior.ravel().copy()
        AT = A.T.tocsr()
        for it in range(P.max_iters):
            Aw = A.multiply(w[:, None])
            ATA = (AT @ Aw).toarray()
            ATA[np.diag_indices(2 * N)] += 1e-7
            ATb = AT @ (w * b)
            u = np.linalg.solve(ATA, ATb)
            if it == P.max_iters - 1:
                break
            Au = A @ u
            changed = False
            for r_id, fl, fw in gap_entries:
                if Au[r_id] < fl - 0.5:
                    if b[r_id] != fl or w[r_id] < fw:
                        b[r_id] = fl
                        w[r_id] = max(w[r_id], fw)
                        changed = True
            for r_id, fl, fw in ineq_entries:
                if Au[r_id] < fl - 0.3:
                    if w[r_id] < fw:
                        w[r_id] = fw
                        changed = True
            for r_id, var_id, lim, is_up in slot_rows:
                violated = (u[var_id] > lim + 0.5) if is_up else (u[var_id] < lim - 0.5)
                if violated and w[r_id] < P.w_slot_pin:
                    w[r_id] = P.w_slot_pin
                    changed = True
            if not changed:
                break
        return u.reshape(N, 2)

    X_new = run_active_set(rows_i, rows_j, rows_v, rhs, wts, n_rows)

    # Gauss-Newton closest-point re-projection for sheared curved/diagonal stems (fixes swollen acute ㅈ/ㅊ/ㅋ bends!)
    # ONLY runs when THINNING (k < 0.95) where strokes open up and inner corners shift right — NEVER at Bold/Black
    # where adjacent contours squeeze close together (prevents 쫎 w=900 tear & ᄣ ㄷ thin bar!).
    diag_samples = geom["diag_samples"]
    if (k_v < 0.95 or k_h < 0.95) and diag_stem_meta and diag_samples:
        max_drift = 0.0
        for m1, t1, m2, t2, d, n_in, T1, ds, csign in diag_stem_meta:
            p1 = o.eval_seg(m1, np.array([t1]), X_new)[0]
            p2 = o.eval_seg(m2, np.array([t2]), X_new)[0]
            T_cur = o.eval_tangent(m1, t1, X_new)
            drift = abs(float((p2[0] - p1[0]) * T_cur[0] + (p2[1] - p1[1]) * T_cur[1]))
            if drift > max_drift:
                max_drift = drift
        if max_drift > 10.0:
            X_cur = X_new
            ok_base, _, _ = validate_outline(o, X_cur, geom)
            is_end_cap = geom["is_end_cap"]
            oval_ring_contours = geom["oval_ring_contours"]
            contour_in_sign = geom["contour_in_sign"]
            hole_parents = geom["hole_parents"]
            t_max_cur = 96.0 * max(1.0, s_x, s_y)
            t_min_cur = 0.18 * min(P.t_ref_v, P.t_ref_h) * min(1.0, k_v, k_h) * min(1.0, s_x, s_y)
            diag_row_set = set(diag_stem_row_ids)
            # Keep static base system (with initial diagonal stem rows zeroed out) clean across GN iterations!
            base_ri, base_rj, base_rv = list(rows_i), list(rows_j), list(rows_v)
            base_rhs = list(rhs)
            base_wts = [0.0 if r_i in diag_row_set else w_val for r_i, w_val in enumerate(wts)]
            base_nr = n_rows
            for _gn in range(2):
                segA_c, segB_c, seg_par_c, seg_t0_c, seg_t1_c, seg_c_c = o.flatten_with_origin(X_cur, curve_steps=10)
                segD_c = segB_c - segA_c
                seg_len_c = np.hypot(segD_c[:, 0], segD_c[:, 1])
                v_c = seg_len_c > 1e-6
                if not np.any(v_c):
                    break
                segA_c, segD_c = segA_c[v_c], segD_c[v_c]
                seg_par_c, seg_t0_c, seg_t1_c, seg_c_c = seg_par_c[v_c], seg_t0_c[v_c], seg_t1_c[v_c], seg_c_c[v_c]
                segT_c = segD_c / seg_len_c[v_c, None]
                seg_in_c = np.array([contour_in_sign[c] for c in seg_c_c], dtype=float)
                segN_c = np.stack([-segT_c[:, 1], segT_c[:, 0]], axis=1) * seg_in_c[:, None]

                P_d = np.empty((len(diag_samples), 2), float)
                N_d = np.empty((len(diag_samples), 2), float)
                for idx_d, (m1, t1, ds, csign, c1, d0_orig) in enumerate(diag_samples):
                    P_d[idx_d] = o.eval_seg(m1, np.array([t1]), X_cur)[0]
                    Tc = o.eval_tangent(m1, t1, X_cur)
                    N_d[idx_d, 0] = -Tc[1] * csign
                    N_d[idx_d, 1] = Tc[0] * csign

                denom = N_d[:, None, 0] * segD_c[None, :, 1] - N_d[:, None, 1] * segD_c[None, :, 0]
                dx_r = segA_c[None, :, 0] - P_d[:, None, 0]
                dy_r = segA_c[None, :, 1] - P_d[:, None, 1]
                num_u = dx_r * segD_c[None, :, 1] - dy_r * segD_c[None, :, 0]
                num_v = dx_r * N_d[:, None, 1] - dy_r * N_d[:, None, 0]
                with np.errstate(divide="ignore", invalid="ignore"):
                    u_r = num_u / denom
                    v_r = num_v / denom
                ok_r = (np.abs(denom) > 1e-8) & (u_r > 1.5) & (u_r < t_max_cur) & (v_r >= -1e-5) & (v_r <= 1.0 + 1e-5)
                u_m = np.where(ok_r, u_r, np.inf)
                bk_c = np.argmin(u_m, axis=1)
                bu_c = u_m[np.arange(len(P_d)), bk_c]
                bv_c = np.clip(v_r[np.arange(len(P_d)), bk_c], 0.0, 1.0)
                hit_c = np.isfinite(bu_c)

                gn_ri = list(base_ri); gn_rj = list(base_rj); gn_rv = list(base_rv)
                gn_rhs = list(base_rhs); gn_wts = list(base_wts); gn_nr = base_nr
                n_added = 0
                for idx_d, (m1, t1, ds, csign, c1, d0_orig) in enumerate(diag_samples):
                    if not hit_c[idx_d]:
                        continue
                    d_now = float(bu_c[idx_d])
                    if d_now < t_min_cur:
                        continue
                    if d0_orig > 0.0 and d_now > 1.45 * d0_orig * max(1.0, s_x, s_y):
                        continue
                    k_hit = int(bk_c[idx_d])
                    m2 = int(seg_par_c[k_hit])
                    if m2 == m1 or is_end_cap[m2]:
                        continue
                    c2 = int(seg_c_c[k_hit])
                    # Same-component guard: NEVER jump across disjoint outer contours!
                    if not (c2 == c1 or hole_parents.get(c1) == c2 or hole_parents.get(c2) == c1):
                        continue
                    if c1 in oval_ring_contours and c2 in oval_ring_contours:
                        continue
                    # Axis-aligned guard: a diagonal/curved re-projected ray MUST hit another curved/diagonal wall,
                    # NEVER a pure vertical/horizontal stroke wall (fixes 챜 ㅊ neck grabbing vertical top tick m=38!)
                    if abs(float(segT_c[k_hit, 0])) < 0.10 or abs(float(segT_c[k_hit, 1])) < 0.10:
                        continue
                    n_hit = segN_c[k_hit]
                    nx, ny = float(N_d[idx_d, 0]), float(N_d[idx_d, 1])
                    dot_n = nx * float(n_hit[0]) + ny * float(n_hit[1])
                    if dot_n > -0.90:
                        continue
                    t2_new = float(seg_t0_c[k_hit] + bv_c[idx_d] * (seg_t1_c[k_hit] - seg_t0_c[k_hit]))
                    # Symmetric original-stroke normal-thickness guard: NEVER zip two diverging legs together
                    # across a narrow crotch (e.g. U+F267 ㅉㅎ), while letting tangentially-sheared 뢪/꽃 bends pass!
                    p1_0 = o.eval_seg(m1, np.array([t1]), X0)[0]
                    p2_0 = o.eval_seg(m2, np.array([t2_new]), X0)[0]
                    T1_0 = o.eval_tangent(m1, t1, X0)
                    T2_0 = o.eval_tangent(m2, t2_new, X0)
                    csign2 = contour_in_sign[c2]
                    nx1_0, ny1_0 = float(-T1_0[1] * csign), float(T1_0[0] * csign)
                    nx2_0, ny2_0 = float(-T2_0[1] * csign2), float(T2_0[0] * csign2)
                    d_norm_1 = float((p2_0[0] - p1_0[0]) * nx1_0 + (p2_0[1] - p1_0[1]) * ny1_0)
                    d_norm_2 = float((p1_0[0] - p2_0[0]) * nx2_0 + (p1_0[1] - p2_0[1]) * ny2_0)
                    t_dir_0 = math.hypot(max(geom["glyph_t_v"], 60.0) * nx1_0, max(geom["glyph_t_h"], 55.0) * ny1_0)
                    if max(d_norm_1, d_norm_2) > 1.26 * t_dir_0 or min(d_norm_1, d_norm_2) < 8.0:
                        continue
                    k_dir = math.hypot(k_v * nx, k_h * ny)
                    t_ref_dir = math.hypot(P.t_ref_v * nx, P.t_ref_h * ny)
                    d_base = d0_orig if d0_orig > 0.0 else max(math.hypot(geom["glyph_t_v"] * nx, geom["glyph_t_h"] * ny), 0.5 * (d_norm_1 + d_norm_2))
                    target_d = _normalize_target_thickness(d_base, k_dir, t_ref_dir)
                    idx1, wt1 = o.seg_weights(m1, t1)
                    idx2, wt2 = o.seg_weights(m2, t2_new)
                    cols, vals = [], []
                    for idx, wt in zip(idx2, wt2):
                        if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(wt * nx)
                        if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(wt * ny)
                    for idx, wt in zip(idx1, wt1):
                        if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(-wt * nx)
                        if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(-wt * ny)
                    ds_eff = max(ds, 34.0) if (t1 <= 0.06 or t1 >= 0.94) else ds
                    w_eq = P.w_stem_normal * (ds_eff / 45.0) * (-dot_n) / max(d_base / 80.0, 0.4)
                    gn_ri.extend([gn_nr] * len(cols))
                    gn_rj.extend(cols)
                    gn_rv.extend(vals)
                    gn_rhs.append(float(target_d))
                    gn_wts.append(float(w_eq))
                    gn_nr += 1
                    n_added += 1

                if n_added == 0:
                    break
                X_try = run_active_set(gn_ri, gn_rj, gn_rv, gn_rhs, gn_wts, gn_nr)
                ok_try, _, _ = validate_outline(o, X_try, geom)
                if ok_try or not ok_base:
                    X_cur = X_try
                    rows_i, rows_j, rows_v, rhs, wts, n_rows = gn_ri, gn_rj, gn_rv, gn_rhs, gn_wts, gn_nr
                    if ok_try:
                        ok_base = True
                else:
                    break
            X_new = X_cur

    ok, reason, bad_c = validate_outline(o, X_new, geom)

    # Targeted local crossing-segment repair
    for _rep in range(P.max_repair_passes):
        if ok or bad_c < 0 or "self_intersect" not in reason:
            break
        hits = find_self_intersections(o, X_new, bad_c)
        if not hits:
            break
        for m1, t1, m2, t2, uvec, d0 in hits[:6]:
            nx, ny = uvec[0] / max(s_x, 0.1), uvec[1] / max(s_y, 0.1)
            nn = math.hypot(nx, ny)
            if nn < 1e-8:
                continue
            nx, ny = nx / nn, ny / nn
            fl = max(0.30 * d0 * min(s_x, s_y), 6.0)
            idx1, wt1 = o.seg_weights(m1, t1)
            idx2, wt2 = o.seg_weights(m2, t2)
            cols, vals = [], []
            for idx, wt in zip(idx2, wt2):
                if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(wt * nx)
                if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(wt * ny)
            for idx, wt in zip(idx1, wt1):
                if abs(nx) > 1e-9: cols.append(2 * idx); vals.append(-wt * nx)
                if abs(ny) > 1e-9: cols.append(2 * idx + 1); vals.append(-wt * ny)
            add_eq(cols, vals, fl, P.w_guard_floor * 4.0)
        X_new = run_active_set(rows_i, rows_j, rows_v, rhs, wts, n_rows)
        ok, reason, bad_c = validate_outline(o, X_new, geom)

    return X_new, ok, reason


def solve_variation_safe(
    o: CubicOutline,
    geom: dict,
    k_v: float = 1.0,
    k_h: float = 1.0,
    s_x: float = 1.0,
    s_y: float = 1.0,
    x_origin: float = 0.0,
    y_origin: float = 323.5,
    x_shift: float = 0.0,
    slot_bounds: Optional[Tuple[float, float, float, float]] = None,
    is_jamo_part: bool = False,
    P: SolverParams = SolverParams(),
) -> Tuple[np.ndarray, bool, str, float]:
    X_new, ok, reason = solve_variation(
        o, geom, k_v, k_h, s_x, s_y, x_origin, y_origin, x_shift, slot_bounds, is_jamo_part, P
    )
    if ok:
        return X_new, True, reason, 1.0
    for alpha in (0.90, 0.78, 0.65, 0.50, 0.35, 0.20, 0.0):
        kv_a = 1.0 + alpha * (k_v - 1.0)
        kh_a = 1.0 + alpha * (k_h - 1.0)
        X_try, ok_try, _ = solve_variation(
            o, geom, kv_a, kh_a, s_x, s_y, x_origin, y_origin, x_shift, slot_bounds, is_jamo_part, P
        )
        if ok_try:
            return X_try, True, f"backoff_{alpha:.2f}({reason})", alpha
    X_aff = o.X.copy()
    X_aff[:, 0] = x_origin + s_x * (X_aff[:, 0] - x_origin) + x_shift
    X_aff[:, 1] = y_origin + s_y * (X_aff[:, 1] - y_origin)
    for beta in (0.80, 0.60, 0.40, 0.20):
        X_blend = (1.0 - beta) * X_aff + beta * X_new
        ok_b, _, _ = validate_outline(o, X_blend, geom)
        if ok_b:
            return X_blend, True, f"blend_{beta:.2f}({reason})", beta
    return X_aff, False, f"affine_fallback({reason})", 0.0
