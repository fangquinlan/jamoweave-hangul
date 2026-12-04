"""Name the release families, derive the weight axis, and compress both for the web."""
from pathlib import Path
import hashlib

from fontTools.ttLib import TTFont, woff2
from weight_slice import weight_only

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "build" / "designspace.ttf"
DIST = ROOT / "dist"
VERSION = "1.000"


def set_names(font, family, ps):
    project = "JamoWeave Hangul contributors"
    names = {
        1: family, 2: "Regular", 3: f"{ps}-{VERSION}", 4: family,
        5: "Version "+VERSION, 6: ps, 8: project,
        9: "FONTRIX Inc. (upstream design); JamoWeave Hangul contributors (adaptation)",
        11: "https://github.com/fangquinlan/jamoweave-hangul",
        16: family, 17: "Regular", 25: ps,
    }
    for instance in font["fvar"].instances:
        label = font["name"].getDebugName(instance.subfamilyNameID)
        names[instance.postscriptNameID] = ps+"-"+label
    for rec in font["name"].names:
        if rec.nameID in names:
            rec.string = names[rec.nameID].encode(rec.getEncoding())
    font["head"].fontRevision = float(VERSION)


def package():
    DIST.mkdir(exist_ok=True)
    files = []
    for only_weight in (False, True):
        with TTFont(DESIGN, lazy=True, recalcBBoxes=False, recalcTimestamp=False) as font:
            suffix = " Weight" if only_weight else ""
            family = "JamoWeave Hangul"+suffix
            ps = family.replace(" ", "")+"VF"
            if only_weight:
                weight_only(font)
            set_names(font, family, ps)
            ttf = DIST / (family.replace(" ", "")+"-VF.ttf")
            font.save(ttf)
        web = ttf.with_suffix(".woff2")
        # Brotli-compress the original table streams without a glyf/loca transform.
        woff2.compress(ttf, web, transform_tables=set())
        files.extend([ttf, web])
        print(f"{family}: {ttf.stat().st_size:,} bytes (TTF), {web.stat().st_size:,} bytes (WOFF2)", flush=True)
    lines = []
    for path in sorted(files):
        with path.open("rb") as stream:
            lines.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {path.name}\n")
    (DIST/"SHA256SUMS.txt").write_bytes("".join(lines).encode("ascii"))


if __name__ == "__main__":
    package()
