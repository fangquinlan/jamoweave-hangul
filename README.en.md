# JamoWeave Hangul

[简体中文](README.md) · **English** · [日本語](README.ja.md) · [한국어](README.ko.md)

**JamoWeave Hangul is an open-source Korean variable font for Old Hangul (옛한글) and modern Korean.** It shapes sequences of Hangul jamo into syllable blocks and places single and double tone marks to their left. Weight, width and height are adjustable in both historical and modern text.

![A point traces a curve through a cube of weight, width and height. Moon, star and two densely packed Hanyang syllables change together as the point moves.](docs/images/old-hangul-axes.gif)

The point’s coordinates set weight (`wght`), width (`wdth`) and height (`HGHT`) for all four syllables in each frame. Watch the final consonant cluster in the lower-right syllable, `U+F267`. Three consonants share the bottom of the block as the strokes grow heavier, narrower or taller.

The bottom row uses two legacy Hanyang private-use (PUA) code points directly. `U+E9F8` breaks down into **2 initial, 3 medial and 2 final jamo**. `U+F267` has **3 + 2 + 3**, the longest decomposition in the table. Both syllables can also be written as standard Unicode jamo sequences. [KTUG Hanyang decomposition table](data/hypua2jamodecomposed.txt)

## Download

| Family | Variable axes | Download v1.0.1 |
| --- | --- | --- |
| JamoWeave Hangul | Weight `wght` 100–900, width `wdth` 75–125, height `HGHT` 80–120 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangul-VF.woff2) |
| JamoWeave Hangul Weight | Weight `wght` 100–900 | [TTF](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.ttf) · [WOFF2](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/JamoWeaveHangulWeight-VF.woff2) |

Install the TTF for desktop use or serve the WOFF2 on the web. If you only need weight, the smaller edition provides the same Old Hangul shaping in a **3.88 MiB WOFF2**. Both families default to weight 400. The weight-only edition keeps width and height at 100. [All releases and checksums](https://github.com/fangquinlan/jamoweave-hangul/releases)

![Two words from the Hunminjeongeum. Moon contains the historical vowel arae-a and has one highlighted tone dot on the left. Star has two.](docs/images/moon-and-star.png)

*The examples section of the Hunminjeongeum gives `ᄃᆞᆯ〮` for “moon” and `별〯` for “star.” The tone marks are colored separately in the specimen so you can see where they sit. [Read the source text](https://zh.wikisource.org/wiki/訓民正音#用字例)*

## Character coverage

| Characters | Coverage |
| --- | --- |
| Modern Hangul | All 11,172 precomposed syllables |
| Old Hangul | Conjoining initial, medial and final jamo, Jamo Extended-A and Extended-B, fillers, and both Korean tone marks `U+302E 〮` and `U+302F 〯` |
| Compatibility forms | Compatibility jamo, 52 halfwidth jamo, and 63 parenthesized, circled or standard-symbol characters in `U+3200–321E` and `U+3260–327F`, including `㉠` |
| Legacy Hanyang PUA | 5,299 mapped syllables, plus 24 private-use jamo mappings present in the source font and documented in the KTUG tables |
| Layout support | Space, no-break space and dotted circle `U+25CC ◌` for shaping decomposed jamo with tone marks |

Each family covers **17,066 code points**, including all **11,739** characters with the Unicode 18 property `Script=Hangul`. The four two-syllable symbols `㈝ ㈞ ㉼ ㉽` use enclosures and syllables from the font. Latin, digits, Hanja, kana and general punctuation use the next suitable font in your stack. [Unicode 18 script data](https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt)

The KTUG tables document 129 ways to spell compound initials, 118 for medials and 181 for finals using separate jamo. For example, `고ᅡ` shapes as `과`, and `갈ᆨ` as `갉`. The fully split `ᄀ고ᅡᆯᆨ〯` and precomposed `꽑〯` produce the same glyphs and tone-mark placement. Some Hanyang PUA code points specify distinct glyphs for the same Unicode jamo sequence. Using those PUA characters preserves the original choice of form.

## Use on the web

Place the downloaded WOFF2 alongside your stylesheet. `HGHT` is the case-sensitive tag for the custom height axis.

```css
@font-face {
  font-family: "JamoWeave Hangul";
  src: url("./JamoWeaveHangul-VF.woff2") format("woff2");
  font-weight: 100 900;
  font-stretch: 75% 125%;
}

:lang(ko) {
  font-family: "JamoWeave Hangul", sans-serif;
}

.condensed-korean {
  font-weight: 650;
  font-stretch: 85%;
  font-variation-settings: "HGHT" 105;
}
```

## Build from source

Use Python 3.11 or later and run these commands from the repository root. A full build computes compatible masters for every glyph. Set `JAMOWEAVE_WORKERS` to choose the number of worker processes (default cap of 8). With multithreaded BLAS, you can set `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `OMP_NUM_THREADS` to `1` each.

```sh
python -m pip install -r requirements.txt
python tools/build_designspace.py
python tools/package_fonts.py
python tools/verify_release.py
```

`dist/` contains two TTFs, two WOFF2s and SHA-256 checksums. The verification script writes its results to `build/verification.json`. To run the browser checks, start `python -m http.server --bind 127.0.0.1 8000` from the repository root, open `http://127.0.0.1:8000/tests/browser.html` and select **Run checks**.

[Outline solver and spacing formulas](ALGORITHM.md) · [v1.0.1 checks and file sizes](VERIFICATION.md) · [Outline and design sources](sources/README.md) · [Hanyang mapping tables](data/README.md)

## License and credits

The fonts and outlines are licensed under the **SIL Open Font License 1.1**. The outlines derive from NAVER / NHN’s NanumBarunGothic YetHangul, designed by FONTRIX. The independent build and verification scripts are **MIT** licensed. The KTUG mapping tables are in the public domain.

[Font license](OFL.txt) · [Code license](LICENSE-MIT.txt)
