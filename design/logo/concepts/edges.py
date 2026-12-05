import math
LIGHT,DARK="#f7f5f0","#161513"
def pts(x,y,r): return " ".join(f"{x+r*math.cos(math.radians(a)):.2f},{y+r*math.sin(math.radians(a)):.2f}" for a in range(-90,270,60))
def mark(name,uid,ink,blue,red):
    """The off-centre honeycomb (peak toward the upper right), clipped to the frame."""
    cells=""
    for q in range(-9,10):
        for s in range(-9,10):
            x,y=60+math.sqrt(3)*10*(q+s/2),60+15*s
            if math.hypot(x-60,y-60)>67: continue
            t=math.hypot(x-75,y-43)
            color,level=(red,1-t/80) if t<22 else ((blue,1.2-t/62) if t<46 else (ink,max(0.62-t/160,0.12)))
            cells+=f'<polygon points="{pts(x,y,8.9)}" fill="{color}" fill-opacity="{min(max(level,0.12),1):.2f}"/>'
    inner=47.2; border=""
    if name=="j1-orange-frame": border=ring(red)
    elif name=="j2-zoned-frame":
        # each side takes the color of the density zone it touches
        corners=[(60+54*math.cos(math.radians(a)),60+54*math.sin(math.radians(a))) for a in range(-90,270,60)]
        sides=(red,blue,blue,ink,ink,blue)
        border="".join(f'<path d="M{x1:.2f} {y1:.2f}L{x2:.2f} {y2:.2f}" stroke="{c}" stroke-width="8" stroke-linecap="round"/>'
                       for (x1,y1),(x2,y2),c in zip(corners,corners[1:]+corners[:1],sides))
    elif name=="j3-gradient-frame":
        border=(f'<linearGradient id="{uid}g" gradientUnits="userSpaceOnUse" x1="98" y1="22" x2="22" y2="98">'
                f'<stop offset="0" stop-color="{red}"/><stop offset="0.5" stop-color="{blue}"/><stop offset="1" stop-color="{ink}"/></linearGradient>'
                +ring(f"url(#{uid}g)"))
    else: inner=57   # j4: no frame, the cells themselves make the hexagon
    return f'<defs><clipPath id="{uid}"><polygon points="{pts(60,60,inner)}"/></clipPath></defs><g clip-path="url(#{uid})">{cells}</g>{border}'
def ring(color): return f'<polygon points="{pts(60,60,54)}" fill="none" stroke="{color}" stroke-width="8" stroke-linejoin="round"/>'
def word(ink):
    g=lambda x:f"M{x+34} 45H{x+20}Q{x} 45 {x} 63Q{x} 81 {x+20} 81H{x+34}M{x+34} 40V94Q{x+34} 108 {x+18} 108H{x+5}"
    d=(g(6)+g(59)+"M112 90V40M112 62Q113 45 136 45"+"M149 40V70Q149 85 166 85Q183 85 183 70M183 40V90"
       +"M228 48Q221 45 211 45Q196 45 196 55Q196 64 211 65Q228 66 228 75Q228 85 211 85Q200 85 193 81"+"M247 24V72Q247 85 262 85M236 45H264")
    return f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="11" stroke-linejoin="round"/>'
names=["j1-orange-frame","j2-zoned-frame","j3-gradient-frame","j4-frameless"]
s=f'<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="1500"><rect width="1500" height="1500" fill="{LIGHT}"/>'
for i,n in enumerate(names):
    y=i*300
    for suffix,x,(ink,blue,red,bg) in (("",0,("#1c1b19","#2485f1","#e4572e",LIGHT)),("-dark",750,("#f7f5f0","#3e95fe","#f26b43",DARK))):
        m=mark(n,n+suffix,ink,blue,red); open(f"{n}{suffix}.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">{m}</svg>')
        s+=f'<rect x="{x}" y="{y}" width="750" height="300" fill="{bg}"/><svg x="{x+60}" y="{y+45}" width="210" height="210" viewBox="0 0 120 120">{m}</svg><g transform="translate({x+300} {y+40}) scale(1.35)">{word(ink)}</g>'
        for j,z in enumerate((48,32,16)): s+=f'<svg x="{x+310+j*75}" y="{y+222}" width="{z}" height="{z}" viewBox="0 0 120 120">{m.replace(n+suffix,n+suffix+str(z))}</svg>'
    s+=f'<text x="18" y="{y+34}" font-family="Helvetica" font-size="24" fill="#1c1b19">{n}</text>'
open("edges.svg","w").write(s+"</svg>")
