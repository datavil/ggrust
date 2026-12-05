exec(open("calm.py").read().split("full = (")[0])
COLORS = ("#7d7973", O1, "#6a6761", O2, O1, "#55524d", "#6a6761", O2, O3)
LIGHTER = ("#8a867f", O1, "#76726c", O2, O1, "#625f59", "#76726c", O2, O3)

def build(uid, border, inside, colors=COLORS, line=None):
    body = (f'<defs><clipPath id="{uid}">{hexagon(60, 60, 47.2, "")}</clipPath></defs>' + hexagon(60, 60, 52, f'fill="{inside}"')
            + pyramid(colors) + TEXT + hexagon(60, 60, 54, f'fill="none" stroke="{border}" stroke-width="8" stroke-linejoin="round"'))
    if line:
        body += hexagon(60, 60, 49.2, f'fill="none" stroke="{line}" stroke-width="1.6" stroke-linejoin="round"')
    return body

variants = {
 "u1-ink-border": ("#161513", "#34322f"),
 "u2-pure-black": ("#000000", "#34322f"),
 "u3-black-more-contrast": ("#0c0c0b", "#43403c", LIGHTER),
 "u4-black-orange-line": ("#161513", "#34322f", COLORS, O1),
}
sheet = '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="1000" font-family="Helvetica"><rect width="1600" height="500" fill="#f7f5f0"/><rect y="500" width="1600" height="500" fill="#161513"/>'
for i, (name, args) in enumerate(variants.items()):
    open(f"{name}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="2 2 116 116" role="img" aria-label="ggrust">{build(name, *args)}</svg>')
    for row, ink in ((0, "#1c1b19"), (500, "#f7f5f0")):
        x = i * 400
        sheet += f'<svg x="{x+55}" y="{row+60}" width="290" height="290" viewBox="2 2 116 116">{build(name+str(row), *args)}</svg>'
        for j, z in enumerate((96, 64)):
            sheet += f'<svg x="{x+(95,245)[j]}" y="{row+420-z//2}" width="{z}" height="{z}" viewBox="2 2 116 116">{build(name+str(row)+str(z), *args)}</svg>'
        sheet += f'<text x="{x+25}" y="{row+38}" font-size="22" fill="{ink}">{name}</text>'
open("border.svg", "w").write(sheet + "</svg>")
