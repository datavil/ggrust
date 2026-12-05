import math
from pathlib import Path
# the logo carries its own interior, so one file serves light and dark pages
DARK, INSIDE = "#161513", "#34322f"
ORANGE, MID, LOW = "#ff772f", "#ca5404", "#89411c"

def points(x, y, radius):
    return " ".join(f"{x+radius*math.cos(math.radians(a)):.2f},{y+radius*math.sin(math.radians(a)):.2f}" for a in range(-90, 270, 60))

def hexagon(x, y, radius, attributes):
    return f'<polygon points="{points(x, y, radius)}" {attributes}/>'

def border(line_width):
    """Black frame with a thin orange line inside it, so the outline survives on dark pages."""
    return (hexagon(60, 60, 54, f'fill="none" stroke="{DARK}" stroke-width="8" stroke-linejoin="round"')
            + hexagon(60, 60, 49.2, f'fill="none" stroke="{ORANGE}" stroke-width="{line_width}" stroke-linejoin="round"'))

def sticker():
    """The logo: nine whole hexbins with an orange cluster leaning right, the name below.

    lettering.svgfrag is "ggrust" in Space Grotesk Bold (wght 700, tracking -0.03em),
    the datavil.org wordmark family, converted to paths.
    """
    rows = ((27.2, (52, 68)), (41.1, (44, 60, 76)), (55, (36, 52, 68, 84)))
    colors = ("#7d7973", ORANGE, "#6a6761", MID, ORANGE, "#55524d", "#6a6761", MID, LOW)
    spots = [(x, y) for y, xs in rows for x in xs]
    cells = "".join(hexagon(x, y, 8.4, f'fill="{c}"') for (x, y), c in zip(spots, colors))
    lettering = Path("lettering.svgfrag").read_text().strip()
    return hexagon(60, 60, 52, f'fill="{INSIDE}"') + cells + lettering + border(1.6)

def favicon():
    """Seven large bins without text, with a heavier orange line for small sizes."""
    colors = {(1, -1): ORANGE, (0, -1): "#8f8b85", (1, 0): ORANGE, (0, 0): MID, (-1, 0): "#8f8b85", (0, 1): MID, (-1, 1): "#6a6761"}
    cells = "".join(hexagon(60 + math.sqrt(3) * 16 * (q + s / 2), 60 + 24 * s, 14.4, f'fill="{c}"') for (q, s), c in colors.items())
    return hexagon(60, 60, 53, f'fill="{INSIDE}"') + cells + border(3.2)

def write(name, box, body):
    Path(f"{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" role="img" aria-label="ggrust">{body}</svg>\n')

# the sticker carries its own dark interior, so light and dark pages get the same file
for name in ("ggrust-logo", "ggrust-logo-light", "ggrust-logo-dark"):
    write(name, "2 2 116 116", sticker())
write("ggrust-favicon", "2 2 116 116", favicon())

sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800"><rect width="800" height="400" fill="#f7f5f0"/><rect y="400" width="800" height="400" fill="#161513"/>'
for y in (0, 400):
    for index, (name, x, top, size) in enumerate((("ggrust-logo", 40, 40, 320), ("ggrust-logo", 400, 90, 160), ("ggrust-logo", 600, 114, 112),
                                                   ("ggrust-favicon", 430, 290, 64), ("ggrust-favicon", 550, 306, 32), ("ggrust-favicon", 640, 314, 16))):
        svg = Path(f"{name}.svg").read_text()
        sheet += svg.replace("<svg ", f'<svg x="{x}" y="{y + top}" width="{size}" height="{size}" ', 1)
Path("preview.svg").write_text(sheet + "</svg>\n")
