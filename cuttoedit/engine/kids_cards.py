"""Kids Pop slates: one scene -> HTML that is moved only by --t, the seconds since it began. Any frame can be drawn on its own."""
import json,os,re,html
from pathlib import Path
HERE=str(Path(__file__).resolve().parents[1]/'templates'/'kids-pop')
HOME=Path(HERE).as_uri()[7:]  # ready to follow file://, also with spaces and on Windows
C=dict(orange='#F5893B',red='#EE3A5E',blue='#7C97DB',green='#66BE4B',cyan='#19AEE8',purple='#83409F',yellow='#FFC61A',navy='#2F2A78',grey='#7F93AB',white='#FFFFFF')
BG=dict(sky=('#CBEBFA','#A9DDF6','#FFE07A'),mint=('#CDF0DF','#9FE3C3','#BFE8FA'),peach=('#FFDCC7','#FFBF9C','#FFD3DC'),lilac=('#E6D9F7','#D2BDF0','#FFD3DC'),butter=('#FFEBA8','#FFD766','#FFC1A1'),pink=('#FFD3DC','#FFB5C4','#CBEBFA'),lime=('#E9F3C9','#CFE28F','#FFE07A'),sun=('#FFE07A','#FFC94F','#FFB9C6'))
PALE={'hands_washing','milk_drop','tooth','steel','bag','bottle','bottle_empty','tub','book','hospital','doctor','doctor_2','steriliser','mask_n95','calendar','sanitizer','bullseye_card','plain_card','window_day','curtains','baby_on_back','baby_tummy','baby_side','baby_swaddled','baby_massage','eye_vessels','eye_doctor','eye_drops','ventilator','monitor_low','ambulance','nappy_dry','nappy_blood','vest','cotton','nappy','body_wash','ac'}
plate=lambda k,bg=None:'#FFE9A8' if bg=='sky' and k in PALE else '#D3EFFC' if k in PALE else 'white'
RINGS=[('red','yellow','cyan'),('purple','cyan','yellow'),('orange','yellow','red'),('green','yellow','cyan')]
ART=json.load(open(HERE+'/art/index.json',encoding='utf-8'))
W,H,V=1920,1080,False
col=lambda c:C.get(c,c)
esc=lambda s:html.escape(str(s))
def letters(t):
    o=[]
    for ch in str(t):
        n=ord(ch);mark=0x900<=n<=0x903 or 0x93A<=n<=0x94F and n not in(0x93D,) or 0x951<=n<=0x957 or 0x962<=n<=0x963 or n in(0x200c,0x200d)
        if o and (mark or o[-1][-1] in '\u094d\u200d' and 0x904<=n<=0x939):o[-1]+=ch
        else:o.append(ch)
    return o
def css():
    return ("<style>@font-face{font-family:KidsPop;src:url('file://%s/fonts/Fredoka-Bold.ttf')}@font-face{font-family:KidsPopHi;src:url('file://%s/fonts/Baloo2-Devanagari-Bold.ttf')}"
 ".card:has(.kp){background:transparent}.card:has(.kp)>.abs:nth-child(-n+2){display:none}"
 ".kp,.kp *{box-sizing:border-box}.kp{position:absolute;inset:0;overflow:hidden;font:700 60px/1 KidsPop,KidsPopHi,Fredoka,sans-serif;color:#2F2A78}.kp div,.kp svg{position:absolute}.kp .full{inset:0}"
 ".kp .pop{--e:max(0,var(--t) - var(--d));scale:calc(1 - exp(-9*(var(--e)))*cos(15*(var(--e))))}"
 ".kp .bob{translate:0 calc(sin(var(--t)*2.4 + var(--d))*12px)}"
 ".kp .a{--f:mod(round(down,var(--t)*12,1),24);background-repeat:no-repeat;background-size:600%% 400%%;background-position:calc(mod(var(--f),6)*20%%) calc(round(down,(var(--f))/6,1)*33.3334%%);transform-origin:50%% 100%%}"
 ".kp .T{left:0;right:0;text-align:center;white-space:nowrap}.kp .T>div{left:0;right:0;top:0}.kp .T i{display:inline-block;font-style:normal;white-space:pre}.kp .o{color:#fff;-webkit-text-stroke:.2em #fff;text-shadow:0 .09em 0 rgba(47,42,120,.16)}"
 ".kp .g{border-radius:9em;padding:.4em .66em;color:#fff;white-space:nowrap;box-shadow:0 .12em 0 rgba(47,42,120,.16)}</style>")%(HOME,HOME)
