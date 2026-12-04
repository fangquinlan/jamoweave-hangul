"""Independently verify shaping, decoded table data and the full weight slice."""
import ctypes
import hashlib
import json
import argparse
from itertools import product
from pathlib import Path
import random
import re

import freetype as ft
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from prepare_source import INPUT, OUTPUT, ROOT, repertoire

DIST = ROOT / "dist"
FULL = DIST / "JamoWeaveHangul-VF.ttf"
WEIGHT = DIST / "JamoWeaveHangulWeight-VF.ttf"


def read_map(name):
    result = {}
    for raw in (ROOT / "data" / name).read_text(encoding="utf8").splitlines():
        line = raw.partition("%")[0].strip()
        if line:
            left, right = line.split("=>")
            def parse(field):
                return tuple(int(s, 16) for s in re.findall(r"U\+([0-9A-Fa-f]+)", field))
            result[parse(left)] = parse(right)
    return result


def shape(font, text, remap=None):
    buf = hb.Buffer()
    buf.add_codepoints(list(text))
    buf.direction, buf.script, buf.language = "ltr", "hang", "ko"
    hb.shape(font, buf)
    return [(remap[g.codepoint] if remap else g.codepoint, p.x_advance, p.y_advance, p.x_offset, p.y_offset)
            for g, p in zip(buf.glyph_infos, buf.glyph_positions)]


def font_for(path):
    return hb.Font(hb.Face(path.read_bytes()))


def check_woff(path):
    ttf = TTFont(path, lazy=True)
    web = TTFont(path.with_suffix(".woff2"), lazy=True)
    assert set(ttf.reader.keys()) == set(web.reader.keys())
    for tag in ttf.reader.keys():
        a, b = ttf.reader[tag], web.reader[tag]
        if tag == "head":
            # Container checksums and the lossless transform indicator may differ.
            a, b = bytearray(a), bytearray(b)
            a[8:12] = b[8:12] = bytes(4)
            a[16] &= 0xf7
            b[16] &= 0xf7
        assert a == b, (path.name, tag)
    return len(ttf.reader.tables)


def outline(face, gid):
    face.load_glyph(gid, ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP)
    outline = face.glyph.outline._FT_Outline
    points = ctypes.string_at(outline.points, outline.n_points*ctypes.sizeof(ft.FT_Vector))
    tags = ctypes.string_at(outline.tags, outline.n_points)
    ends = ctypes.string_at(outline.contours, outline.n_contours*ctypes.sizeof(ctypes.c_short))
    return points, tags, ends, face.glyph.metrics.horiAdvance, face.glyph.metrics.horiBearingX


