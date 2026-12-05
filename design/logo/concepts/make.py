import math
def hexagon(cx,cy,r,fill,opacity=1,stroke=None,width=0):
    pts=" ".join(f"{cx+r*math.cos(math.radians(a)):.2f},{cy+r*math.sin(math.radians(a)):.2f}" for a in range(-90,270,60))
    extra=f' stroke="{stroke}" stroke-width="{width}" stroke-linejoin="round"' if stroke else ""
    return f'<polygon points="{pts}" fill="{fill}" fill-opacity="{opacity}"{extra}/>'
def bins(r,rings,levels,color,gap=1.6):
    """Pointy-top hex bins around the centre; levels(q, s) gives each bin's opacity."""
    out=""
    for q in range(-rings,rings+1):
        for s in range(-rings,rings+1):
            if abs(q+s)>rings: continue
            x=60+math.sqrt(3)*r*(q+s/2); y=60+1.5*r*s
            out+=hexagon(round(x,2),round(y,2),r-gap/2,color,levels(q,s))
    return out
def mark(name,rust,ink,bg):
    ring=lambda q,s: max(abs(q),abs(s),abs(q+s))
    if name=="g1-clean-bins":   # the current sticker, fewer and larger bins, no text inside
        return hexagon(60,60,54,"none",1,rust,8)+bins(11.6,2,lambda q,s:(1,0.62,0.28)[ring(q,s)],rust,2.4)
    if name=="g2-solid":        # filled rust hex, density in the background colour
        return hexagon(60,60,56,rust,1,rust,6)+bins(11.6,2,lambda q,s:(1,0.6,0.28)[ring(q,s)],bg,2.4)
    if name=="g3-flower":       # seven bins make the hexagon itself
        shade={(0,0):1,(1,0):0.82,(1,-1):1,(0,-1):0.6,(-1,0):0.42,(-1,1):0.24,(0,1):0.6}
        return bins(21,1,lambda q,s:shade[(q,s)],rust,3.5)
    if name=="g4-fit":          # hex frame, bold scatter and fit
        return (hexagon(60,60,54,"none",1,rust,9)+f'<path d="M35 78L85 43" stroke="{rust}" stroke-width="8" stroke-linecap="round"/>'
                +"".join(f'<circle cx="{x}" cy="{y}" r="7" fill="{ink}"/>' for x,y in ((43,54),(58,77),(68,38),(82,64))))
    # g5-bars: plain bars, sibling of the ggtui mark
    return hexagon(60,60,56,rust,1,rust,6)+"".join(f'<rect x="{x}" y="{84-h}" width="13" height="{h}" rx="2.5" fill="{bg}"/>' for x,h in ((34,22),(53.5,35),(73,50)))
def word(ink):
    g=lambda x:f"M{x+34} 45H{x+20}Q{x} 45 {x} 63Q{x} 81 {x+20} 81H{x+34}M{x+34} 40V94Q{x+34} 108 {x+18} 108H{x+5}"
    d=(g(6)+g(59)+"M112 90V40M112 62Q113 45 136 45"+"M149 40V70Q149 85 166 85Q183 85 183 70M183 40V90"
       +"M228 48Q221 45 211 45Q196 45 196 55Q196 64 211 65Q228 66 228 75Q228 85 211 85Q200 85 193 81"+"M247 24V72Q247 85 262 85M236 45H264")
    return f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="11" stroke-linejoin="round"/>'
names=["g1-clean-bins","g2-solid","g3-flower","g4-fit","g5-bars"]
LIGHT,DARK="#f7f5f0","#161513"
s=f'<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="1500" font-family="Helvetica"><rect width="1500" height="1500" fill="{LIGHT}"/>'
for i,n in enumerate(names):
    y=i*300
    for suffix,x,(rust,ink,bg) in (("",0,("#b7410e","#1d2127",LIGHT)),("-dark",750,("#e0662e","#e7e9ec",DARK))):
        m=mark(n,rust,ink,bg); open(f"{n}{suffix}.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">{m}</svg>')
        s+=f'<rect x="{x}" y="{y}" width="750" height="300" fill="{bg}"/><svg x="{x+60}" y="{y+45}" width="210" height="210" viewBox="0 0 120 120">{m}</svg><g transform="translate({x+300} {y+40}) scale(1.35)">{word(ink)}</g>'
        for j,z in enumerate((48,32,16)): s+=f'<svg x="{x+310+j*75}" y="{y+222}" width="{z}" height="{z}" viewBox="0 0 120 120">{m}</svg>'
    s+=f'<text x="18" y="{y+34}" font-size="24" fill="#1c1b19">{n}</text>'
open("sheet.svg","w").write(s+"</svg>")
