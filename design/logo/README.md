# ggrust logo record (December 2026)

## Final logo

`s2`: a full orange hexagon frame, a dark interior, hexbins in the upper part with the
density peaking toward the upper right, and "ggrust" below in Space Grotesk Bold
(weight 700, tracking -0.03em), the datavil.org wordmark family, converted to paths.
It looks the same on light and dark pages. The favicon is a seven-bin cut without text.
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
| `grotesk.png` | the datavil banner font, s1 to s6 | s2 bold chosen |

## Palette

orange `#f26b43`, blue `#3e95fe`, paper `#f7f5f0`, dark `#161513`. The previous rust
`#b7410e` identity and the ring-of-dots favicon are retired.

The concept scripts in `concepts/` are kept as a record of the exploration; some need a
font path as an argument or point at fonts on the original machine.
