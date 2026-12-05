import math
exec(open("final/build.py").read().split("def sticker():")[0].replace('from pathlib import Path\n', ''))
TEXT = open("final/lettering.svgfrag").read().strip()
O1, O2, O3 = "#f26b43", "#c4583a", "#85432f"                # orange steps, solid
G1, G2, G3 = "#8f8b85", "#66635e", "#45433f"                # soft warm greys

def old_cells():
    out = ""
    for q in range(-9, 10):
        for s in range(-9, 10):
            x, y = 60 + math.sqrt(3) * 10 * (q + s / 2), 60 + 15 * s
            if math.hypot(x - 60, y - 60) > 57.2 or y > 62: continue
            d = math.hypot(x - 72, y - 34)
            color = O1 if d < 15 else O2 if d < 23 else G1 if d < 31 else G2 if d < 40 else G3
            out += hexagon(x, y, 8.9, f'fill="{color}"')
    return out

ROWS = ((27.2, (52, 68)), (41.1, (44, 60, 76)), (55, (36, 52, 68, 84)))
def pyramid(colors, rows=ROWS):
    spots = [(x, y) for y, xs in rows for x in xs]
    return "".join(hexagon(x, y, 8.4, f'fill="{c}"') for (x, y), c in zip(spots, colors))

def build(uid, cells, inside=DARK, text=PAPER):
    return (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{inside}"')
            + f'<g clip-path="url(#{uid})">{cells}</g>' + TEXT.replace('fill="#f7f5f0"', f'fill="{text}"') + frame(8))

full = (G2, O1,  G2, O2, O1,  G3, G2, O2, O3)
variants = {
 "t1-same-cells-no-blue": (old_cells(),),
 "t2-whole-cells": (pyramid(full),),
 "t3-one-accent": (pyramid((G2, O1, G3, G2, G2, G3, G3, G3, G2)),),
 "t4-all-grey": (pyramid((G1, G1, G2, G2, G1, G3, G3, G2, G2)),),
 "t5-soft-charcoal": (pyramid(("#7d7973", O1, "#6a6761", O2, O1, "#55524d", "#6a6761", O2, O3)), "#34322f"),
 "t6-light-grey": (pyramid(("#c9c5be", O1, "#d3cfc8", "#f29b80", O1, "#dedad4", "#d3cfc8", "#f29b80", "#f7c3b2")), "#f0eee9", "#1c1b19"),
}
sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1200" font-family="Helvetica"><rect width="1200" height="1200" fill="#f7f5f0"/>'
for i, (name, args) in enumerate(variants.items()):
    open(f"{name}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 116 116" role="img" aria-label="ggrust">{build(name, *args)}</svg>')
    x, y = (i % 3) * 400, (i // 3) * 600
    sheet += f'<svg x="{x+25}" y="{y+70}" width="350" height="350" viewBox="2 2 116 116">{build(name+"a", *args)}</svg>'
    for j, z in enumerate((128, 80)):
        sheet += f'<svg x="{x+(75,245)[j]}" y="{y+500-z//2}" width="{z}" height="{z}" viewBox="2 2 116 116">{build(name+str(z), *args)}</svg>'
    sheet += f'<text x="{x+25}" y="{y+45}" font-size="24" fill="#1c1b19">{name}</text>'
open("calm.svg", "w").write(sheet + "</svg>")
