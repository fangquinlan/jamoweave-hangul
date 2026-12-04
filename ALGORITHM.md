# Outline generation and verification

The build starts with the supplied regular CFF outlines. It classifies contours, samples stroke walls and open gaps, and estimates vertical and horizontal stem widths. For each variation master it solves a weighted least-squares system for corresponding Bézier control points. The terms cover alignment, stem thickness, rounded shapes, short identifying strokes, gaps, and placement in a syllable. The solver checks the result and can reduce deformation strength for a difficult glyph.

The design space has 19 solved locations. Regular, Thin, Bold and Black define the weight line. The remaining locations sample width, height and selected combinations. Intermediate locations use OpenType variation-region interpolation. The build converts compatible cubic masters to quadratic together, fits `gvar` deltas, and builds a separate region store for advance widths. Zero-advance vowel and final components need the same origin convention as the advancing initial.

## Short diagonal strokes in crowded initials

The first `ㅈ` in Hanyang `U+F267` has a short right leg. The source outline cuts its tip at an angle to leave room for the next consonant. In v1.0.0 the inner wall of that leg turned upward at weight 100, collapsing the visible fork. The v1.0.1 solver recognizes oblique straight and gently curved end caps, filters stroke-width samples that span two legs, and checks the nearby white space when identifying a clipped leg. During thinning it constrains the separation of the two walls, the direction of the tip and the reach of the leg. Detection uses the regular outline geometry.

`tools/verify_release.py` locates the two ends of each wall in the regular TrueType outline, then follows the same points in FreeType across the three axes. It checks wall direction and wall order for `U+F265`, `U+F266`, `U+F267` and their shared initial design in the unencoded component `cid28154`.

## Anisotropic scaling correction

Let two locally parallel stroke boundaries have unit normal \(n\) and perpendicular separation \(d\). If the design is stretched by \(S=\mathrm{diag}(s_x,s_y)\), then the new unit normal is \(S^{-T}n/\lVert S^{-T}n\rVert\). The perpendicular separation becomes

\[
d'=\frac{d}{\lVert S^{-T}n\rVert}.
\]

The earlier v5.7 solver used \(d\lVert S n\rVert\) on the right-hand side of a constraint measured along the new normal. This is the length of the transformed point-to-point segment. For an original 100-unit gap at 45°, with horizontal scale 0.75 and vertical scale 1.20, the two numbers are 100.06 and 89.94 units. The former overestimates perpendicular separation by 11.25%. The discrepancy vanishes with uniform scaling and with axis-aligned normals. The affected term also has a cap, so the example describes the formula error, not a measured 11.25% change in final ink. The release rebuilds the masters using the projected distance.

## Limits of the checks

The gap constraints have finite penalty weights and a capped iteration count. A successful solve provides no mathematical guarantee of a minimum clearance at every point. Geometry validation flattens Bézier curves and tolerates limited overlap. The original winding check measured the largest control-point polygon in each default glyph. It cannot establish correct winding for every hole or every interpolated location.

The masters also undergo approximation: the cubic-to-quadratic conversion uses a 1-unit tolerance, integer master coordinates are rounded, and small higher-order variations can be pruned. The regular design's layout and metrics can be compared exactly even where the converted curves differ. WOFF2 compression takes place **after** this process and is lossless relative to each finished TTF.

## Repertoire and file size

The subset keeps the Korean code points plus glyphs reachable through layout substitution. Removing every unencoded glyph would discard Old Hangul components and intermediate forms used by `ccmp`. The 52 halfwidth forms are derived from the corresponding compatibility letters. The four two-syllable enclosed forms use enclosures and syllable outlines from the same source. The supplied mapping tables identify the Hanyang PUA entries.

In the weight-only family, `wdth` and `HGHT` are fixed at their defaults. Every `gvar` tuple whose support peaks on a pinned axis has zero scalar throughout that line. The packager copies the surviving IUP point lists and delta streams, projects the advance-width store, and retains nine named weights. The `fvar`, `avar` and `STAT` tables describe only weight in this family.

[OpenType glyph variations](https://learn.microsoft.com/en-us/typography/opentype/spec/gvar) · [OpenType variation overview](https://learn.microsoft.com/en-us/typography/opentype/spec/otvaroverview) · [fontTools instancer](https://fonttools.readthedocs.io/en/latest/varLib/instancer.html)