def check_clipped_jieuj(face, component_gid, locations):
    """Follow both walls of the short right leg in the compiled TrueType outlines."""
    face.set_var_design_coords((400, 100, 100))
    flags = ft.FT_LOAD_NO_SCALE | ft.FT_LOAD_NO_HINTING | ft.FT_LOAD_NO_BITMAP
    anchors = ((127, 569), (167, 479), (100, 478), (132, 408))
    glyphs = [(face.get_char_index(cp), contour) for cp, contour in
              ((0xF265, 4), (0xF266, 5), (0xF267, 6))]
    glyphs.append((component_gid, 1))
    landmarks = {}
    for gid, contour in glyphs:
        face.load_glyph(gid, flags)
        outline = face.glyph.outline
        start = outline.contours[contour - 1] + 1
        end = outline.contours[contour] + 1
        # Match Regular on-curve landmarks so quadratic subdivisions may change.
        indices = {outline.points[i]: i for i in range(start, end) if outline.tags[i] & 1}
        landmarks[gid] = [indices[point] for point in anchors]

    count = 0
    for location in locations:
        face.set_var_design_coords(location)
        for gid, indices in landmarks.items():
            face.load_glyph(gid, flags)
            points = face.glyph.outline.points
            outer_base, outer_tip, inner_base, inner_tip = (points[i] for i in indices)
            for base, tip in ((outer_base, outer_tip), (inner_base, inner_tip)):
                assert tip[0] > base[0] and tip[1] < base[1], (gid, location, base, tip)
            # The outer wall must stay on the same side of the stroke at both ends.
            dx = outer_tip[0] - outer_base[0] + inner_tip[0] - inner_base[0]
            dy = outer_tip[1] - outer_base[1] + inner_tip[1] - inner_base[1]
            for outer, inner in ((outer_base, inner_base), (outer_tip, inner_tip)):
                assert dx * (outer[1] - inner[1]) > dy * (outer[0] - inner[0]), (gid, location)
        count += 1
    return {"glyphs": len(landmarks), "axis_locations": count, "glyph_checks": count * len(landmarks)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--word-list", type=Path, help="Optional UTF-8 file containing one Korean word per line")
    args = parser.parse_args()
    original = TTFont(INPUT)
    prepared = TTFont(OUTPUT)
    f, w = TTFont(FULL, lazy=True), TTFont(WEIGHT, lazy=True)
    expected = repertoire()
    for font in (f, w):
        for table in font["cmap"].tables:
            if table.isUnicode():
                assert set(table.cmap) <= expected
        assert set(font.getBestCmap()) == expected and len(expected) == 17066
        assert font["name"].getDebugName(13) == original["name"].getDebugName(13)
    assert f["maxp"].numGlyphs == w["maxp"].numGlyphs == len(prepared.getGlyphOrder())
    assert len(f["GSUB"].table.LookupList.Lookup) == len(original["GSUB"].table.LookupList.Lookup) == 44
    for font, axes in [(f, ["wght", "wdth", "HGHT"]), (w, ["wght"])]:
        assert [axis.axisTag for axis in font["fvar"].axes] == axes
        assert set(font["avar"].segments) == set(axes)
        assert [axis.AxisTag for axis in font["STAT"].table.DesignAxisRecord.Axis] == axes
        assert font["HVAR"].table.VarStore.VarRegionList.RegionAxisCount == len(axes)
    assert len(f["fvar"].instances) == 13 and len(w["fvar"].instances) == 9
    for tag in ("cmap", "glyf", "loca", "hmtx", "GSUB", "GPOS", "GDEF"):
        assert f.reader[tag] == w.reader[tag], tag
    result = dict(codepoints=len(expected), glyphs=f["maxp"].numGlyphs, gsub_lookups=44)
    result["woff2_tables_compared"] = [check_woff(path) for path in (FULL, WEIGHT)]
    old, full, weight = map(font_for, (INPUT, FULL, WEIGHT))
    source_order = original.getGlyphOrder()
    rev = prepared.getReverseGlyphMap()
    gid_map = {gid:rev[name] for gid, name in enumerate(source_order) if name in rev}
    compose = read_map("jamocompose.map")
    standard = read_map("hypua2jamocomposed.txt")
    decomposed = read_map("hypua2jamodecomposed.txt")
    keys = [key for key in standard if 0xe0bc <= key[0] <= 0xefff or 0xf100 <= key[0] <= 0xf66e]
    assert len(keys) == 5299 and len(compose) == 428
    cases = []
    def wrap(seq, tone):
        return (0xb17c, 0x302f, *seq, *((tone,) if tone else ()), 0xbe44)
    for key in keys:
        # Some distinct legacy glyphs map to the same Unicode spelling.
        for seq in (key, standard[key], decomposed[key]):
            assert shape(old, seq, gid_map) == shape(full, seq), key
        for tone in (0,0x302e,0x302f):
            cases.append((wrap(decomposed[key], tone), wrap(standard[key], tone)))
    groups = [[], [], []]
    for split, joined in compose.items():
        cp = joined[0]
        is_l = 0x1100 <= cp <= 0x115f or 0xa960 <= cp <= 0xa97c
        is_v = 0x1160 <= cp <= 0x11a7 or 0xd7b0 <= cp <= 0xd7c6
        group = 0 if is_l else 1 if is_v else 2
        groups[group].append((split, joined))
        prefix, suffix = [((),(0x119e,0x11f0)), ((0x1100,),(0x11f0,)), ((0x1100,0x1161),())][group]
        for tone in (0,0x302e,0x302f):
            cases.append((wrap(prefix+split+suffix, tone), wrap(prefix+joined+suffix, tone)))
    rng = random.Random(428)
    for _ in range(5000):
        parts = [rng.choice(group) for group in groups]
        tone = rng.choice((0, 0x302e, 0x302f))
        cases.append((wrap(sum((x for x, _ in parts), ()), tone), wrap(sum((y for _, y in parts), ()), tone)))
    for s in ["고\u200cᅡ", "갈\u200cᆨ", "고 ᅡ", "ᅙ ᅙᅡ", "◌〮", "ᅩᅡ", "가가", "가〯나"]:
        seq = tuple(map(ord, s))
        assert shape(old, seq, gid_map) == shape(full, seq)
    result["static_corpus_parity"] = 3*len(keys)
    if args.word_list:
        words = args.word_list.read_text(encoding="utf8").splitlines()
        for word in words:
            seq = tuple(map(ord, word))
            assert shape(old,seq,gid_map) == shape(full,seq) == shape(weight,seq), word
        result["additional_reference_words"] = len(words)
    locations = [(100,100,100),(400,100,100),(575,100,100),(900,100,100),(900,75,80),(250,125,120),(650,88,112)]
    for wg, wd, ht in locations:
        full.set_variations({"wght":wg, "wdth":wd, "HGHT":ht})
        weight.set_variations({"wght":wg})
        for split, joined in cases:
            ref = shape(full, joined)
            assert shape(full, split) == ref and all(g[0] for g in ref), (wg,wd,ht,split)
            if wd == ht == 100:
                assert shape(weight, split) == ref, (wg,split)
    result["split_joined_cases"] = len(cases)
    result["three_axis_shape_comparisons"] = len(cases)*len(locations)
    result["weight_shape_comparisons"] = len(cases)*sum(wd == ht == 100 for _, wd, ht in locations)
    ff, fw = ft.Face(str(FULL)), ft.Face(str(WEIGHT))
    grid = product(range(100, 901, 50), range(75, 126, 5), range(80, 121, 5))
    result["clipped_jieuj_grid"] = check_clipped_jieuj(ff, rev["cid28154"], grid)
    representative = f.getGlyphID(f.getBestCmap()[ord("한")])
    ff.set_var_design_coords((400,100,80))
    short = outline(ff,representative)
    ff.set_var_design_coords((400,100,120))
    tall = outline(ff,representative)
    assert short[0] != tall[0] and short[3] == tall[3]
    weights = (100, 200, 300, 400, 500, 575, 600, 700, 800, 900)
    for wg in weights:
        ff.set_var_design_coords((wg,100,100))
        fw.set_var_design_coords((wg,))
        for gid in range(ff.num_glyphs):
            assert outline(ff, gid) == outline(fw, gid), (wg, gid)
    result["freetype_all_glyph_contour_and_metric_comparisons"] = len(weights)*ff.num_glyphs
    result["weights_checked"] = weights
    full_vars = f["gvar"].variations
    weight_vars = w["gvar"].variations
    total_tuples = 0
    for name in f.getGlyphOrder():
        ref = [v for v in full_vars.pop(name) if set(v.axes) == {"wght"}]
        actual = weight_vars.pop(name)
        assert len(ref) == len(actual), name
        assert all(a.axes == b.axes and a.coordinates == b.coordinates for a,b in zip(ref,actual)), name
        total_tuples += len(actual)
    result["identical_decoded_weight_tuples"] = total_tuples
    result["files"] = {p.name: {"bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                       for p in sorted(DIST.glob("*")) if p.suffix in (".ttf",".woff2")}
    print(json.dumps(result, indent=2), flush=True)
    (ROOT / "build" / "verification.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    main()
