import math
from pathlib import Path
# the mark carries its own dark interior, so it looks the same on light and dark pages
PAPER, DARK, BLUE, ORANGE = "#f7f5f0", "#161513", "#3e95fe", "#f26b43"

def points(x, y, radius):
    return " ".join(f"{x+radius*math.cos(math.radians(a)):.2f},{y+radius*math.sin(math.radians(a)):.2f}" for a in range(-90, 270, 60))

def hexagon(x, y, radius, attributes):
    return f'<polygon points="{points(x, y, radius)}" {attributes}/>'

def frame(width):
    return hexagon(60, 60, 54, f'fill="none" stroke="{ORANGE}" stroke-width="{width}" stroke-linejoin="round"')

def sticker():
    """The logo: hexbins in the upper part, the name below.

    lettering.svgfrag is "ggrust" in Space Grotesk Bold (wght 700, tracking -0.03em),
    the datavil.org wordmark family, converted to paths.
    """
    cells = ""
    for q in range(-9, 10):
        for s in range(-9, 10):
            x, y = 60 + math.sqrt(3) * 10 * (q + s / 2), 60 + 15 * s
            if math.hypot(x - 60, y - 60) > 57.2 or y > 62:
                continue
            distance = math.hypot(x - 72, y - 34)
            if distance < 22:   color, level = ORANGE, 1 - distance / 80
            elif distance < 46: color, level = BLUE, 1.2 - distance / 62
            else:               color, level = PAPER, max(0.62 - distance / 160, 0.12)
            cells += hexagon(x, y, 8.9, f'fill="{color}" fill-opacity="{min(max(level, 0.12), 1):.2f}"')
    lettering = Path("lettering.svgfrag").read_text().strip()
    return (f'<defs><clipPath id="ggrust-inner">{hexagon(60, 60, 47.2, "")}</clipPath></defs>'
            + hexagon(60, 60, 52, f'fill="{DARK}"') + f'<g clip-path="url(#ggrust-inner)">{cells}</g>' + lettering + frame(8))

def favicon():
    """Seven large bins in solid colours, legible at 16px."""
    colors = {(1, -1): ORANGE, (0, -1): ORANGE, (1, 0): ORANGE, (0, 0): BLUE, (-1, 0): BLUE, (0, 1): BLUE, (-1, 1): "#8a8884"}
    cells = "".join(hexagon(60 + math.sqrt(3) * 17 * (q + s / 2), 60 + 25.5 * s, 15.3, f'fill="{c}"') for (q, s), c in colors.items())
    return hexagon(60, 60, 53, f'fill="{DARK}"') + cells + frame(9)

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
        svg = Path(f"{name}.svg").read_text().replace("ggrust-inner", f"clip-{y}-{index}")
        sheet += svg.replace("<svg ", f'<svg x="{x}" y="{y + top}" width="{size}" height="{size}" ', 1)
Path("preview.svg").write_text(sheet + "</svg>\n")
