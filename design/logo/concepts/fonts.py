import math, os, sys
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont
exec(open("light.py").read().split("variants = [")[0])
DEJAVU = os.path.dirname(sys.argv[1])
JETBRAINS = "/Users/zaf4/datavil/cellestial-examples/assets/JetBrainsMono-SemiBold.ttf"

def outline(path, width=62, height=21, center_y=80):
    """'ggrust' as paths from a font file, fitted inside the lower part of the hexagon."""
    font = TTFont(path); glyphs = font.getGlyphSet(); table = font.getBestCmap()
    advance, shapes, left, bottom, right, top = 0, [], 1e9, 1e9, -1e9, -1e9
    for letter in "ggrust":
        name = table[ord(letter)]; pen = SVGPathPen(glyphs); glyphs[name].draw(pen)
        bounds = BoundsPen(glyphs); glyphs[name].draw(bounds); x0, y0, x1, y1 = bounds.bounds
        shapes.append((advance, pen.getCommands()))
        left, right = min(left, advance + x0), max(right, advance + x1)
        bottom, top = min(bottom, y0), max(top, y1)
        advance += glyphs[name].width
    scale = min(width / (right - left), height / (top - bottom))
    body = "".join(f'<path transform="translate({x} 0)" d="{d}"/>' for x, d in shapes)
    return (f'<g fill="#f7f5f0" transform="translate({60 - scale * (left + right) / 2:.2f} {center_y + scale * (top + bottom) / 2:.2f}) '
            f'scale({scale:.5f} {-scale:.5f})">{body}</g>')

def sticker_with(uid, lettering):
    use(False)
    return (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{DARK}"')
            + f'<g clip-path="url(#{uid})">{cells(72, 34, bottom=62)}</g>' + lettering + frame(8))

variants = {"f1-current-custom": text(79, 0.235, "#f7f5f0"),
            "f2-jetbrains-mono": outline(JETBRAINS),
            "f3-dejavu-sans-bold": outline(f"{DEJAVU}/DejaVuSans-Bold.ttf"),
            "f4-dejavu-mono-bold": outline(f"{DEJAVU}/DejaVuSansMono-Bold.ttf"),
            "f5-dejavu-serif-bold": outline(f"{DEJAVU}/DejaVuSerif-Bold.ttf"),
            "f6-computer-modern": outline(f"{DEJAVU}/cmb10.ttf")}
sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1200" font-family="Helvetica"><rect width="1200" height="1200" fill="#f7f5f0"/>'
for i, (name, lettering) in enumerate(variants.items()):
    open(f"{name}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 116 116" role="img" aria-label="ggrust">{sticker_with(name, lettering)}</svg>')
    x, y = (i % 3) * 400, (i // 3) * 600
    sheet += f'<svg x="{x+25}" y="{y+70}" width="350" height="350" viewBox="2 2 116 116">{sticker_with(name+"a", lettering)}</svg>'
    for j, z in enumerate((128, 80)):
        sheet += f'<svg x="{x+(75,245)[j]}" y="{y+500-z//2}" width="{z}" height="{z}" viewBox="2 2 116 116">{sticker_with(name+str(z), lettering)}</svg>'
    sheet += f'<text x="{x+25}" y="{y+45}" font-size="24" fill="#1c1b19">{name}</text>'
open("fonts.svg", "w").write(sheet + "</svg>")