class Card:
    def __init__(s,sc,t0,t1,cue,i): s.sc,s.t0,s.D,s.cue,s.i,s.h,s.fx=sc,t0,t1-t0,cue,i,[],[]
    def at(s,k,dflt): v=k if not isinstance(k,str) or k[:1] in '@~' else None; return round(max(.12,s.cue(v,s.t0)-s.t0),3) if v is not None else dflt
    def snd(s,t,typ,vol): s.fx.append(dict(t=round(s.t0+t,3),type=typ,vol=vol))
    def add(s,x): s.h.append(x)
    def fit(s,t,size,w): return int(min(size,w/(max(1,len(t))*.57)))
    def text(s,t,x,y,size,c='navy',d=.25,w=None,snd=True,ol=True):
        """one line, centred on x,y; letters spring in"""
        w=w or W*.9;size=s.fit(letters(t),size,w);cs=c if isinstance(c,list) else [c]
        L=''.join(f'<i class=pop style="--d:{d+i*.028:.2f};color:{col(cs[i%len(cs)])}">{esc(ch)}</i>' for i,ch in enumerate(letters(t)))
        O='<div class=o>'+''.join(f'<i class=pop style="--d:{d+i*.028:.2f}">{esc(ch)}</i>' for i,ch in enumerate(letters(t)))+'</div>' if ol else ''
        s.add(f'<div class=T style="font-size:{size}px;left:{x-W}px;width:{2*W}px;right:auto;top:{y-size*.5:.0f}px">{O}<div>{L}</div></div>')
        if snd: s.snd(d,'pop',.09)
    def tag(s,t,x,y,size,c,d,r=0,w=None):
        size=s.fit(letters(t),size,(w or W*.9)-size*1.3)
        s.add(f'<div class="pop g" style="--d:{d};font-size:{size}px;left:{x}px;top:{y}px;background:{col(c)};transform:translate(-50%,-50%) rotate({r}deg);transform-origin:0 0">{esc(t)}</div>')
    def art(s,k,x,y,h=None,w=None,d=.2,bob=False,snd='pop',r=0):
        """character standing at x, feet at y, fitted inside w x h"""
        if k not in ART: raise SystemExit(f'No art called "{k}". Choose from: {", ".join(sorted(ART))}')
        a,b=ART[k];f=min((h or 1e9)/b,(w or 1e9)/a);a,b=a*f,b*f
        s.add(f'<div class="{"bob" if bob else ""}" style="--d:{x%7};left:{x-a/2:.0f}px;top:{y-b:.0f}px;width:{a:.0f}px;height:{b:.0f}px;transform:rotate({r}deg)"><div class="a pop full" style="--d:{d};background-image:url(\'file://{HOME}/art/{k}.svg\')"></div></div>')
        if snd: s.snd(d,snd,.1)
    def disc(s,x,y,r,c,d=None,ring=None):
        s.add(f'<div {"class=pop " if d is not None else ""}style="--d:{d or 0};left:{x-r}px;top:{y-r}px;width:{2*r}px;height:{2*r}px;border-radius:50%;background:{col(c)};box-shadow:0 10px 0 rgba(47,42,120,.13){f",inset 0 0 0 {ring[0]}px {col(ring[1])}" if ring else ""}"></div>')
    def burst(s,x,y,d,r=260,c='yellow'):
        p=f'clamp(0,(var(--t) - {d})/.5,1)';n=12
        s.add(''.join(f'<div style="left:{x-6}px;top:{y-40}px;width:12px;height:80px;border-radius:9px;background:{col(c)};transform-origin:50% 40px;opacity:calc(sign({p})*(1 - {p}));transform:rotate({k*360/n}deg) translateY(calc({-r*.6:.0f}px - {r*.5:.0f}px*{p})) scale(1,calc(1.05 - {p}))"></div>' for k in range(n)))
    def bg(s,rays=False):
        a,b,c=BG.get(s.sc.get('bg'),BG[list(BG)[s.i%7]]);s.base=a;o=[f'<div class=full style="background:{a}"></div>']
        blob='M0-200C130-215 235-120 215 5C200 120 120 205-5 198C-130 192-225 105-212-15C-200-125-115-190 0-200Z'
        for X,Y,S,cc,q in((0,H,2.1,b,1),(W,0,1.9,c,-1)): o.append(f'<svg style="left:{X-700}px;top:{Y-700}px;overflow:visible;transform:rotate(calc(sin(var(--t)*.6)*{8*q}deg))" width=1400 height=1400 viewBox="-700 -700 1400 1400"><path d="{blob}" fill="{cc}" transform="scale({S})"/></svg>')
        if rays:
            R=int((W*W+H*H)**.5);o.append(f'<div style="left:{W//2-R}px;top:{H//2-R}px;width:{2*R}px;height:{2*R}px;border-radius:50%;background:repeating-conic-gradient(rgba(255,255,255,.3) 0 12.857deg,transparent 0 25.714deg);transform:rotate(calc(var(--t)*7deg))"></div>')
        K=['red','cyan','yellow','green','purple','orange']
        for i in range(14):
            X,Y=(i*397+90)%W,(i*283+70)%H;k=K[i%6];sh=[f'border-radius:50%;background:{C[k]};width:16px;height:16px',f'border-radius:50%;border:5px solid {C[k]};width:22px;height:22px',f'border-radius:9px;background:{C[k]};width:30px;height:8px'][i%3]
            o.append(f'<div style="left:{X}px;top:{Y}px;opacity:.55;{sh};transform:translate(calc(var(--t)*{9*(1 if i%2 else -1)}px),calc(sin(var(--t)*1.1 + {i})*14px)) rotate(calc(var(--t)*{28*(1 if i%2 else -1)}deg + {i*40}deg))"></div>')
        s.h=o+s.h
    def html(s,inU,outU,logo):
        R=int((W*W+H*H)**.5/2)+20;D=s.D;x,y=W/2,H/2
        sm=lambda q:f'({q})*({q})*(3 - 2*({q}))'
        def rad(j):
            i=f'clamp(0,var(--t)/.35 - {j*.13:.2f},1)';e=f'clamp(0,(var(--t) - {D-.3:.3f})/.26 - {(3-j)*.09:.2f},1)';return f'calc({R}px*{sm(i)}*(1 - {sm(e)}))'
        u=''
        if inU!='transparent':u+=f'<div class=full style="background:{inU};opacity:clamp(0,({D/2:.3f} - var(--t))*999,1)"></div>'
        if outU!='transparent':u+=f'<div class=full style="background:{outU};opacity:clamp(0,(var(--t) - {D/2:.3f})*999,1)"></div>'
        rg=''.join(f'<div class=full style="background:{C[c]};clip-path:circle({rad(j)} at 50% 50%)"></div>' for j,c in enumerate(RINGS[s.i%4]))
        gate=f'opacity:calc(1 - clamp(0,(var(--t) - .52)*99,1)*clamp(0,({D-.32:.3f} - var(--t))*99,1))' if s.sc['type']=='speaker' else ''
        lg=f'<img src="file://{logo}" style="position:absolute;left:{50 if V else 60}px;top:{60 if V else 44}px;width:{230 if V else 250}px">' if logo and s.sc.get('logo',not(V and s.sc['type']=='speaker')) else ''
        return css()+f'<div class=kp><div class=full style="{gate}">{u}{rg}</div><div class=full style="clip-path:circle({rad(3)} at 50% 50%)">{"".join(s.h)}{lg}</div></div>'
