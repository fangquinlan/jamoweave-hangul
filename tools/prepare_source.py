"""Prepare the Korean repertoire and build missing compatibility symbols."""
from pathlib import Path
import unicodedata

from fontTools import subset
from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "sources" / "YetHangulGothicJamo-Regular.otf"
OUTPUT = ROOT / "build" / "korean-source.otf"


def repertoire():
    # The PUA ranges are the Korean TeX Users Group's Hanyang assignments
    # present in the supplied design. U+F805 has no documented mapping.
    ranges = [(0x1100, 0x11FF), (0x302E, 0x302F), (0x3131, 0x318E),
              (0x3200, 0x321E), (0x3260, 0x327F), (0xA960, 0xA97C),
              (0xAC00, 0xD7A3), (0xD7B0, 0xD7C6), (0xD7CB, 0xD7FB),
              (0xE0BC, 0xEFFF), (0xF100, 0xF66E),
              (0xF806, 0xF80C), (0xF83D, 0xF83D), (0xF840, 0xF84F)]
    result = {cp for start, end in ranges for cp in range(start, end + 1)}
    result.update(cp for cp in range(0xFFA0, 0xFFDD) if unicodedata.decomposition(chr(cp)))
    # The dotted circle participates in the split-Jamo / tone-mark GSUB path.
    return result | {0x20, 0xA0, 0x25CC}


def prepare():
    font = TTFont(INPUT, recalcTimestamp=False)
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    cff = font["CFF "].cff
    top = cff.topDictIndex[0]
    private = top.FDArray[0].Private
    order = list(font.getGlyphOrder())
    charset = list(top.charset)
    new = {}

    def insert(cp, width, recording):
        assert cp not in cmap
        name = f"cid{top.CIDCount:05d}"
        top.CIDCount += 1
        pen = T2CharStringPen(width, None)
        recording.replay(pen)
        bounds = BoundsPen(None)
        recording.replay(bounds)
        top.FDSelect.gidArray.append(0)
        top.CharStrings.charStrings[name] = len(order)
        top.CharStrings.charStringsIndex.append(pen.getCharString(private=private, globalSubrs=cff.GlobalSubrs))
        order.append(name)
        charset.append(name)
        font["hmtx"][name] = (width, round(bounds.bounds[0]) if bounds.bounds else 0)
        new[cp] = name

    # The first two contours of these source glyphs are the enclosure.
    # Place the two Hangul syllables in equal cells inside the original enclosure.
    for cp, shell, word in [(0x321D, 0x3200, "오전"), (0x321E, 0x3200, "오후"),
                            (0x327C, 0x3260, "참고"), (0x327D, 0x3260, "주의")]:
        source = RecordingPen()
        glyphs[cmap[shell]].draw(source)
        recording = RecordingPen()
        closed = 0
        for op, args in source.value:
            recording.value.append((op, args))
            if op == "closePath":
                closed += 1
                if closed == 2:
                    break
        assert closed == 2
        for char, center in zip(word, (294, 598)):
            glyph = glyphs[cmap[ord(char)]]
            bounds = BoundsPen(glyphs)
            glyph.draw(bounds)
            x0, y0, x1, y1 = bounds.bounds
            scale = min(275 / (x1 - x0), 367 / (y1 - y0))
            transform = Transform(scale, 0, 0, scale, center - scale*(x0+x1)/2, 300 - scale*(y0+y1)/2)
            glyph.draw(TransformPen(recording, transform))
        insert(cp, 892, recording)

    for cp in range(0xFFA0, 0xFFDD):
        decomposition = unicodedata.decomposition(chr(cp)).split()
        if not decomposition:
            continue
        assert decomposition[0] == "<narrow>"
        name = cmap[int(decomposition[1], 16)]
        recording = RecordingPen()
        glyphs[name].draw(TransformPen(recording, Transform().scale(0.5, 1)))
        insert(cp, round(font["hmtx"][name][0] / 2), recording)

    top.charset = charset
    font.setGlyphOrder(order)
    font["maxp"].numGlyphs = len(order)
    for table in font["cmap"].tables:
        if table.isUnicode() and table.format in (4, 12):
            table.cmap.update(new)
    expected = repertoire()
    assert not (expected - font.getBestCmap().keys()), sorted(expected-font.getBestCmap().keys())
    options = subset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.name_legacy = True
    options.notdef_outline = True
    options.glyph_names = True
    sub = subset.Subsetter(options=options)
    sub.populate(unicodes=expected)
    sub.subset(font)
    assert set(font.getBestCmap()) == expected
    OUTPUT.parent.mkdir(exist_ok=True)
    font.save(OUTPUT)
    print(f"Korean source: {len(expected)} code points, {len(font.getGlyphOrder())} glyphs", flush=True)


if __name__ == "__main__":
    prepare()
