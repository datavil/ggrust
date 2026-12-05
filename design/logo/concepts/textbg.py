exec(open("light.py").read().split("variants = [")[0])

def split(uid, lower, ink):
    """Dark honeycomb on top; only the area holding the name changes."""
    use(False)
    edge = 62
    backing = "".join(hexagon(60 + math.sqrt(3) * 10 * (q + s / 2), 60 + 15 * s, 10.3, f'fill="{DARK}"')
                      for q in range(-9, 10) for s in range(-9, 10)
                      if 60 + 15 * s <= edge and math.hypot(math.sqrt(3) * 10 * (q + s / 2), 15 * s) <= 57.2)
    # the lower area is painted first; whole cells on dark backings give a clean honeycomb edge
    return (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{lower}"')
            + f'<g clip-path="url(#{uid})">{backing}{cells(72, 34, bottom=edge)}</g>' + text(81, 0.215, ink) + frame(8))

def over(uid, peak):
    """Honeycomb fills the whole hexagon and the name sits directly on it, with no backing."""
    use(False)
    return (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{DARK}"')
            + f'<g clip-path="url(#{uid})">{cells(*peak)}</g>' + text(76, 0.265, "#ffffff", weight=13) + frame(8))

variants = {"n1-light-text-area": lambda u: split(u, "#f7f5f0", "#1c1b19"),
            "n2-white-text-area": lambda u: split(u, "#ffffff", "#1c1b19"),
            "n3-orange-text-area": lambda u: split(u, "#f26b43", "#ffffff"),
            "n4-text-on-cells": lambda u: over(u, (75, 33))}
sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1200" font-family="Helvetica"><rect width="1200" height="1200" fill="#f7f5f0"/>'
for i, (name, build) in enumerate(variants.items()):
    open(f"{name}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 116 116" role="img" aria-label="ggrust">{build(name)}</svg>')
    x, y = (i % 2) * 600, (i // 2) * 600
    sheet += f'<svg x="{x+110}" y="{y+50}" width="380" height="380" viewBox="2 2 116 116">{build(name+"a")}</svg>'
    for j, z in enumerate((160, 96, 64)):
        sheet += f'<svg x="{x+120+(0,200,330)[j]}" y="{y+520-z//2}" width="{z}" height="{z}" viewBox="2 2 116 116">{build(name+str(z))}</svg>'
    sheet += f'<text x="{x+20}" y="{y+38}" font-size="24" fill="#1c1b19">{name}</text>'
open("textbg.svg", "w").write(sheet + "</svg>")