# ---------------------------------------------------------------- slates
def lines(c,ls,x,y,size,cols,cues,w,gap=1.12):
    n=len(ls)
    for i,t in enumerate(ls): c.text(t,x,y+(i-(n-1)/2)*size*gap,size,cols[i%len(cols)],cues[i] if i<len(cues) else cues[-1]+.25*(i-len(cues)+1),w)
def cues(c,key,n,a=.3,b=.4):
    v=c.sc.get(key) or [];v=v if isinstance(v,list) else [v];return [c.at(v[i],a+b*i) if i<len(v) else a+b*i for i in range(n)]
def heading(c,y=None,size=None):
    t=c.sc.get('title')
    if t: ls=t if isinstance(t,list) else [t];lines(c,ls,W/2,(y or (330 if V else 165))+(0 if V else 0),size or (150 if V else 140),['navy','red'],cues(c,'title_at',len(ls),.25,.3),W*(.9 if V else .62))
def hero(c):
    s=c.sc;c.bg(s.get('rays'));t=s['title'] if isinstance(s['title'],list) else [s['title']];q=cues(c,'title_at',len(t));X=W/2 if V else W*.31;Y=H*.3 if V else H*.5
    if s.get('tag'): c.tag(s['tag'],X,Y-(len(t)*.56+.42)*(180 if V else 190),58,s.get('tag_color','red'),c.at(s.get('tag_at'),.15),-3)
    lines(c,t,X,Y,(180 if V else 190)*s.get('title_scale',1),['navy','red'],q,W*.88 if V else W*.52)
    a=c.at(s.get('art_at'),.12);px,py=(W/2,H*.86) if V else (W*.755,H*.9);c.art(s['art'],px,py,H*.42 if V else H*.7,W*.8 if V else W*.4,a,snd='pop')
    for i,k in enumerate(s.get('extras',[])[:4]): ex=[(.17,.55),(.83,.55),(.15,.76),(.85,.76)][i] if V else [(.57,.36),(.94,.4),(.56,.9),(.95,.86)][i];c.art(k,W*ex[0],H*ex[1],210,200,a+.35+.18*i,True)
    if s.get('badge'): c.tag(s['badge'],X,Y+(len(t)*.56+.68)*(180 if V else 190),80,s.get('badge_color','red'),c.at(s.get('badge_at'),1.2),-3);c.burst(px,py-H*.2,c.at(s.get('badge_at'),1.2),380);c.snd(c.at(s.get('badge_at'),1.2),'shimmer',.2)
