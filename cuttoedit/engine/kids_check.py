"""Finds the mistakes that were corrected while making the first Kids Pop videos."""
import re
from cuttoedit.engine import kids_cards as B
def times(sc,t0,t1,cue):
    """seconds at which something new appears on a slate"""
    v=[];T=sc['type']
    def add(x,d=None):
        for y in (x if isinstance(x,list) else [x]):
            if y is None:continue
            try:v.append(max(t0,cue(y,t0)))
            except SystemExit as e:raise
    for k in('title_at','at','art_at','tag_at','badge_at','from_at','to_at','joiner_at','footer_at'):add(sc.get(k))
    for k in('items','tags','moves'):
        for i,o in enumerate(sc.get(k,[])):add(o.get('at',t0+.5+.5*i))
    if T in('hero','number','speaker','logo','timer','track') and sc.get('art_at') is None:v.append(t0+.2)
    if T in('hero','items','choice','chain','speaker') and sc.get('title') and not sc.get('title_at'):v.append(t0+.3)
    return sorted(v)
def check(data,words=None,length=None):
    words=words or [];lead=float(data.get('lead_in',0));P=[];ctx={}
    n=lambda s:re.sub(r'[^\w]','',s.lower())
    def cue(v,after=0):
        if isinstance(v,(int,float)):return float(v)
        m=re.match(r'^@w(\d+)(\.end)?([+-][\d.]+)?$',v)
        if m:return words[int(m[1])]['t1' if m[2] else 't0']+float(m[3] or 0)
        m=re.match(r'^~(.+?)([+-][\d.]+)?$',v)
        if m:
            for w in words:
                if w['t0']>=after-.05 and n(w['w'])==n(m[1]):return w['t0']+float(m[2] or 0)
        raise SystemExit(f'"{v}" is not spoken after {after:.1f}s')
    S=[];last=-lead
    for sc in data['scenes']:
        a=cue(sc['t0'],last);b=cue(sc['t1'],a) if 't1' in sc else a+sc['dur'];last=a;S.append((sc,a,b))
    full=[q for q in S if q[0]['type'] in B.TYPES];say=lambda l,t,m:P.append((l,round(t+lead,1),m))
    for i,(sc,a,b) in enumerate(full):
        T=sc['type'];names=[sc.get('art')] if isinstance(sc.get('art'),str) else list(sc.get('art') or []);names+=[o.get('art') for o in sc.get('items',[])]+list(sc.get('extras',[]))
        for k in names:
            if k and k not in B.ART:say('FIX',a,f'no character called "{k}". Use one from kids_pop_guide')
        try:t=times(sc,a,b,cue)
        except SystemExit as e:say('FIX',a,str(e));continue
        late=[x for x in t if x>b-.25]
        if late:say('FIX',a,f'{T}: something is timed after the slate has ended')
        if T in('items','choice','chain') and len(t)>1:
            g=max(((y-x,x) for x,y in zip(t,t[1:])),default=(0,0))
            first=t[1]-a
            if first>3:say('LOOK',a,f'{T}: only the title shows for {first:.1f}s. Start the slate later, or show the first item earlier')
            elif g[0]>5:say('LOOK',a,f'{T}: nothing new for {g[0]:.1f}s')
        elif t and t[0]-a>1.2 and T!='logo':say('LOOK',a,f'{T}: empty for {t[0]-a:.1f}s')
        if b-a<1.8:say('LOOK',a,f'{T}: only {b-a:.1f}s, too quick to read')
        if T=='speaker' and sc.get('window') and sc['window'][1]+sc['window'][3]>.8:say('LOOK',a,'speaker window reaches low in the frame: an old burned-in name strap may show')
        for o in sc.get('items',[]):
            if o.get('mark')=='no' and re.match(r'(no|not|never|avoid|don)\b',o.get('label','').lower()):say('LOOK',a,f'"{o["label"]}" with a cross is a double negative. Name the wrong thing and let the cross say no')
            if len(o.get('label',''))>(30 if len(sc['items'])<3 else 22):say('LOOK',a,f'long label "{o["label"]}" makes every label on this slate small')
        for t_ in (sc['title'] if isinstance(sc.get('title'),list) else [sc.get('title')] if sc.get('title') else []):
            if len(t_)>24:say('LOOK',a,f'long title line "{t_}" ({len(t_)} letters)')
        if i:
            p=full[i-1];gap=a-p[2]
            if gap<-.001:say('FIX',a,'overlaps the slate before it')
            elif .05<=gap<.4:say('FIX',a,f'{gap:.2f}s gap to the slate before it: the footage flashes. Make the times equal')
            if gap<.05 and p[0].get('bg') and p[0].get('bg')==sc.get('bg'):say('LOOK',a,f'same background ({sc["bg"]}) as the slate before it')
    q=[x for x in full if x[0]['type']!='logo'];L=length or (max((w['t1'] for w in words),default=0) or None)
    for (s1,a1,b1),(s2,a2,b2) in zip(q,q[1:]):
        inside=[s for s in S if s[0]['type'] not in B.TYPES and s[1]<a2 and s[2]>b1]
        if a2-b1>12 and not inside:say('LOOK',b1,f'{a2-b1:.0f}s of plain talking with nothing on screen')
    run=0
    for i,(sc,a,b) in enumerate(q):
        run=run+(b-a) if i and a-q[i-1][2]<.05 else b-a
        if run>25 and (i+1==len(q) or q[i+1][1]-b>=.05):say('LOOK',a,f'{run:.0f}s of slates in a row: show the speaker in between')
    if not S or S[-1][0]['type']!='logo':say('LOOK',0,'no logo card at the end')
    if S and S[0][0]['type']!='logo':say('LOOK',0,'no logo card at the start')
    if L and S and S[-1][0]['type']=='logo' and L>S[-1][2]+.05:say('FIX',S[-1][2],'the footage runs past the end logo and will flash')
    return P,S,full
