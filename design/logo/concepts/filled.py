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
def filled(rust,r,gap,turn,levels,focus=(60,60),inner=47.2):
    """A honeycomb that runs past the frame and is clipped, so no space is left empty."""
    pts=" ".join(f"{60+inner*math.cos(math.radians(a)):.2f},{60+inner*math.sin(math.radians(a)):.2f}" for a in range(-90,270,60))
    cid=f"c{int(r*10)}{turn}{int(focus[0])}"; cells=""
    for q in range(-9,10):
        for s in range(-9,10):
            if turn==0:  x,y=math.sqrt(3)*r*(q+s/2),1.5*r*s
            else:        x,y=1.5*r*q,math.sqrt(3)*r*(s+q/2)
            x+=60; y+=60
            if math.hypot(x-60,y-60)>inner+r: continue
            level=levels(math.hypot(x-focus[0],y-focus[1]))
            pts6=" ".join(f"{x+(r-gap/2)*math.cos(math.radians(a)):.2f},{y+(r-gap/2)*math.sin(math.radians(a)):.2f}" for a in range(-90+turn,270+turn,60))
            cells+=f'<polygon points="{pts6}" fill="{rust}" fill-opacity="{level:.2f}"/>'
    return hexagon(60,60,54,"none",1,rust,8)+f'<defs><clipPath id="{cid}"><polygon points="{pts}"/></clipPath></defs><g clip-path="url(#{cid})">{cells}</g>'
def step(a,b,c,d):
    return lambda t: a if t<8 else (b if t<24 else (c if t<38 else d))
def mark(name,rust,ink,bg):
    if name=="h1-filled":       return filled(rust,11.6,2.4,0,step(1,0.64,0.34,0.18))
    if name=="h2-filled-fine":  return filled(rust,8.2,1.8,0,lambda t:max(1-t/52,0.14))
    if name=="h3-turned":       return filled(rust,11.6,2.4,30,step(1,0.64,0.34,0.18))
    return filled(rust,10,2.2,0,lambda t:max(1-t/62,0.14),focus=(75,43))   # h4: density off centre, like real data
def word(ink):
    g=lambda x:f"M{x+34} 45H{x+20}Q{x} 45 {x} 63Q{x} 81 {x+20} 81H{x+34}M{x+34} 40V94Q{x+34} 108 {x+18} 108H{x+5}"
    d=(g(6)+g(59)+"M112 90V40M112 62Q113 45 136 45"+"M149 40V70Q149 85 166 85Q183 85 183 70M183 40V90"
       +"M228 48Q221 45 211 45Q196 45 196 55Q196 64 211 65Q228 66 228 75Q228 85 211 85Q200 85 193 81"+"M247 24V72Q247 85 262 85M236 45H264")
    return f'<path d="{d}" fill="none" stroke="{ink}" stroke-width="11" stroke-linejoin="round"/>'
names=["h1-filled","h2-filled-fine","h3-turned","h4-offcenter"]
LIGHT,DARK="#f7f5f0","#161513"
s=f'<svg xmlns="http://www.w3.org/2000/svg" width="1500" height="1500" font-family="Helvetica"><rect width="1500" height="1500" fill="{LIGHT}"/>'
for i,n in enumerate(names):
    y=i*300
    for suffix,x,(rust,ink,bg) in (("",0,("#b7410e","#1d2127",LIGHT)),("-dark",750,("#e0662e","#e7e9ec",DARK))):
        m=mark(n,rust,ink,bg).replace('id="c',f'id="{n}{suffix}').replace('url(#c',f'url(#{n}{suffix}'); open(f"{n}{suffix}.svg","w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">{m}</svg>')
        s+=f'<rect x="{x}" y="{y}" width="750" height="300" fill="{bg}"/><svg x="{x+60}" y="{y+45}" width="210" height="210" viewBox="0 0 120 120">{m}</svg><g transform="translate({x+300} {y+40}) scale(1.35)">{word(ink)}</g>'
        for j,z in enumerate((48,32,16)): s+=f'<svg x="{x+310+j*75}" y="{y+222}" width="{z}" height="{z}" viewBox="0 0 120 120">{m}</svg>'
    s+=f'<text x="18" y="{y+34}" font-size="24" fill="#1c1b19">{n}</text>'
open("filled.svg","w").write(s+"</svg>")