def choice(c):
    s=c.sc;c.bg();heading(c);it=s['items'][:2];pos=[(W/2,H*.36),(W/2,H*.76)] if V else [(W*.26,H*.55),(W*.74,H*.55)];R=290 if V else 255;k=['orange','cyan'];big=not s.get('title')
    for i,o in enumerate(it):
        d=c.at(o.get('at'),.4+.8*i);x,y=pos[i];y=y+(40 if V and not big else 0);c.disc(x,y,R,plate(o['art'],s.get('bg')),d);c.art(o['art'],x,y+R*.74,R*1.68,R*1.5,d+.06);c.tag(o['label'],x,y+R+62,74,o.get('color',k[i]),d+.12,w=W*.8 if V else W*.42)
        if s.get('numbers',True): c.disc(x-R*.8,y-R*.75,54,o.get('color',k[i]),d);c.text(str(i+1),x-R*.8,y-R*.75,64,'white',d,snd=False,ol=False)
    j=s.get('joiner','or');d=c.at(s.get('joiner_at'),1.0);y=(pos[0][1]+pos[1][1])/2+(40 if V and not big else 0)+(30 if V else 0);x=W*.86 if V else W/2;c.disc(x,y,88,'yellow',d);c.text(j,x,y-4,72,'navy',d,snd=False,ol=False);c.snd(d,'pop',.08)
def items(c):
    s=c.sc;c.bg();heading(c);it=s['items'][:4 if V else 8];n=len(it);K=['purple','cyan','orange','green','red','purple','cyan','orange'];mk={'yes':'tick','no':'cross'};two=not V and n>4;top=(n+1)//2;LW=W*.54 if V else W/(top if two else n)*.94;LS=70 if V else 60;LS=min(c.fit(letters(o['label']),LS,LW-LS*1.3) for o in it)
    for i,o in enumerate(it):
        d=c.at(o.get('at'),.5+.55*i);cl=o.get('color',K[i])
        if V:
            top,ht=H*.27,H*.68/n;y=top+ht*(i+.5);r=min(ht*.42,190);x=W*.27;c.disc(x,y,r,plate(o['art'],s.get('bg')),d);c.art(o['art'],x,y+r*.76,r*1.5,r*1.55,d+.05);c.tag(o['label'],W*.7,y,LS,cl,d+.12,w=W*.54)
            if o.get('mark'): c.art(mk[o['mark']],x+r*.8,y+r*.95,r*.75,None,d+.3,snd='ding' if o['mark']=='yes' else 'pop')
        else:
            x=W*(i+.5)/n if n>2 else W*(.28+.44*i);r=(138 if n<7 else 132) if two else min(215,W/n*.4);y=H*.57
            if two:x,y=(W*(i+.5)/top,H*.375) if i<top else ((W*(.32+.36*(i-3)) if n==5 else W*(i-top+.5)/(n-top)),H*.735)
            c.disc(x,y,r,plate(o['art'],s.get('bg')),d);c.art(o['art'],x,y+r*.78,r*1.55,r*1.6,d+.05);c.tag(o['label'],x,y+r+(40 if two else 66),LS,cl,d+.12,w=LW)
            if o.get('mark'): c.art(mk[o['mark']],x+r*.75,y-r*.35,r*.7,None,d+.3,snd='ding' if o['mark']=='yes' else 'pop')
        if s.get('sparkle'): c.burst(x,y,d,r*1.5)
def number(c):
    s=c.sc;c.bg(s.get('rays'));t=[s.get('top',''),s['value'],s.get('unit','')];q=cues(c,'at',3,.3,.35);X,Y=(W/2,H*.3) if V else (W*.7,H*.52);z=300 if V else 280
    if t[0]:c.text(t[0],X,Y-z*.85,130,'navy',q[0],W*.8 if V else W*.5)
    c.text(t[1],X,Y,z,s.get('color','red'),q[1],W*.9 if V else W*.52);c.burst(X,Y,q[1]+.05,z*1.5);c.snd(q[1],'ding',.14)
    if t[2]:c.text(t[2],X,Y+z*.8,160,'navy',q[2],W*.85 if V else W*.5)
    x,y=(W/2,H*.73) if V else (W*.28,H*.53)
    if s.get('clock_hours'): clock(c,x,y,300 if V else 290,float(s['clock_hours']),q[0])
    else: c.art(s.get('art','calendar'),x,y+(330 if V else 340),660,620,.15)
