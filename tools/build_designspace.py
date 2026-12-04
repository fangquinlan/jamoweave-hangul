r"""Full 3-axis TrueType Variable Font Builder for YetHangul Gothic Jamo VF.

Converts the supplied Korean source OTF (CFF cubic outlines) into
a TrueType designspace (TrueType glyf + gvar + fvar + avar + HVAR + STAT)
while preserving the prepared source glyph order, cmap, GSUB,
GPOS, GDEF, and line metrics.

Axes:
  - wght: 100 .. 400 (default) .. 900  (Weight, calibrated to Naver NanumBarunGothic UL/L/R/B + Black)
  - wdth:  75 .. 100 (default) .. 125  (Width, optical stroke-preserving)
  - HGHT:  80 .. 100 (default) .. 120  (Height, optical stroke-preserving)
"""
from __future__ import annotations

import collections
import concurrent.futures
import copy
import json
import math
import os
import pathlib
import time
from typing import Dict, List, Tuple

import numpy as np
from fontTools.cu2qu import curves_to_quadratic
from fontTools.otlLib.builder import buildStatTable
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._f_v_a_r import Axis, NamedInstance
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphCoordinates
from fontTools.ttLib.tables.ttProgram import Program
from fontTools.ttLib.tables.TupleVariation import TupleVariation
from fontTools.varLib.builder import buildVarRegionList, buildVarStore
from fontTools.varLib.iup import iup_delta_optimize
from fontTools.varLib.models import VariationModel

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "build"
SCRATCH.mkdir(exist_ok=True)
from vf_solver_v5 import CubicOutline, SolverParams, analyze_glyph_geometry, solve_variation_safe

SRC_FONT = SCRATCH / "korean-source.otf"
OUT_FONT = SCRATCH / "designspace.ttf"

# ---------------------------------------------------------------------------
# DesignSpace Specification (19 masters: 1 default + 18 variation masters)
# ---------------------------------------------------------------------------
# Normalized post-avar coordinates: (w_norm, d_norm, h_norm) -> (k_v_base, k_h_base, s_x, s_y)
MASTER_TABLE = [
    # Default location uses the source cubic outlines before quadratic conversion.
    ((0.0,   0.0,   0.0), (1.00, 1.00, 1.00, 1.00)),
    # Pure 1D wght (v4.2 calibrated to Naver NanumBarunGothic UL/L/R/B + breathable Black)
    ((-1.0,  0.0,   0.0), (0.31, 0.35, 1.00, 1.00)),   # Thin 100
    ((0.6,   0.0,   0.0), (1.42, 1.35, 1.00, 1.00)),   # Bold 700
    ((1.0,   0.0,   0.0), (1.76, 1.60, 1.00, 1.00)),   # Black 900
    # Pure 1D wdth
    ((0.0,  -1.0,   0.0), (1.00, 1.00, 0.75, 1.00)),   # Condensed 75%
    ((0.0,   1.0,   0.0), (1.00, 1.00, 1.25, 1.00)),   # Expanded 125%
    # Pure 1D HGHT
    ((0.0,   0.0,  -1.0), (1.00, 1.00, 1.00, 0.80)),   # Short 80%
    ((0.0,   0.0,   1.0), (1.00, 1.00, 1.00, 1.20)),   # Tall 120%
    # 2D wght x wdth interactions
    ((-1.0, -1.0,   0.0), (0.31, 0.35, 0.75, 1.00)),
    ((-1.0,  1.0,   0.0), (0.31, 0.35, 1.25, 1.00)),
    ((0.6,  -1.0,   0.0), (1.42, 1.35, 0.75, 1.00)),
    ((1.0,  -1.0,   0.0), (1.76, 1.60, 0.75, 1.00)),
    ((1.0,   1.0,   0.0), (1.76, 1.60, 1.25, 1.00)),
    # 2D wght x HGHT interactions
    ((-1.0,  0.0,  -1.0), (0.31, 0.35, 1.00, 0.80)),
    ((-1.0,  0.0,   1.0), (0.31, 0.35, 1.00, 1.20)),
    ((0.6,   0.0,  -1.0), (1.42, 1.35, 1.00, 0.80)),
    ((1.0,   0.0,  -1.0), (1.76, 1.60, 1.00, 0.80)),
    ((1.0,   0.0,   1.0), (1.76, 1.60, 1.00, 1.20)),
    # 3D tightest contraction corner
    ((1.0,  -1.0,  -1.0), (1.76, 1.60, 0.75, 0.80)),
]


