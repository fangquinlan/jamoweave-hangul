# v1.0.1 verification

| Artifact | Bytes | MiB |
| --- | ---: | ---: |
| `JamoWeaveHangul-VF.ttf` | 40,633,932 | 38.75 |
| `JamoWeaveHangul-VF.woff2` | 17,266,036 | 16.47 |
| `JamoWeaveHangulWeight-VF.ttf` | 11,434,816 | 10.91 |
| `JamoWeaveHangulWeight-VF.woff2` | 4,067,948 | 3.88 |

### Shaping, weight slice and file formats

- Both editions contain 17,066 code points and 20,682 glyphs. Regular shaping matched the source in 15,897 Hanyang checks and all 64 historical words. HarfBuzz also passed 155,267 split/joined comparisons and 88,724 comparisons between editions.
- At ten weights along the default-width and default-height line, the editions matched in all 206,820 FreeType outline and metric comparisons. Their 60,434 retained weight tuples matched. Both WOFF2 files passed decoded-table comparison with their corresponding TTFs.
- Google Chrome 158 passed 162 raster comparisons across the four font files and 168 split/joined raster comparisons. These include the Hanyang, composed-jamo and eight-jamo spellings of `U+F267`.
- Across 18 non-default masters per drawn glyph, the solver used its affine fallback 6 times. The release report records the counts by glyph category.

[Download the machine-readable v1.0.1 report](https://github.com/fangquinlan/jamoweave-hangul/releases/download/v1.0.1/verification-v1.0.1.json)

# v1.0.0 verification

| Artifact | Bytes | MiB |
| --- | ---: | ---: |
| `JamoWeaveHangul-VF.ttf` | 40,633,152 | 38.75 |
| `JamoWeaveHangul-VF.woff2` | 17,279,660 | 16.48 |
| `JamoWeaveHangulWeight-VF.ttf` | 11,434,652 | 10.90 |
| `JamoWeaveHangulWeight-VF.woff2` | 4,075,628 | 3.89 |

The previous three-axis development TTF was 44,369,304 bytes. The Korean-only three-axis TTF is 8.42% smaller. The weight-only TTF is 74.23% smaller than that same baseline. WOFF2 preserves the final TTF table contents. The comparison permits the OpenType container checksum and the `head` lossless-compression flag to differ.

## Shaping and axis checks

- Both editions contain 17,066 code points, 20,682 glyphs and 44 GSUB lookups. Their cmaps include all 11,739 characters whose Unicode 18 `Script` property is `Hangul`.
- Direct Hanyang PUA, composed jamo and decomposed jamo spellings of 5,299 historical syllables matched the pre-subset regular source in 15,897 checks of shaped glyph identity and placement. Sixty-four tone-marked words from the *Hunminjeongeum* examples section matched at default settings.
- HarfBuzz compared 22,181 split and joined spellings at each of seven three-axis locations (155,267 pairs), including narrow/heavy and wide/light settings. The same corpus was compared between the weight-only and three-axis families at four positions on the default-width/default-height line (88,724 comparisons).
- Both TTFs have identical default outline, metric and Korean layout tables. Across all 20,682 glyphs at ten weights, FreeType returned identical points, outline tags, contour endpoints, advances and horizontal bearings between the two editions (206,820 comparisons). The 60,434 retained `gvar` tuples also have identical support regions, point selections and deltas after decoding. Each WOFF2 was checked against all 19 tables in its corresponding TTF.
- Microsoft Edge 158 passed 126 raster comparisons between file formats and families, plus 120 split/joined pixel comparisons. Platform-font inspection confirmed that the Korean sample used the downloaded JamoWeave font, while the Latin and Hanja samples used the system fallback. These browser checks used horizontal text.

## Geometry limits

The solver evaluated 18 non-default masters per drawn glyph. Four glyph/master solves used the final affine fallback, two in the encoded jamo group and two in the PUA group. Neither the modern syllable group nor the group of 3,070 drawn, unencoded jamo components used that fallback.

Compared with the previous development TTF, 25 of the 11,172 modern syllables have a different quadratic point count at Regular. Their advances and horizontal bearings are identical. Quadratic subdivisions are chosen jointly for all masters, so regenerating masters can affect the default point representation as well. The exact weight-line comparisons above refer to the two **released** editions. The sampled geometry checks do not prove every intermediate outline free of defects.

[Unicode 18 script data](https://www.unicode.org/Public/18.0.0/ucd/Scripts.txt) · [훈민정음 / 訓民正音](https://zh.wikisource.org/wiki/訓民正音) · [Outline algorithm](ALGORITHM.md)
