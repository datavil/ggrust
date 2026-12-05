import math, random
LIGHT,DARK="#f7f5f0","#161513"
def pts(x,y,r): return " ".join(f"{x+r*math.cos(math.radians(a)):.2f},{y+r*math.sin(math.radians(a)):.2f}" for a in range(-90,270,60))
def fade(t,reach=62): return max(1-t/reach,0.14)
def fill(name,x,y,ink,blue,red):
    """Colour and opacity of the bin centred at x, y."""
    t=math.hypot(x-75,y-43)                       # distance from the upper-right peak
    u=math.hypot(x-45,y-77)                       # distance from the lower-left peak
    zone=(red,max(1-t/80,0)) if t<22 else ((blue,1.2-t/62) if t<46 else (ink,max(0.62-t/160,0.12)))
    if name=="k1-three-zone": return zone
    if name=="k2-bold-zones": return (red,1) if t<22 else ((blue,1) if t<46 else (ink,1))
    if name=="k3-blue-fade":  return blue,fade(t)
    if name=="k4-ink-fade":   return (red,1) if t<12 else (ink,fade(t,66))
    if name=="k5-two-peaks":  return (red,fade(t,44)) if t<u else (blue,fade(u,44))
    band=(x-y)                                    # k6: diagonal bands rising to the upper right
    return (red,0.95) if band>20 else ((blue,0.9) if band>-14 else (ink,0.85))
def mark(name,uid,ink,blue,red):
    cells=""
    for q in range(-9,10):
        for s in range(-9,10):
            x,y=60+math.sqrt(3)*10*(q+s/2),60+15*s
            if math.hypot(x-60,y-60)>57.2: continue
            color,level=fill(name,x,y,ink,blue,red)
            cells+=f'<polygon points="{pts(x,y,8.9)}" fill="{color}" fill-opacity="{min(max(level,0.12),1):.2f}"/>'
    return (f'<defs><clipPath id="{uid}"><polygon points="{pts(60,60,47.2)}"/></clipPath></defs><g clip-path="url(#{uid})">{cells}</g>'
            f'<polygon points="{pts(60,60,54)}" fill="none" stroke="{red}" stroke-width="8" stroke-linejoin="round"/>')
names=["k1-three-zone","k2-bold-zones","k3-blue-fade","k4-ink-fade","k5-two-peaks","k6-bands"]
s=f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="1200" font-family="Helvetica"><rect width="1200" height="1200" fill="{LIGHT}"/>'
for i,n in enumerate(names):
    y=(i//2)*400
    for side,(suffix,(ink,blue,red,bg)) in enumerate((("",("#1c1b19","#2485f1","#e4572e",LIGHT)),("-dark",("#f7f5f0","#3e95fe","#f26b43",DARK)))):
        m=mark(n,n+suffix,ink,blue,red); open(f"{n}{suffix}.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">{m}</svg>')
        x=(i%2)*600+side*300
        s+=f'<rect x="{x}" y="{y}" width="300" height="400" fill="{bg}"/><svg x="{x+40}" y="{y+55}" width="220" height="220" viewBox="0 0 120 120">{m}</svg>'
        for j,z in enumerate((48,32,16)): s+=f'<svg x="{x+75+j*68}" y="{y+305}" width="{z}" height="{z}" viewBox="0 0 120 120">{m.replace(n+suffix,n+suffix+str(z))}</svg>'
    s+=f'<text x="{(i%2)*600+14}" y="{y+32}" font-size="22" fill="#1c1b19">{n}</text>'
s+='<path d="M600 0V1200M0 400H1200M0 800H1200" stroke="#9a968e" stroke-width="3"/>'
open("inside.svg","w").write(s+"</svg>")