def clock(c,x,y,r,h,d):
    p=f'clamp(0,(var(--t) - {d+.15:.2f})/1.1,1)';e=f'({p}*{p}*(3 - 2*{p}))'
    for X in(-.64,.64): c.disc(x+r*X,y-r*1.02,r*.2,'purple',d-.1)
    nums=''.join(f'<div style="left:{r+__import__("math").sin(i*.5236)*r*.78-60:.0f}px;top:{r-__import__("math").cos(i*.5236)*r*.78-r*.1:.0f}px;width:120px;text-align:center;font-size:{r*.2:.0f}px">{i or 12}</div>' for i in range(12))
    hd=lambda a,l,w,cc:f'<div style="left:{r-w/2}px;top:{r-l}px;width:{w}px;height:{l}px;border-radius:{w}px;background:{C[cc]};transform-origin:50% 100%;transform:rotate(calc({a}deg*{e}))"></div>'
    c.add(f'<div class=pop style="--d:{d-.15:.2f};left:{x-r}px;top:{y-r}px;width:{2*r}px;height:{2*r}px;border-radius:50%;background:conic-gradient(#FFE08A calc({h*30}deg*{e}),#fff 0);box-shadow:0 0 0 {r*.08:.0f}px {C["purple"]},0 {r*.05:.0f}px 0 {r*.08:.0f}px rgba(47,42,120,.16)">{nums}{hd(h*30,r*.45,r*.09,"navy")}{hd(h*360,r*.66,r*.06,"purple")}<div style="left:{r*.92}px;top:{r*.92}px;width:{r*.16}px;height:{r*.16}px;border-radius:50%;background:{C["navy"]}"></div></div>')
    for i in range(5): c.snd(d+.2+i*.21,'tick',.1)
def timer(c):
    s=c.sc;c.bg();heading(c);n=int(s['to']);a=c.at(s.get('from_at'),.6);b=c.at(s.get('to_at'),max(a+1,c.D-.9));b=max(b,a+.6);x,y=(W/2,H*.4) if V else (W*.71,H*.56);r=255 if V else 235
    p=f'clamp(0,(var(--t) - {a})/{b-a:.2f},1)';st=min(n,20)
    c.art(s['art'],*((W/2,H*.93) if V else (W*.29,H*.93)),H*.3 if V else H*.68,W*.75 if V else W*.45,.15)
    c.disc(x,y,r+36,'white',a-.25);c.add(f'<div class=pop style="--d:{a-.2:.2f};left:{x-r}px;top:{y-r}px;width:{2*r}px;height:{2*r}px;border-radius:50%;background:conic-gradient({C["red"]} calc({p}*360deg),#F1E6EE 0);-webkit-mask:radial-gradient(circle,transparent {r-36}px,#000 {r-35}px)"></div>')
    for i in range(st+1):
        t=a+(b-a)*i/st;lo='1' if i==0 else f'clamp(0,(var(--t) - {t:.3f})*999,1)';hi='1' if i==st else f'clamp(0,({a+(b-a)*(i+1)/st:.3f} - var(--t))*999,1)';gate=f'clamp(0,(var(--t) - {a-.2:.2f})*999,1)'
        c.add(f'<div style="left:{x-r}px;width:{2*r}px;top:{y-r*.45:.0f}px;font-size:{r*.86:.0f}px;text-align:center;opacity:calc({gate}*{lo}*{hi})">{round(n*i/st)}</div>')
        if i and i<st:c.snd(t,'tick',.1)
    c.text(s.get('unit','minutes'),x,y+r+(130 if V else 110),130,'red',b,W*.85 if V else W*.45);c.burst(x,y,b,r*1.5);c.snd(b,'ding',.2)
def chain(c):
    s=c.sc;c.bg();heading(c);it=s['items'][:3 if V else 4];n=len(it);K=['red','cyan','orange','green'];r=200 if V else 205 if n<4 else 180
    pos=[(W*.5+(-150 if i%2==0 else 150)*(n>2),H*(.335+.225*i)) for i in range(n)] if V else [(W*(i+.5)/n,H*.55) for i in range(n)];ds=[c.at(o.get('at'),.4+.45*i) for i,o in enumerate(it)]
    for i in range(1,n):
        (a,b),(x,y)=pos[i-1],pos[i];L=((x-a)**2+(y-b)**2)**.5;ang=__import__('math').degrees(__import__('math').atan2(y-b,x-a));p=f'clamp(0,(var(--t) - {ds[i]-.1:.2f})/.3,1)'
        c.add(f'<div style="left:{a}px;top:{b-14}px;width:{L:.0f}px;height:28px;border-radius:14px;background:repeating-linear-gradient(90deg,{C["blue"]} 0 30px,#fff 30px 52px);transform-origin:0 50%;transform:rotate({ang:.1f}deg) scaleX({p})"></div>')
    for i,o in enumerate(it):
        x,y=pos[i];d=ds[i];c.disc(x,y,r,'#DDF3FC',d,(24,o.get('color',K[i])));c.art(o['art'],x,y+r*.68,r*1.3,r*1.45,d+.05)
        if o.get('label'):c.tag(o['label'],x,y+r+(20 if V else 56),58,o.get('color',K[i]),d+.15,w=W*.6 if V else W/n*.95)
    if s.get('footer'):c.text(s['footer'],W/2,H*.95 if V else H*.93,96,'cyan',c.at(s.get('footer_at'),ds[-1]+.5));c.snd(c.at(s.get('footer_at'),ds[-1]+.5),'shimmer',.2)