def weight_aw_delta_norm(wn: float, aw0: int) -> int:
    """Purely 1D-separable weight-aware advance width growth (learned from SDMinburiVF).
    Hangul 892 -> +0 (100..400), +14 (Bold 700, wn=0.6), +30 (Black 900, wn=1.0).
    Independent of wdth so Condensed Black keeps full breathing room AND L+V+T stay 0.000u exact!
    """
    if aw0 <= 0 or wn <= 0.0:
        return 0
    if wn <= 0.6:
        extra_892 = 14.0 * (wn / 0.6)
    else:
        extra_892 = 14.0 + 16.0 * ((wn - 0.6) / 0.4)
    return int(round(extra_892 * (aw0 / 892.0)))

AXIS_ORDER = ["wght", "wdth", "HGHT"]

AVAR_SEGMENTS = {
    "wght": {
        -1.0: -1.0,
        -0.6667: -0.725,   # wght=200 -> Naver UltraLight (V≈43, H≈39)
        -0.3333: -0.507,   # wght=300 -> Naver Light (V≈56, H≈51)
        0.0: 0.0,          # wght=400 -> Exact Regular (V=86, H=74)
        0.2: 0.210,        # wght=500 -> Medium
        0.4: 0.405,        # wght=600 -> SemiBold
        0.6: 0.600,        # wght=700 -> Naver Bold (V≈124, H≈102)
        0.8: 0.800,        # wght=800 -> ExtraBold
        1.0: 1.0,          # wght=900 -> Black (V≈155, H≈123)
    },
    "wdth": {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0},
    "HGHT": {-1.0: -1.0, 0.0: 0.0, 1.0: 1.0},
}


def _loc_dict(t):
    d = {}
    if t[0] != 0.0: d["wght"] = t[0]
    if t[1] != 0.0: d["wdth"] = t[1]
    if t[2] != 0.0: d["HGHT"] = t[2]
    return d


MODEL_LOCATIONS = [_loc_dict(loc) for loc, _ in MASTER_TABLE]
VAR_MODEL = VariationModel(MODEL_LOCATIONS, axisOrder=AXIS_ORDER)


def cubic_masters_to_tt(o: CubicOutline, X_masters: List[np.ndarray], geom: dict, max_err: float = 1.0):
    """Simultaneously convert M point-compatible cubic masters to M point-compatible
    TrueType quadratic outlines with CANONICAL CW-outer / CCW-hole winding!
    Fixes all 23 reversed-winding source CFF glyphs so overlapping strokes NEVER knock out negative white.
    """
    M = len(X_masters)
    all_pts = [[] for _ in range(M)]
    flags = []
    endPts = []
    is_holes = geom["is_hole_contour"]
    orig_areas = geom["areas"]
    c_seen = 0
    for k in range(o.n_contours):
        segs = np.nonzero(o.contour_of_seg == k)[0]
        if len(segs) == 0:
            continue
        c_pts = [[] for _ in range(M)]
        c_flags = []
        for m in segs:
            i0, i3 = int(o.p0[m]), int(o.p3[m])
            if not o.is_cubic[m]:
                for mi in range(M):
                    c_pts[mi].append((float(X_masters[mi][i0, 0]), float(X_masters[mi][i0, 1])))
                c_flags.append(1)
            else:
                i1, i2 = int(o.p1[m]), int(o.p2[m])
                curves = [
                    (
                        (float(X_masters[mi][i0, 0]), float(X_masters[mi][i0, 1])),
                        (float(X_masters[mi][i1, 0]), float(X_masters[mi][i1, 1])),
                        (float(X_masters[mi][i2, 0]), float(X_masters[mi][i2, 1])),
                        (float(X_masters[mi][i3, 0]), float(X_masters[mi][i3, 1])),
                    )
                    for mi in range(M)
                ]
                quads = curves_to_quadratic(curves, [max_err] * M)
                n_q = len(quads[0])
                for mi in range(M):
                    c_pts[mi].append(quads[mi][0])
                    for j in range(1, n_q - 1):
                        c_pts[mi].append(quads[mi][j])
                c_flags.append(1)
                c_flags.extend([0] * (n_q - 2))
        is_hole = is_holes[c_seen] if c_seen < len(is_holes) else False
        area0 = orig_areas[c_seen] if c_seen < len(orig_areas) else 1.0
        c_seen += 1
        if len(c_flags) < 2:
            continue
        # Canonical TrueType winding: outer MUST be CW (area < 0), hole MUST be CCW (area > 0)!
        should_reverse = (not is_hole and area0 > 0.0) or (is_hole and area0 < 0.0)
        if should_reverse:
            c_flags_out = [c_flags[0]] + c_flags[1:][::-1]
            for mi in range(M):
                pts_out = [c_pts[mi][0]] + c_pts[mi][1:][::-1]
                all_pts[mi].extend([(int(round(px)), int(round(py))) for px, py in pts_out])
        else:
            c_flags_out = c_flags
            for mi in range(M):
                all_pts[mi].extend([(int(round(px)), int(round(py))) for px, py in c_pts[mi]])
        flags.extend(c_flags_out)
        endPts.append(len(flags) - 1)
    return all_pts, bytes(flags), endPts


