# ggrust logo record (December 2026)

## Final logo

`u4`: nine whole hexbins in solid warm greys with an orange cluster leaning right,
"ggrust" below in Space Grotesk Bold (weight 700, tracking -0.03em, converted to paths),
on a soft charcoal hexagon with a black frame and a thin orange inner line. The line
keeps the outline visible on dark pages. The favicon is a seven-bin cut without text.
Assets and generator are in `final/` (`cd final && python3 build.py`).
Space Grotesk is licensed under the SIL Open Font License 1.1.

## How we got there

| Sheet | Tried | Feedback |
| --- | --- | --- |
| `sheet.png` | g1 clean bins, g2 solid, g3 flower, g4 fit, g5 bars | g1, but the bins leave gaps |
| `filled.png` | clipped honeycombs h1 to h4 | h4 off-center, with the new palette |
| `palette.png` | i1 to i4 colorings | i3 and i4, but not their edge colors |
| `edges.png` | orange, zoned, gradient, frameless | full orange frame, vary the inside |
| `inside.png` | k1 to k6 interiors | k1 dark chosen |
| `text.png` | name inside the hexagon, l1 to l4 | l1 bottom |
| `light.png`, `textbg.png` | light interiors and text backgrounds | stayed dark |
| `fonts.png` | custom, JetBrains, DejaVu, Computer Modern | none reflects the project |
| `grotesk.png` | the datavil banner font, s1 to s6 | s2 bold chosen, shipped first |
| `calm.png` | no blue, soft grey, t1 to t6 (s2 had come to look busy) | t5 soft charcoal |
| `border.png` | black borders, u1 to u4 | u4 orange line chosen |

## Palette

orange `#ff772f` (steps `#ca5404`, `#89411c`), charcoal `#34322f`, black `#161513`,
warm greys `#8f8b85` to `#55524d`, paper `#f7f5f0`. The blue of `s2`, the older rust
`#b7410e` identity and the ring-of-dots favicon are retired.

Palette update (December 2026): the orange moved with the org palette (the "p4 vivid cobalt" pair); its steps keep their lightness at the new hue. The
old pair (`#e4572e` / `#2485f1` light, `#f26b43` / `#3e95fe` dark) had identical luminance
and hues 142 degrees apart in OKLCH, so neither color led. p4 keeps orange near hue 45 at
full chroma and makes blue clearly darker (OKLCH lightness 0.67 vs 0.50 on light pages).
The colors were swapped by hex code and the PNGs recolored pixel by pixel; the study is in
datavil.github.io `design/palette/`.

The concept scripts in `concepts/` are kept as a record of the exploration; some need a
font path as an argument or point at fonts on the original machine.