def speaker(c):
    """talking head stays visible inside a rounded window; set window to where the person is (0-1 of the frame)"""
    s=c.sc;a,b,_=BG.get(s.get('bg'),BG[list(BG)[c.i%7]]);c.base=a;x,y,w,h=s.get('window',[.08,.215,.84,.735] if V else [.50,.15,.32,.79]);x,y,w,h=x*W,y*H,w*W,h*H
    c.add(f'<div class=full style="overflow:hidden"><div class=pop style="--d:.0;left:{x:.0f}px;top:{y:.0f}px;width:{w:.0f}px;height:{h:.0f}px;border-radius:64px;box-shadow:0 0 0 16px #fff,0 0 0 36px {col(s.get("color","orange"))},0 14px 0 36px rgba(47,42,120,.15),0 0 0 {(W+H)*6}px {a}"></div></div>')
    t=s['title'] if isinstance(s['title'],list) else [s['title']];right=not V and x+w/2<W/2;X=W/2 if V else (x+w+W)/2 if right else x/2;tw=W-x-w if right else x;g=s.get('tags',[])
    lines(c,t,X,H*.115 if V else H*(.36 if g else .42),132 if V else 170,['navy',s.get('color','orange')],cues(c,'title_at',len(t)),W*.88 if V else tw*.86)
    if not V:
        for i,q in enumerate(g):c.tag(q['text'],X,H*.36+170*(len(t)*.56+.55)+i*128,56,q.get('color','purple'),c.at(q.get('at'),1+.4*i),w=tw*.92)
    if s.get('art') and not V:c.art(s['art'],X,H*.93,300,tw*.6,c.at(s.get('art_at'),.9))
def track(c):
    """a card moves and the baby's eyes follow. moves: list of {to: left|center|right|top|bottom, at, label}"""
    s=c.sc;c.bg();heading(c);P=dict(left=(-1,0),center=(0,0),right=(1,0),top=(0,-1),bottom=(0,1));sx,sy=(300,230) if V else (560,76);cx,cy=(W/2,H*.4) if V else (W/2,H*.43)
    ox,oy=P[s.get('start','center')];mv=[(c.at(m.get('at'),.6+i),)+P[m['to']]+(m.get('label',m['to'].title()),) for i,m in enumerate(s['moves'])]
    def path(k,a,b):
        o,e=[ox,oy][k]*[a,b][k],'';px=[ox,oy]
        for t,x,y,_ in mv:
            d=([x,y][k]-px[k])*[a,b][k];px=[x,y];q=f'clamp(0,(var(--t) - {t})/.9,1)'
            if d:e+=f' + {d:.1f}px*({q}*{q}*(3 - 2*{q}))'
        return f'calc({o:.1f}px{e})'
    by=H*(.93 if V else .985);h=560 if V else 350;f=h/445;top=by-h
    c.art('baby_blank',cx,by,h,None,.12)
    for q in(-58,58):
        ex,ey=cx+q*f,top+219*f
        c.add(f'<div class=pop style="--d:.12;left:{ex-36*f:.0f}px;top:{ey-36*f:.0f}px;width:{72*f:.0f}px;height:{72*f:.0f}px;border-radius:50%;background:#fff"><div style="left:{17*f:.0f}px;top:{17*f:.0f}px;width:{38*f:.0f}px;height:{38*f:.0f}px;border-radius:50%;background:{C["navy"]};transform:translate({path(0,15*f,13*f)},{path(1,15*f,13*f)})"><div style="left:58%;top:14%;width:32%;height:32%;border-radius:50%;background:#fff"></div></div></div>')
    a,b=ART[s.get('art','bullseye_card')];ch=430 if V else 300;cw=ch*a/b;G=[]
    for i,(t,x,y,l) in enumerate(mv):
        off=f'*clamp(0,({mv[i+1][0]} - var(--t))*20,1)' if i+1<len(mv) else ''
        G.append(f'<div class="pop g" style="--d:{t+.1:.2f};left:{cw+30:.0f}px;top:{ch*.5-50:.0f}px;font-size:56px;background:{col(["orange","cyan","red","green","purple"][i%5])};opacity:calc(1{off})">{esc(l)}</div>');c.snd(t+.1,'pop',.08)
    c.add(f'<div style="left:{cx-cw/2:.0f}px;top:{cy-ch/2:.0f}px;width:{cw:.0f}px;height:{ch}px;transform:translate({path(0,sx,sy)},{path(1,sx,sy)})"><div class="a pop full" style="--d:.2;background-image:url(\'file://{HOME}/art/{s.get("art","bullseye_card")}.svg\')"></div>{"".join(G)}</div>')