# ---------------------------------------------------------------------------
# Multiprocessing Worker
# ---------------------------------------------------------------------------
_W_FONT = None
_W_GS = None
_W_HMTX = None
_W_P = None
_W_MODEL = None


def _init_worker(src_path_str: str):
    global _W_FONT, _W_GS, _W_HMTX, _W_P, _W_MODEL
    _W_FONT = TTFont(src_path_str)
    _W_GS = _W_FONT.getGlyphSet()
    _W_HMTX = _W_FONT["hmtx"]
    _W_P = SolverParams()
    _W_MODEL = VariationModel(MODEL_LOCATIONS, axisOrder=AXIS_ORDER)


def _process_chunk(tasks: List[Tuple[str, str, int]]):
    """Process a chunk of (glyphName, role, min_cp) tuples.
    role in: 'modern', 'pua', 'jamo_mapped', 'jamo_part', 'tone', 'hangul_other', 'latin_other', 'orphan'
    Returns list of compact glyph payloads ready for glyf + gvar + HVAR assembly.
    """
    results = []
    P = _W_P
    model = _W_MODEL

    for gn, role, min_cp in tasks:
        aw0, _ = _W_HMTX[gn]
        pen = RecordingPen()
        _W_GS[gn].draw(pen)

        # Compute advance width per master (purely 1D-separable: aw0*sx + d_aw(wn)!)
        if role == "tone":
            aw_masters = [int(round(aw0 * (0.4 + 0.6 * sx))) for _, (_, _, sx, _) in MASTER_TABLE]
        elif aw0 > 0:
            aw_masters = [
                int(round(aw0 * sx)) + weight_aw_delta_norm(wn, aw0)
                for (wn, _, _), (_, _, sx, _) in MASTER_TABLE
            ]
        else:
            aw_masters = [0] * len(MASTER_TABLE)

        # Empty glyph (space, fillers, GSUB markers)
        if not pen.value:
            # Build phantom-only gvar deltas if advance width varies!
            tv_list = []
            if aw0 > 0:
                master_ph = [GlyphCoordinates([(0, 0), (aw_m, 0), (0, 0), (0, 0)]) for aw_m in aw_masters]
                deltas, supports = model.getDeltasAndSupports(master_ph)
                for delta, sup in zip(deltas[1:], supports[1:]):
                    d_list = [(int(round(dx)), int(round(dy))) for dx, dy in delta]
                    if any(dx != 0 or dy != 0 for dx, dy in d_list):
                        tv_list.append((sup, d_list))
            results.append((gn, role, None, None, None, aw0, aw_masters, tv_list, 0, 0))
            continue

        o = CubicOutline.from_recording(pen.value)
        geom = analyze_glyph_geometry(o, P)
        if geom is None or o.n_pts == 0:
            results.append((gn, role, None, None, None, aw0, aw_masters, [], 0, 0))
            continue

        b0 = geom["bbox"]
        w0 = max(b0[2] - b0[0], 1.0)
        h0 = max(b0[3] - b0[1], 1.0)
        is_jp = (role == "jamo_part")
        is_tone = (role == "tone")

        # Anchor origin:
        # - x_origin = 0.0 for all glyphs (aligns aw=892 ljmo & aw=0 negative-x vjmo/tjmo!)
        # - y_origin = 0.0 (baseline) for ASCII/Latin (min_cp < 0x1100 and aw != 892), else 323.5 (Hangul visual center)
        x_origin = 0.0
        y_origin = 0.0 if (role == "latin_other" and aw0 != 892 and 0 <= min_cp < 0x1100) else 323.5

        X_masters = []
        n_backoff = 0
        n_fallback = 0

        for mi, ((wn, dn, hn), (kv0, kh0, sx, sy)) in enumerate(MASTER_TABLE):
            if wn == 0.0 and dn == 0.0 and hn == 0.0:
                X_masters.append(o.X.copy())
                continue

            if is_tone:
                # Tone marks (U+302E, U+302F): pure optical dot scaling centered in new aw!
                aw_m = aw_masters[mi]
                k_dot = (0.5 * (kv0 + kh0)) ** 0.55
                k_dx = k_dot * (sx ** 0.25)
                k_dy = k_dot * (sy ** 0.25)
                X_t = o.X.copy()
                cx0 = 0.5 * aw0
                cx1 = 0.5 * aw_m
                # Each contour (single dot or two stacked dots) scales around its own center vertically,
                # while spacing between double dots scales gently with sy!
                for k_c in range(o.n_contours):
                    i0, i1 = o.contour_pt_ranges[k_c]
                    pts_c = o.X[i0:i1]
                    cy0 = 0.5 * (pts_c[:, 1].min() + pts_c[:, 1].max())
                    cy1 = y_origin + sy * (cy0 - y_origin)
                    X_t[i0:i1, 0] = cx1 + k_dx * (pts_c[:, 0] - cx0)
                    X_t[i0:i1, 1] = cy1 + k_dy * (pts_c[:, 1] - cy0)
                X_masters.append(X_t)
                continue

            # Optical stem compensation when condensed/shortened (stronger condensation relief at Heavy!)
            exp_sx = 0.42 if (kv0 > 1.05 and sx < 1.0) else 0.16
            exp_sy = 0.48 if (kh0 > 1.05 and sy < 1.0) else 0.20
            kv = kv0 * (sx ** exp_sx)
            kh = kh0 * (sy ** exp_sy)

            # Weight-aware centering shift matching aw_new = aw0*sx + d_aw(wn):
            # - aw0 > 0 (full syllable / ljmo / Latin): shift right by +0.5 * d_aw
            # - aw0 == 0 (negative-x vjmo / tjmo anchored to 892*sx + d_aw): shift LEFT by -0.5 * d_aw -> align the component with the initial!
            d_aw = weight_aw_delta_norm(wn, aw0 if aw0 > 0 else 892)
            x_shift = (0.5 * d_aw) if aw0 > 0 else (-0.5 * d_aw)
            aw_m = aw_masters[mi]

            # Safe slot bounds (Jamo seam protection + Hangul non-sticking sidebearing protection!)
            sb = None
            if is_jp:
                dv = abs((kv - 1.0) * geom["glyph_t_v"])
                dh = abs((kh - 1.0) * geom["glyph_t_h"])
                # Tight 5u seam pad on multi-stroke Jamo so L/V/T keep crisp separation!
                px = (max(5.0, 0.55 * dv) if w0 <= 1.85 * geom["glyph_t_v"] else 5.0) * sx
                py = (max(5.0, 0.55 * dh) if h0 <= 1.85 * geom["glyph_t_h"] else 5.0) * sy
                x_lo = b0[0] * sx + x_shift - px
                x_hi = b0[2] * sx + x_shift + px
                # Keep inside canonical cell while giving protruding right arms (ㅏ at -10) full room!
                if aw0 == 0 and b0[2] <= 50:
                    x_lo = max(x_lo, -(892.0 * sx + d_aw - 12.0))
                    x_hi = min(x_hi, -10.0)
                elif aw0 == 892:
                    x_lo = max(x_lo, 10.0)
                    x_hi = min(x_hi, 892.0 * sx + d_aw - 10.0)
                y_lo = y_origin + sy * (b0[1] - y_origin) - py
                y_hi = y_origin + sy * (b0[3] - y_origin) + py
                sb = (x_lo, y_lo, x_hi, y_hi)
            elif role in ("modern", "pua", "jamo_mapped") and aw0 == 892 and b0[0] >= -5.0 and b0[2] <= 897.0:
                # Full Hangul syllable sidebearing guard: NEVER shrink below 14u per side (>= 28u gap even at d75 w900!)
                pad_side = max(14.0, 14.0 * sx)
                y_lo_b = min(-320.0, y_origin + sy * (b0[1] - y_origin) - 40.0)
                y_hi_b = max(920.0, y_origin + sy * (b0[3] - y_origin) + 40.0)
                sb = (pad_side, y_lo_b, aw_m - pad_side, y_hi_b)

            X_m, ok, reason, alpha = solve_variation_safe(
                o, geom, kv, kh, sx, sy, x_origin, y_origin, x_shift, sb, is_jp, P
            )
            if not ok:
                n_fallback += 1
            elif alpha < 1.0:
                n_backoff += 1
            X_masters.append(X_m)

        # Convert all 19 cubic masters simultaneously to TrueType quadratic outlines (canonical CW/CCW!)
        all_pts, flags_bytes, endPts = cubic_masters_to_tt(o, X_masters, geom, max_err=1.0)
        if not endPts:
            results.append((gn, role, None, None, None, aw0, aw_masters, [], n_backoff, n_fallback))
            continue

        # Append 4 TrueType phantom points (LSB at x=0 -> P_left=(0,0), P_right=(aw,0))
        master_coords = [
            GlyphCoordinates(all_pts[mi] + [(0, 0), (aw_masters[mi], 0), (0, 0), (0, 0)])
            for mi in range(len(MASTER_TABLE))
        ]
        deltas, supports = model.getDeltasAndSupports(master_coords)
        orig_full = list(master_coords[0])

        tv_list = []
        for si, (delta, sup) in enumerate(zip(deltas[1:], supports[1:]), start=1):
            d_list = [(int(round(dx)), int(round(dy))) for dx, dy in delta]
            max_d = max((max(abs(dx), abs(dy)) for dx, dy in d_list), default=0)
            # Prune tiny noise higher-order interaction tuples (<= 2u) to keep gvar compact & smooth
            is_higher_order = len(sup) >= 2
            if max_d == 0 or (is_higher_order and max_d <= 2):
                continue
            # IUP delta optimization (tolerance=1.0u for 2D/3D interactions, 0.5u for 1D primary axes)
            tol = 1.0 if is_higher_order else 0.5
            opt = iup_delta_optimize(d_list, orig_full, endPts, tolerance=tol)
            if any(p is not None for p in opt):
                tv_list.append((sup, opt))

        results.append((gn, role, all_pts[0], flags_bytes, endPts, aw0, aw_masters, tv_list, n_backoff, n_fallback))

    return results


