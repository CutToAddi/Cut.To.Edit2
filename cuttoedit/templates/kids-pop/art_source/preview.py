#!/usr/bin/env python3
"""Look at characters on every slate colour before using them.
python3 preview.py syringe honey      -> preview.png
python3 preview.py --all              -> every character on white"""
import json,os,sys
from playwright.sync_api import sync_playwright
H=os.path.dirname(os.path.abspath(__file__));sys.path.insert(0,os.path.join(H,'..','..','..','..'))
from cuttoedit import env
from cuttoedit.engine import kids_cards as B
M=B.ART;ALL='--all' in sys.argv;N=sorted(M) if ALL else [a for a in sys.argv[1:] if a in M]
if not N:raise SystemExit('Give one or more character names, or --all')
bg=['#FFFFFF'] if ALL else ['#FFFFFF']+[v[0] for v in B.BG.values()];cols=12 if ALL else len(bg);c=150
def cell(k,b):
    w,h=M[k];f=(c-26)/max(w,h);return f'<div style="background:{b};width:{c}px;height:{c+18}px;text-align:center;font:11px sans-serif"><div style="height:{c}px;display:flex;align-items:center;justify-content:center"><div style="width:{w*f:.0f}px;height:{h*f:.0f}px;background:url(file://{B.HOME}/art/{k}.svg) 40% 33.33%/600% 400%"></div></div>{k}</div>'
h='<body style="margin:0"><div style="display:grid;grid-template-columns:repeat(%d,%dpx)">%s</div>'%(cols,c,''.join(cell(k,b) for k in N for b in bg));f=os.path.join(H,'preview.html');open(f,'w').write(h)
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=env.chrome())
    g=b.new_page(viewport={'width':cols*c,'height':600});g.goto('file://'+f);g.wait_for_timeout(2500);g.screenshot(path=os.path.join(H,'preview.png'),full_page=True)
os.remove(f);print('Look at',os.path.join(H,'preview.png'))