def logo(c):
    s=c.sc;s['logo']=False;s.setdefault('bg','sun');c.bg(True);x,y=W/2,H*(.42 if V else .45)
    for k,(cc,f,d) in enumerate((('cyan',1.0,.05),('red',.9,.13),('white',.8,.2))):
        rx,ry=((520,430) if V else (720,430));c.add(f'<div class=pop style="--d:{d};left:{x-rx*f:.0f}px;top:{y-ry*f:.0f}px;width:{2*rx*f:.0f}px;height:{2*ry*f:.0f}px;border-radius:46% 54% 50% 50%/52% 48% 52% 48%;background:{C[cc]};transform:rotate(calc(sin(var(--t)*1.6 + {k})*4deg))"></div>')
    if s.get('image'):w=700 if V else 860;c.add(f'<div class="pop full" style="--d:.45;background:url(\'file://{s["image"]}\') center {y/H*100:.0f}%/{w}px auto no-repeat"></div>')
    elif s.get('title'):t=s['title'] if isinstance(s['title'],list) else [s['title']];lines(c,t,x,y,170,[['orange','red','blue','green','cyan','purple']],[.45,.6],W*.72 if V else W*.5)
    c.burst(x,y,.6,560,'purple');c.snd(.6,'shimmer',.25);A=s.get('art',['bottle','baby']);c.art(A[0],W*(.24 if V else .15),H*.93,430,None,.85)
    if len(A)>1:c.art(A[1],W*(.76 if V else .86),H*.93,400,None,1.05)
TYPES=dict(hero=hero,choice=choice,items=items,number=number,timer=timer,chain=chain,track=track,speaker=speaker,logo=logo)
# ---------------------------------------------------------------- stickers on the talking shot
def sticker(sc,t0,t1,i):
    c=Card(sc,t0,t1,lambda v,b:b,i);k=sc['type'];D=t1-t0;x,y=sc.get('x',.5)*W,sc.get('y',.2)*H
    if k=='bubble':
        z=c.fit(sc['text'],sc.get('size',130),W*.6);t=sc['text'];w=len(t)*z*.57+z*1.1;tail=sc.get('tail','right');q=.72 if tail=='right' else .2
        c.add(f'<div class=pop style="--d:.02;left:{x-w/2:.0f}px;top:{y-z*.85:.0f}px;width:{w:.0f}px;height:{z*1.7:.0f}px;border-radius:{z*.6:.0f}px;background:#fff;border:12px solid {C["cyan"]};box-shadow:0 12px 0 rgba(47,42,120,.16)"><svg style="left:{q*100}%;bottom:{-z*.5-8:.0f}px;{"" if tail=="right" else "transform:scaleX(-1)"}" width="{z*.6:.0f}" height="{z*.56:.0f}" viewBox="0 0 60 56"><path d="M3 4L56 50L38 4" fill="#fff" stroke="{C["cyan"]}" stroke-width="7" stroke-linejoin="round"/><path d="M5 0H37V6H5Z" fill="#fff"/></svg></div>');c.text(t,x,y,z,['orange','red','blue','green','cyan','purple'],.1)
    elif k=='tag':c.tag(sc['text'],x,y,sc.get('size',66),sc.get('color','purple'),.02,-3);c.snd(.02,'pop',.1)
    elif k=='title':t=sc['text'] if isinstance(sc['text'],list) else [sc['text']];lines(c,t,x,y,sc.get('size',140),['purple','red'],[.05,.35],W*.86 if V else W*.5)
    elif k=='step':
        r=sc.get('size',190);cl=sc.get('color','purple');c.disc(x,y,r+14,cl,.02);c.disc(x,y,r,'white',.06);c.art(sc['art'],x,y+r*.78,r*1.62,r*1.6,.12)
        if sc.get('number'):c.disc(x-r*.8,y-r*.72,56,'yellow',.2);c.text(str(sc['number']),x-r*.8,y-r*.72-4,72,'navy',.22,snd=False,ol=False)
        c.tag(sc['text'],x,y+r+58,sc.get('label',56),cl,.25);c.snd(.05,'pop',.1)
    elif k=='character':c.art(sc['art'],x,y,sc.get('size',380),None,.05)
    elif k=='name':
        z=74;w=max(len(letters(sc['text']))*z*.57,len(letters(sc.get('role','')))*44*.57)+130;y=sc.get('y',.8)*H;x=sc.get('x',.06)*W+w/2
        c.add(f'<div class=pop style="--d:.02;left:{x-w/2:.0f}px;top:{y-90:.0f}px;width:{w:.0f}px;height:{180 if sc.get("role") else 130}px;border-radius:44px;background:#fff;border-left:30px solid {col(sc.get("color","cyan"))};box-shadow:0 12px 0 rgba(47,42,120,.16)"></div>');c.text(sc['text'],x+15,y-34 if sc.get('role') else y-25,z,'navy',.15,ol=False,w=9999)
        if sc.get('role'):c.text(sc['role'],x+15,y+44,44,sc.get('color','cyan'),.4,ol=False,snd=False,w=9999)
    elif k=='circle':
        w,h=sc.get('w',.3)*W,sc.get('h',.2)*H;P=3.2*(w+h)/2;e=lambda s,cc:f'<ellipse cx="{w/2+30}" cy="{h/2+30}" rx="{w/2}" ry="{h/2}" fill="none" stroke="{cc}" stroke-width="{s}" stroke-linecap="round" pathLength="100" stroke-dasharray="100" style="stroke-dashoffset:calc(100 - 100*clamp(0,var(--t)/.5,1))"/>'
        c.add(f'<svg style="left:{x-w/2-30:.0f}px;top:{y-h/2-30:.0f}px;transform:rotate(-4deg)" width="{w+60:.0f}" height="{h+60:.0f}">{e(26,"#fff")}{e(14,C["yellow"])}</svg>');c.snd(0,'swish',.09)
    else:raise SystemExit(f'Unknown sticker "{k}"')
    return dict(type='html',layer=sc.get('layer','front'),t0=round(t0,3),t1=round(t1,3),html=css()+f'<div class=kp><div class=full style="transform-origin:{x:.0f}px {y:.0f}px;scale:calc(1 - clamp(0,(var(--t) - {D-.16:.3f})/.14,1))">{"".join(c.h)}</div></div>'),c.fx