# ---------------------------------------------------------------------------
# Main Builder
# ---------------------------------------------------------------------------
def build():
    t_start = time.perf_counter()
    print(f"Loading source font: {SRC_FONT}", flush=True)
    src = TTFont(SRC_FONT)
    glyph_order = list(src.getGlyphOrder())
    cmap = src.getBestCmap()
    rev_cmap = collections.defaultdict(list)
    for cp, gn in cmap.items():
        rev_cmap[gn].append(cp)

    # Identify exact unmapped GSUB Jamo component glyphs
    gsub = src["GSUB"].table
    gsub_targets = set()
    for lk in gsub.LookupList.Lookup:
        for st in lk.SubTable:
            ext = getattr(st, "ExtSubTable", st)
            if hasattr(ext, "mapping"):
                for v in ext.mapping.values():
                    if isinstance(v, list): gsub_targets.update(v)
                    else: gsub_targets.add(v)
            if hasattr(ext, "alternates"):
                for v in ext.alternates.values():
                    gsub_targets.update(v)
            if hasattr(ext, "ligatures"):
                for ligs in ext.ligatures.values():
                    for l in ligs: gsub_targets.add(l.LigGlyph)

    # Classify glyphs in the prepared Korean repertoire.
    tasks = []
    role_counts = collections.Counter()
    for gn in glyph_order:
        cps = rev_cmap.get(gn, [])
        if cps:
            cp = min(cps)
            if cp in (0x302E, 0x302F):
                role = "tone"
            elif 0xAC00 <= cp <= 0xD7A3:
                role = "modern"
            elif 0xE000 <= cp <= 0xF8FF:
                role = "pua"
            elif (0x1100 <= cp <= 0x11FF) or (0xA960 <= cp <= 0xA97F) or (0xD7B0 <= cp <= 0xD7FF):
                role = "jamo_mapped"
            elif (0x3130 <= cp <= 0x318F) or (0x3200 <= cp <= 0x321E) or (0x3260 <= cp <= 0x327F) or (0xFFA0 <= cp <= 0xFFDC):
                role = "hangul_other"
            else:
                role = "latin_other"
            min_cp = cp
        else:
            min_cp = -1
            if gn in gsub_targets:
                role = "jamo_part"
            else:
                role = "orphan"
        role_counts[role] += 1
        tasks.append((gn, role, min_cp))

    print(f"Total glyphs: {len(tasks)}, breakdown: {dict(role_counts)}", flush=True)

    # Dispatch across CPU workers
    n_workers = max(1, min(int(os.environ.get("JAMOWEAVE_WORKERS", "8")), os.cpu_count() or 1))
    chunk_size = 64
    chunks = [tasks[i:i + chunk_size] for i in range(0, len(tasks), chunk_size)]
    print(f"Solving {len(tasks)} glyphs x {len(MASTER_TABLE)} masters across {n_workers} workers ({len(chunks)} chunks)...", flush=True)

    glyph_data = {}
    stats_role = collections.defaultdict(lambda: [0, 0, 0, 0])
    done_glyphs = 0
    last_print = time.perf_counter()

    with concurrent.futures.ProcessPoolExecutor(
        max_workers=n_workers, initializer=_init_worker, initargs=(str(SRC_FONT),)
    ) as ex:
        for chunk_res in ex.map(_process_chunk, chunks):
            for item in chunk_res:
                gn, role, pts0, flags_b, endPts, aw0, aw_m, tv_list, nb, nf = item
                glyph_data[gn] = (pts0, flags_b, endPts, aw0, aw_m, tv_list)
                st = stats_role[role]
                st[0] += 1
                if pts0 is not None:
                    st[1] += 1
                st[2] += nb
                st[3] += nf
            done_glyphs += len(chunk_res)
            now = time.perf_counter()
            if now - last_print >= 15.0 or done_glyphs == len(tasks):
                elapsed = now - t_start
                rate = done_glyphs / max(elapsed, 0.1)
                eta = (len(tasks) - done_glyphs) / max(rate, 0.1)
                print(f"  Progress: {done_glyphs:5d}/{len(tasks)} ({done_glyphs/len(tasks)*100:5.1f}%) | {elapsed:5.1f}s elapsed | ETA {eta:5.1f}s", flush=True)
                last_print = now

    print("\nSolve summary by category (total, drawn, master-backoffs, master-fallbacks):", flush=True)
    for role, st in sorted(stats_role.items()):
        total_solves = st[1] * (len(MASTER_TABLE) - 1)
        clean_pct = (1.0 - (st[2] + st[3]) / max(total_solves, 1)) * 100.0
        print(f"  {role:14s}: total={st[0]:5d}, drawn={st[1]:5d}, backoffs={st[2]:5d}, fallbacks={st[3]:4d} ({clean_pct:5.2f}% full-strength)", flush=True)


    # -----------------------------------------------------------------------
    # Assemble TrueType Variable Font!
    # -----------------------------------------------------------------------
    print("\nAssembling TrueType Variable Font tables...", flush=True)
    vf = TTFont(sfntVersion="\x00\x01\x00\x00", recalcTimestamp=False)
    vf.setGlyphOrder(glyph_order)

    # Copy shared non-outline tables directly from source
    for tag in ("head", "hhea", "OS/2", "cmap", "GDEF", "GSUB", "GPOS", "name"):
        if tag in src:
            vf[tag] = copy.deepcopy(src[tag])

    # Update head for TrueType Variable Font
    head = vf["head"]
    head.fontRevision = 2.0
    head.flags = head.flags | 0x0002  # Bit 1: LSB at x=0!
    head.glyphDataFormat = 0

    # Update OS/2
    os2 = vf["OS/2"]
    os2.version = 4
    os2.usWeightClass = 400
    os2.usWidthClass = 5
    os2.fsSelection = 0x0040  # REGULAR (matches YetHangul, OneUI, SDMinburi)

    # maxp (TrueType 1.0 - initialize all required v1.0 fields!)
    maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.numGlyphs = len(glyph_order)
    maxp.maxPoints = 0
    maxp.maxContours = 0
    maxp.maxCompositePoints = 0
    maxp.maxCompositeContours = 0
    maxp.maxZones = 1
    maxp.maxTwilightPoints = 0
    maxp.maxStorage = 0
    maxp.maxFunctionDefs = 0
    maxp.maxInstructionDefs = 0
    maxp.maxStackElements = 0
    maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = 0
    maxp.maxComponentDepth = 0
    vf["maxp"] = maxp

    # post (format 3.0 - compact, identical to YetHangul & SDMinburiVF)
    post = newTable("post")
    post.formatType = 3.0
    post.italicAngle = 0.0
    post.underlinePosition = src["post"].underlinePosition
    post.underlineThickness = src["post"].underlineThickness
    post.isFixedPitch = 0
    post.minMemType42 = post.maxMemType42 = post.minMemType1 = post.maxMemType1 = 0
    vf["post"] = post

    # gasp (crisp DirectWrite grayscale + gridfit smoothing at all sizes)
    gasp = newTable("gasp")
    gasp.gaspRange = {0xFFFF: 0x000F}
    vf["gasp"] = gasp

    # loca + glyf + hmtx + gvar
    vf["loca"] = newTable("loca")
    glyf = newTable("glyf")
    glyf.glyphs = {}
    glyf.glyphOrder = glyph_order
    hmtx = newTable("hmtx")
    hmtx.metrics = {}
    gvar = newTable("gvar")
    gvar.version = 1
    gvar.reserved = 0
    gvar.variations = {}

    # Derive HVAR advance deltas from the same master values as the gvar phantom points.
    hvar_deltas_by_gn = {}  # gn -> dict(region_key -> delta_int)
    active_region_keys = []
    region_key_to_dict = {}

    for gn in glyph_order:
        pts0, flags_b, endPts, aw0, aw_m, tv_list = glyph_data[gn]
        g = Glyph()
        if pts0 is None:
            g.numberOfContours = 0
            glyf.glyphs[gn] = g
            hmtx.metrics[gn] = (aw0, 0)
        else:
            g.numberOfContours = len(endPts)
            g.endPtsOfContours = list(endPts)
            g.coordinates = GlyphCoordinates(pts0)
            g.flags = bytearray(flags_b)
            g.program = Program()
            g.program.fromBytecode(b"")
            g.recalcBounds(glyf)
            glyf.glyphs[gn] = g
            # Exact LSB at x=0 -> lsb == xMin!
            hmtx.metrics[gn] = (aw0, g.xMin)

        # gvar TupleVariations
        gvar.variations[gn] = [
            TupleVariation(dict(sup), list(coords))
            for sup, coords in tv_list
        ]

        # Exact VAR_MODEL scalar deltas for advance width!
        aw_deltas, aw_supports = VAR_MODEL.getDeltasAndSupports(aw_m)
        gn_dmap = {}
        for d_val, sup in zip(aw_deltas[1:], aw_supports[1:]):
            di = int(round(d_val))
            if di != 0:
                full_reg = {ax: sup.get(ax, (0.0, 0.0, 0.0)) for ax in AXIS_ORDER}
                rkey = tuple((ax, full_reg[ax]) for ax in AXIS_ORDER)
                if rkey not in region_key_to_dict:
                    region_key_to_dict[rkey] = full_reg
                    active_region_keys.append(rkey)
                gn_dmap[rkey] = di
        hvar_deltas_by_gn[gn] = gn_dmap

    vf["glyf"] = glyf
    vf["hmtx"] = hmtx
    vf["gvar"] = gvar

    # Build HVAR table cleanly using fontTools.varLib.builder across all active VAR_MODEL regions
    from fontTools.ttLib.tables import otTables as ot
    from fontTools.varLib.builder import buildVarData, buildDeltaSetIndexMap
    hvar = newTable("HVAR")
    hvar_table = ot.HVAR()
    hvar_table.Version = 0x00010000
    hvar_regions = [region_key_to_dict[rk] for rk in active_region_keys]
    print(f"HVAR active regions ({len(hvar_regions)}): {hvar_regions}", flush=True)
    var_region_list = buildVarRegionList(hvar_regions, AXIS_ORDER)
    unique_rows = []
    row_to_idx = {}
    idx_list = []
    for gn in glyph_order:
        dmap = hvar_deltas_by_gn[gn]
        row = tuple(dmap.get(rk, 0) for rk in active_region_keys)
        if row not in row_to_idx:
            row_to_idx[row] = len(unique_rows)
            unique_rows.append(list(row))
        idx_list.append(row_to_idx[row])
    var_data = buildVarData(list(range(len(hvar_regions))), unique_rows, optimize=True)
    var_store = ot.VarStore()
    var_store.Format = 1
    var_store.VarRegionList = var_region_list
    var_store.VarData = [var_data]
    var_store.VarDataCount = 1
    hvar_table.VarStore = var_store
    hvar_table.AdvWidthMap = buildDeltaSetIndexMap(idx_list)
    hvar_table.LsbMap = None
    hvar_table.RsbMap = None
    hvar.table = hvar_table
    vf["HVAR"] = hvar

    # Update name table with clean VF identity while preserving Naver copyright/license!
    name_tbl = vf["name"]
    family = "YetHangul Gothic Jamo VF"
    ps_name = "YetHangulGothicJamoVF"
    full_name = "YetHangul Gothic Jamo VF"
    ver_str = "Version 2.100; Variable Font (wght, wdth, HGHT), no Hanja, split L/V/T jamo"
    uid_str = f"{ps_name};v2.100"

    # Remove old format/Mac/stale IDs 1,2,3,4,5,6,16,17,20,25 and set clean Windows Unicode records
    updates = {
        1: family,
        2: "Regular",
        3: uid_str,
        4: full_name,
        5: ver_str,
        6: ps_name,
        16: family,
        17: "Regular",
        25: ps_name,
    }
    name_tbl.names = [r for r in name_tbl.names if r.nameID not in (20, 25)]
    for nid, val in updates.items():
        name_tbl.setName(val, nid, 3, 1, 0x0409)
        if nid in (1, 2, 4, 16, 17):
            name_tbl.setName(val, nid, 3, 1, 0x0412)
        # Also remove stale Mac platformID=1 copies of updated IDs to avoid conflicts
        name_tbl.names = [r for r in name_tbl.names if not (r.platformID == 1 and r.nameID == nid)]

    def add_name(text: str) -> int:
        return name_tbl.addName(text, platforms=((3, 1, 0x0409),))

    # Build fvar table
    fvar = newTable("fvar")
    axes_defs = [
        ("wght", 100.0, 400.0, 900.0, "Weight"),
        ("wdth",  75.0, 100.0, 125.0, "Width"),
        ("HGHT",  80.0, 100.0, 120.0, "Height"),
    ]
    for tag, mn, df, mx, label in axes_defs:
        ax = Axis()
        ax.axisTag = tag
        ax.minValue, ax.defaultValue, ax.maxValue = mn, df, mx
        ax.flags = 0
        ax.axisNameID = add_name(label)
        fvar.axes.append(ax)

    instances_defs = [
        ("Thin",       {"wght": 100.0, "wdth": 100.0, "HGHT": 100.0}),
        ("ExtraLight", {"wght": 200.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Light",      {"wght": 300.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Regular",    {"wght": 400.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Medium",     {"wght": 500.0, "wdth": 100.0, "HGHT": 100.0}),
        ("SemiBold",   {"wght": 600.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Bold",       {"wght": 700.0, "wdth": 100.0, "HGHT": 100.0}),
        ("ExtraBold",  {"wght": 800.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Black",      {"wght": 900.0, "wdth": 100.0, "HGHT": 100.0}),
        ("Condensed",  {"wght": 400.0, "wdth":  75.0, "HGHT": 100.0}),
        ("Expanded",   {"wght": 400.0, "wdth": 125.0, "HGHT": 100.0}),
        ("Short",      {"wght": 400.0, "wdth": 100.0, "HGHT":  80.0}),
        ("Tall",       {"wght": 400.0, "wdth": 100.0, "HGHT": 120.0}),
    ]
    for label, coords in instances_defs:
        inst = NamedInstance()
        inst.subfamilyNameID = add_name(label)
        inst.postscriptNameID = add_name(f"{ps_name}-{label}")
        inst.coordinates = coords
        fvar.instances.append(inst)
    vf["fvar"] = fvar

    # Build avar table
    avar = newTable("avar")
    avar.segments = {k: dict(v) for k, v in AVAR_SEGMENTS.items()}
    vf["avar"] = avar

    # Build STAT table
    stat_axes = [
        dict(
            tag="wght",
            name="Weight",
            ordering=0,
            values=[
                dict(value=100, name="Thin"),
                dict(value=200, name="ExtraLight"),
                dict(value=300, name="Light"),
                dict(value=400, name="Regular", flags=0x2, linkedValue=700),
                dict(value=500, name="Medium"),
                dict(value=600, name="SemiBold"),
                dict(value=700, name="Bold"),
                dict(value=800, name="ExtraBold"),
                dict(value=900, name="Black"),
            ],
        ),
        dict(
            tag="wdth",
            name="Width",
            ordering=1,
            values=[
                dict(value=75,  name="Condensed"),
                dict(value=100, name="Normal", flags=0x2),
                dict(value=125, name="Expanded"),
            ],
        ),
        dict(
            tag="HGHT",
            name="Height",
            ordering=2,
            values=[
                dict(value=80,  name="Short"),
                dict(value=100, name="Normal", flags=0x2),
                dict(value=120, name="Tall"),
            ],
        ),
    ]
    buildStatTable(vf, stat_axes)

    # Save atomically!
    target_out = OUT_FONT
    tmp_out = target_out.with_suffix(".ttf.tmp")
    print(f"Saving Variable Font to {target_out} ...", flush=True)
    vf.save(tmp_out)
    tmp_out.replace(target_out)

    total_sec = time.perf_counter() - t_start
    size_mb = target_out.stat().st_size / (1024 * 1024)
    print(f"DONE! Saved {target_out} ({size_mb:.2f} MB) in {total_sec:.1f}s", flush=True)

    summary = {
        "output": str(OUT_FONT),
        "size_bytes": OUT_FONT.stat().st_size,
        "elapsed_sec": round(total_sec, 1),
        "num_glyphs": len(glyph_order),
        "num_masters": len(MASTER_TABLE),
        "stats_role": {k: {"total": v[0], "drawn": v[1], "backoffs": v[2], "fallbacks": v[3]} for k, v in stats_role.items()},
    }
    (SCRATCH / "build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")



if __name__ == "__main__":
    from prepare_source import prepare
    prepare()
    build()
