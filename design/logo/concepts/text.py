import sys, math
sys.path.insert(0, "final")
exec(open("final/build.py").read().split("def write(")[0])

def cells(peak_x, peak_y, bottom=999):
    out = ""
    for q in range(-9, 10):
        for s in range(-9, 10):
            x, y = 60 + math.sqrt(3) * 10 * (q + s / 2), 60 + 15 * s
            if math.hypot(x - 60, y - 60) > 57.2 or y > bottom:
                continue
            d = math.hypot(x - peak_x, y - peak_y)
            color, level = (ORANGE, 1 - d / 80) if d < 22 else ((BLUE, 1.2 - d / 62) if d < 46 else (PAPER, max(0.62 - d / 160, 0.12)))
            out += hexagon(x, y, 8.9, f'fill="{color}" fill-opacity="{min(max(level, 0.12), 1):.2f}"')
    return out

def text(center_y, scale, color=PAPER, extra="", weight=12):
    # letters span x 0.5..269.5 and y 24..108 in their own units; the x-height centre is 63
    return (f'<g transform="translate({60 - 135 * scale:.2f} {center_y - 66 * scale:.2f}) scale({scale})">'
            f'<path d="{LETTERS}" fill="none" stroke="{color}" stroke-width="{weight}" stroke-linejoin="round"{extra}/></g>')

def sticker(name, uid):
    if name == "l1-bottom":     body = cells(72, 34, bottom=62), text(79, 0.235)
    elif name == "l2-band":     body = cells(75, 33), f'<rect x="0" y="46" width="120" height="30" fill="{DARK}"/>' + text(61, 0.29)
    elif name == "l3-overlay":  body = cells(75, 43), text(61, 0.30, DARK, weight=30) + text(61, 0.30, PAPER)
    else:                       body = cells(72, 30, bottom=50), text(73, 0.265)
    return (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{DARK}"')
            + f'<g clip-path="url(#{uid})">{body[0]}{body[1]}</g>' + frame(8))

names = ["l1-bottom", "l2-band", "l3-overlay", "l4-big-text"]
sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1200" font-family="Helvetica"><rect width="1200" height="1200" fill="#f7f5f0"/>'
for i, name in enumerate(names):
    open(f"{name}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 116 116" role="img" aria-label="ggrust">{sticker(name, name)}</svg>')
    x, y = (i % 2) * 600, (i // 2) * 600
    sheet += f'<svg x="{x+110}" y="{y+50}" width="380" height="380" viewBox="2 2 116 116">{sticker(name, name+"a")}</svg>'
    for j, z in enumerate((160, 96, 64)):
        sheet += f'<svg x="{x+120+(0,200,330)[j]}" y="{y+520-z//2}" width="{z}" height="{z}" viewBox="2 2 116 116">{sticker(name, name+str(z))}</svg>'
    sheet += f'<text x="{x+20}" y="{y+38}" font-size="24" fill="#1c1b19">{name}</text>'
open("text.svg", "w").write(sheet + "</svg>")