def mix(fx,cards,mode):
    """soft (default): no whooshes, swishes or ticks; one quiet sound per slate, at least 2.5 s apart. full: everything. off: silent"""
    if mode=='off':return []
    if mode=='full':return fx
    fx=[f for f in fx if f['type'] not in('whoosh','whoosh_down','swish','tick')];pick=[];used=[]
    for c in cards:
        q=[f for f in fx if c['t0']<=f['t']<c['t1']];used+=q
        if q:pick.append(next((f for f in q if f['type'] in('ding','shimmer')),q[0]))
    pick+=[f for f in fx if f not in used];o=[]
    for f in sorted(pick,key=lambda f:f['t']):
        if not o or f['t']-o[-1]['t']>=2.5:o.append(dict(f,vol=round(f['vol']*.4,3)))
    return o
def build(data,words=None,aspect=None):
    global W,H,V
    aspect=aspect or data.get('aspect','16:9');W,H=(1080,1920) if aspect=='9:16' else (1920,1080);V=H>W;words=words or []
    norm=lambda s:re.sub(r'[^\w]','',s.lower())
    lead=float(data.get('lead_in',0))
    def cue(v,after=0):
        return raw(v,after-lead)+lead
    def raw(v,after=0):
        if isinstance(v,(int,float)):return float(v)
        m=re.match(r'^@w(\d+)(\.end)?([+-][\d.]+)?$',v)
        if m:return words[int(m[1])]['t1' if m[2] else 't0']+float(m[3] or 0)
        m=re.match(r'^~(.+?)([+-][\d.]+)?$',v)
        if m:
            for w in words:
                if w['t0']>=after-.05 and norm(w['w'])==norm(m[1]):return w['t0']+float(m[2] or 0)
            raise SystemExit(f'Word "{m[1]}" is not spoken after {after:.2f}s')
        raise SystemExit(f'Bad time "{v}": use seconds, "@w17", "@w17.end+0.2" or "~word"')
    S=[];last=lead
    for sc in data['scenes']:
        a=cue(sc['t0'],last);b=cue(sc['t1'],a) if 't1' in sc else a+sc['dur'];last=a
        if b-a<1:raise SystemExit(f'Scene at {a:.2f}s is under 1 s')
        S.append((dict(sc),a,b))
    out=dict(cards=[],overlays=[],sfx=[]);full=[q for q in S if q[0]['type'] in TYPES];L=data.get('logo');L=L and (L if L[0]=='/' else os.path.join(HOME,L));cs=[]
    for i,(sc,a,b) in enumerate(full):
        if sc.get('image') and sc['image'][0]!='/':sc['image']=os.path.join(HOME,sc['image'])
        c=Card(sc,a,b,cue,i);TYPES[sc['type']](c);cs.append(c)
        if i and a<full[i-1][2]-.001:raise SystemExit(f'Slates overlap at {a:.2f}s')
    for i,(c,(sc,a,b)) in enumerate(zip(cs,full)):
        touch=lambda j,p,q:abs(p-q)<.05;pv=i and touch(i,full[i-1][2],a);nx=i+1<len(cs) and touch(i,full[i+1][1],b)
        flat=lambda j:C[RINGS[j%4][0]]
        out['cards'].append(dict(type='custom',t0=round(a,3),t1=round(b,3),bg='transparent',html=c.html(flat(i-1) if pv else 'transparent',flat(i) if nx else 'transparent',L)))
        out['sfx']+= [dict(t=round(max(0,a-.05),3),type='whoosh',vol=.07)]+[f for f in c.fx if f['t']<b-.1]
    for i,(sc,a,b) in enumerate(q for q in S if q[0]['type'] not in TYPES):o,f=sticker(sc,a,b,i);out['overlays'].append(o);out['sfx']+=f
    seen=[]
    for f in sorted(out['sfx'],key=lambda f:f['t']):
        if not any(abs(f['t']-g['t'])<.09 and f['type']==g['type'] for g in seen[-4:]):seen.append(f)
    out['sfx']=mix(seen,out['cards'],data.get('sfx','soft'));return out
