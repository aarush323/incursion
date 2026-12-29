import json, wave
from pathlib import Path
import numpy as np
import subprocess as sp

SR = 48000
FPS = 30
HOOK_FRAMES = 211
HOOK_END = HOOK_FRAMES / FPS

meta = json.loads(Path("vo_v6/meta.json").read_text())
by_id = {m["id"]: m for m in meta}

# (group_name, clip_ids, lead_in_sec, tail_sec)
# Generous smooth breathing on dilemma & end_pick so transitions never feel rushed!
GROUPS = [
    ("dilemma",     ["d1", "d2"],     0.95, 0.45),
    ("rewind",      ["r1"],           0.25, 0.35),
    ("home",        ["p1"],           0.30, 0.38),
    ("tech",        ["p2"],           0.30, 0.45),
    ("sources",     ["p3"],           0.25, 0.38),
    ("histories",   ["p4"],           0.28, 0.42),
    ("candA",       ["a1", "a2"],     0.25, 0.45),
    ("candB",       ["b1"],           0.25, 0.42),
    ("review",      ["b2"],           0.25, 0.42),
    ("candC_intro", ["c1"],           0.25, 0.35),
    ("candC_flag",  ["c2"],           0.25, 0.48),
    ("summary3",    ["s1"],           0.30, 0.58),
    ("gh_grid",     ["g1"],           0.28, 0.38),
    ("gh_osint",    ["g2"],           0.25, 0.38),
    ("cf_graph",    ["cf1"],          0.25, 0.35),
    ("cf_jump",     ["cf2"],          0.25, 0.48),
    ("report",      ["j1"],           0.28, 0.38),
    ("jev",         ["j2"],           0.25, 0.38),
    ("rolemap",     ["j3"],           0.25, 0.48),
    ("card_lang",   ["t1"],           0.28, 0.38),
    ("card_sig",    ["t2"],           0.25, 0.36),
    ("tamper",      ["t3"],           0.25, 0.65),
    ("rejected",    ["t4"],           0.18, 0.85),
    ("proves",      ["t5"],           0.25, 0.45),
    ("search",      ["v1"],           0.28, 0.38),
    ("summit",      ["v2"],           0.25, 0.38),
    ("revoke",      ["v3"],           0.25, 0.90),
    ("end_pick",    ["e1", "e2"],     0.65, 0.55),
    ("end_priv",    ["e3"],           0.30, 0.52),
    ("end_brand",   ["e4"],           0.35, 1.85),
]

def q(t): return round(t * FPS) / FPS

t = HOOK_END
scenes = {}
vo_events = []

h1 = by_id["h1"]
vo_events.append({"id": "h1", "start": 4.35, "end": 4.35 + h1["dur"], "text": h1["text"]})

for name, cids, lead, tail in GROUPS:
    s_start = t
    cur = s_start + lead
    for idx, cid in enumerate(cids):
        m = by_id[cid]
        vo_events.append({"id": cid, "start": cur, "end": cur + m["dur"], "text": m["text"]})
        cur += m["dur"]
        if idx < len(cids) - 1:
            cur += m["pause"]
    s_end = q(cur + tail)
    scenes[name] = [round(s_start, 4), round(s_end, 4)]
    t = s_end

TOTAL_FRAMES = int(round(t * FPS))
TOTAL_SEC = TOTAL_FRAMES / FPS
scenes["end_brand"][1] = round(TOTAL_SEC, 4)

timeline = {"total_frames": TOTAL_FRAMES, "total_sec": round(TOTAL_SEC, 4), "scenes": scenes, "vo": vo_events}
Path("vo_v6/timeline.json").write_text(json.dumps(timeline, indent=2))
print(f"TOTAL_FRAMES={TOTAL_FRAMES} ({TOTAL_SEC:.2f}s / {int(TOTAL_SEC//60)}:{TOTAL_SEC%60:05.2f})")
for k, (a, b) in scenes.items():
    print(f"  {k:12s} {a:6.2f} -> {b:6.2f} ({b-a:4.2f}s)")

vo_start = {e["id"]: e["start"] for e in vo_events}
vo_end = {e["id"]: e["end"] for e in vo_events}
def S(k): return scenes[k][0]
def E(k): return scenes[k][1]
def D(k): return round(scenes[k][1] - scenes[k][0], 4)

curtains = [
    S("home"),
    S("histories"),
    S("gh_grid"),
    S("report"),
    S("card_lang"),
    S("search"),
    S("end_pick"),
    S("end_brand"),
]

# Crisp inline SVG logos for the Connects With bar (GitHub uses shots/gh.svg)
CF_SVG = '<svg viewBox="0 0 24 24" width="32" height="32"><rect x="2" y="10" width="5" height="12" rx="1.2" fill="#f4c430"/><rect x="9.5" y="4" width="5" height="18" rx="1.2" fill="#3b82f6"/><rect x="17" y="13" width="5" height="9" rx="1.2" fill="#ef4444"/></svg>'
HF_SVG = '<svg viewBox="0 0 24 24" width="32" height="32"><circle cx="12" cy="12" r="9.5" fill="#ffd21e"/><circle cx="8.8" cy="10.2" r="1.4" fill="#102638"/><circle cx="15.2" cy="10.2" r="1.4" fill="#102638"/><path d="M8.5 14.3c1.1 1.7 5.9 1.7 7 0" fill="none" stroke="#102638" stroke-width="1.8" stroke-linecap="round"/></svg>'
SESS_SVG = '<svg viewBox="0 0 24 24" width="32" height="32"><circle cx="12" cy="12" r="9" fill="none" stroke="#a8d4e8" stroke-width="2"/><circle cx="12" cy="12" r="5" fill="none" stroke="#faf8f2" stroke-width="2"/><circle cx="12" cy="12" r="1.8" fill="#ac4027"/></svg>'
GL_SVG = '<svg viewBox="0 0 24 24" width="30" height="30"><path fill="#fc6d26" d="M12 21.4L16.1 8.8H7.9z"/><path fill="#e24329" d="M12 21.4L7.9 8.8H2.2z"/><path fill="#fca326" d="M2.2 8.8L1 12.6a.9.9 0 00.3 1l10.7 7.8z"/><path fill="#e24329" d="M2.2 8.8h5.7L5.5 1.4a.4.4 0 00-.8 0z"/><path fill="#e24329" d="M12 21.4l4.1-12.6h5.7z"/><path fill="#fca326" d="M21.8 8.8l1.2 3.8a.9.9 0 01-.3 1L12 21.4z"/><path fill="#e24329" d="M21.8 8.8h-5.7l2.4-7.4a.4.4 0 01.8 0z"/></svg>'
KG_SVG = '<svg viewBox="0 0 24 24" width="30" height="30"><rect x="2" y="2" width="20" height="20" rx="5" fill="#20beff"/><path d="M8.5 6.5v11M8.5 12.5l6-6M11.2 10.2l4.8 7.3" fill="none" stroke="#0f1f2e" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>'
PYPI_SVG = '<svg viewBox="0 0 24 24" width="30" height="30"><polygon points="12,2 21,7 12,12 3,7" fill="#ffd43b"/><polygon points="3,7 12,12 12,22 3,17" fill="#3775a9"/><polygon points="21,7 12,12 12,22 21,17" fill="#2b5b84"/></svg>'
LC_SVG = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M15.5 5.5L8.2 12l7.3 6.5" fill="none" stroke="#ffa116" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/><line x1="12" y1="12" x2="19.5" y2="12" stroke="#faf8f2" stroke-width="2.4" stroke-linecap="round"/></svg>'
AC_SVG = '<svg viewBox="0 0 24 24" width="30" height="30"><polygon points="12,3 21,19 16.5,19 12,10.5 7.5,19 3,19" fill="#faf8f2"/><circle cx="12" cy="17" r="2.2" fill="#a8d4e8"/></svg>'

tech_html = (
    '<div class="stage"><img src="scenery.png"></div>'
    '<div class="techGrid"></div><div class="techGlow"></div>'
    '<div class="techWrap">'
      '<div class="techTop">'
        '<div style="display:flex;align-items:center;gap:16px;font-size:28px;opacity:.92;letter-spacing:-.01em">'
          '<img class="mark" src="logo.png" style="width:44px">Fieldmark &nbsp;/&nbsp; Autonomous Verification'
        '</div>'
        '<span class="badge" style="border-color:rgba(168,212,232,.5);color:#cfe9f5;background:rgba(18,77,112,.32)">Frontier hiring infrastructure</span>'
      '</div>'
      '<h1 class="techTitle">Verify the craft. <i>Not the claim.</i></h1>'
      '<div class="pillars">'
        '<div class="pillar"><div class="pnum">01 · AUTONOMOUS AGENTS</div><h2>Deep Code Inspection</h2><p>Traces real commits, pull-request diffs, and live debugging sessions end to end.</p></div>'
        '<div class="pillar"><div class="pnum">02 · CROSS-PLATFORM FORENSICS</div><h2>Signal Over Noise</h2><p>Separates genuine engineering depth from inflated graphs, forks, and burst noise.</p></div>'
        '<div class="pillar"><div class="pnum">03 · JEV REASONING ENGINE</div><h2>Deterministic Match</h2><p>Maps verified proof straight to your job rubric with auditable, zero-black-box rules.</p></div>'
      '</div>'
      '<div class="connBox">'
        '<div class="connRow">'
          '<span class="connLabel">Connects with</span>'
          '<div class="connChip"><img src="shots/gh.svg" style="width:30px;height:30px">GitHub</div>'
          f'<div class="connChip">{CF_SVG}Codeforces</div>'
          f'<div class="connChip">{HF_SVG}Hugging Face</div>'
          f'<div class="connChip">{SESS_SVG}Work Sessions</div>'
          '<span class="connNote">100% candidate-consented</span>'
        '</div>'
        '<div class="connRow connPlanned">'
          '<span class="connLabel" style="opacity:.7">Planned ecosystem</span>'
          f'<div class="connChip small">{GL_SVG}GitLab</div>'
          f'<div class="connChip small">{KG_SVG}Kaggle</div>'
          f'<div class="connChip small">{PYPI_SVG}PyPI</div>'
          f'<div class="connChip small">{LC_SVG}LeetCode</div>'
          f'<div class="connChip small">{AC_SVG}AtCoder</div>'
        '</div>'
      '</div>'
    '</div>'
)

html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Fieldmark • Who gets the interview?</title>
<script src="gsap.min.js"></script><style>
@font-face{{font-family:g;src:url(geist.woff2);font-weight:100 900}}@font-face{{font-family:s;src:url(serif.woff2)}}
*{{box-sizing:border-box}}body{{margin:0;background:#0f1f2e;font:500 38px g;letter-spacing:-.035em;color:#102638}}#root,section{{width:1920px;height:1080px;position:absolute;overflow:hidden}}section{{visibility:hidden;background:#faf8f2;display:flex;align-items:center;justify-content:center;flex-direction:column}}
h1,h2,p{{margin:0}}h1{{font-size:121px;font-weight:530;letter-spacing:-.067em;line-height:1.02}}i{{font:400 1.16em/0.9 s;letter-spacing:-.025em;color:#b04b2a}}b{{font-weight:590}}.dark{{background:#0d2f47;color:#fff9ed}}.dark i{{color:#faf8f2}}
.tag,.num,.sub{{font:600 24px g;letter-spacing:4px;text-transform:uppercase}}.tag{{position:absolute;left:94px;top:68px;display:flex;align-items:center;gap:22px}}.mark{{width:58px;filter:brightness(0) saturate(100%) invert(22%) sepia(40%) saturate(1100%) hue-rotate(165deg)}}.dark .mark{{filter:none}}.num{{position:absolute;right:94px;top:70px;letter-spacing:2px;opacity:.77}}.sub{{font-size:26px;letter-spacing:3px}}
.cards{{display:flex;gap:28px;justify-content:center}}.card{{width:436px;height:466px;border-radius:24px;box-shadow:0 26px 48px #001e3013;background:#fff;color:#102638;position:relative;display:flex;align-items:center;justify-content:center;flex-direction:column;border:1px solid #1338521f}}.card .sub{{position:absolute;top:38px}}.big{{font:400 280px/.98 s;letter-spacing:-.055em}}.card p{{position:absolute;bottom:38px;font-size:33px}}.accent{{background:#faf8f2}}.label{{border:2px solid currentColor;border-radius:100px;padding:9px 28px;font-size:28px;letter-spacing:-.01em}}
.pan{{position:relative;overflow:hidden;border-radius:21px;background:#faf8f2;box-shadow:0 26px 82px #00152624;border:1px solid #10263818;flex-shrink:0}}.pan img{{position:absolute;width:100%;left:0;top:0;transform-origin:0 0}}.spread{{display:flex;width:1720px;align-items:center;justify-content:space-between;gap:45px;margin-top:46px}}.spread h1{{font-size:97px;max-width:705px}}.copy{{display:flex;flex-direction:column;gap:35px;align-items:flex-start}}.copy p{{max-width:587px;line-height:1.25;font-weight:430;font-size:39px;letter-spacing:-.025em}}.hero{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}.tint{{position:absolute;inset:0;background:linear-gradient(90deg,#082840ef,#08284022)}}.front{{position:relative;z-index:1}}.strip{{position:absolute;bottom:74px;left:95px;right:95px;display:flex;align-items:center;justify-content:space-between;font-size:30px;letter-spacing:-.01em}}.dot{{display:inline-block;background:#b04b2a;width:12px;height:12px;border-radius:50%;margin:0 16px 3px 0}}.dark .dot{{background:#faf8f2}}
.rail{{height:4px;background:currentColor;opacity:.4;width:114px;transform-origin:left}}.nodes{{display:flex;align-items:center;justify-content:center;gap:18px;margin-top:100px}}.node{{width:386px;height:258px;border-radius:22px;background:#fff;display:grid;place-content:center;text-align:center;font-size:47px;gap:22px;box-shadow:0 15px 48px #0e2b3f16}}.symbol{{font-size:78px;line-height:1}}.stamp{{position:absolute;right:0;bottom:0;background:#faf8f2;padding:18px 38px;border-radius:70px;color:#102638;font-weight:600;transform:rotate(-5deg)}}.curtain{{position:absolute;inset:0;z-index:500;background:#ffdca8;transform:scaleX(0);transform-origin:left}}.line{{height:1px;background:currentColor;opacity:.3;width:100%}}
/* Spotlight focus overlay inside browser viewport */
.spot{{position:absolute;z-index:40;border-radius:18px;border:4px solid #ac4027;box-shadow:0 0 0 2200px rgba(10,25,38,.36),0 18px 44px rgba(10,25,38,.28);pointer-events:none}}
.spot-tag{{position:absolute;top:-24px;right:20px;background:#ac4027;color:#faf8f2;font:600 25px g;letter-spacing:-.015em;padding:9px 24px;border-radius:999px;white-space:nowrap;box-shadow:0 8px 24px rgba(15,31,46,.35)}}
/* Architecture + Connects With slide */
.techGrid{{position:absolute;inset:0;z-index:1;background-image:radial-gradient(rgba(168,212,232,.18) 1.2px,transparent 1.2px);background-size:34px 34px;opacity:.55}}
.techGlow{{position:absolute;inset:0;z-index:1;background:radial-gradient(ellipse 68% 48% at 50% 24%,rgba(56,152,204,.28),transparent 72%),radial-gradient(ellipse 46% 36% at 82% 82%,rgba(172,64,39,.18),transparent 70%)}}
.techWrap{{position:relative;z-index:2;width:1680px;display:flex;flex-direction:column;gap:32px}}
.techTop{{display:flex;align-items:center;justify-content:space-between}}
.techTitle{{font-size:100px;font-weight:530;letter-spacing:-.055em;color:#faf8f2}}
.techTitle i{{color:#a8d4e8;font-style:normal}}
.pillars{{display:grid;grid-template-columns:repeat(3,1fr);gap:26px}}
.pillar{{background:linear-gradient(165deg,rgba(15,36,54,.84),rgba(10,24,38,.78));border:1px solid rgba(168,212,232,.26);border-top:2px solid #7ec2e0;border-radius:22px;padding:34px 32px;backdrop-filter:blur(10px);box-shadow:0 24px 60px rgba(4,14,24,.45);display:flex;flex-direction:column;gap:14px}}
.pillar .pnum{{font:600 18px g;letter-spacing:2.4px;color:#8ad0ee}}
.pillar h2{{font-size:38px;font-weight:560;letter-spacing:-.035em;color:#faf8f2}}
.pillar p{{font-size:26px;line-height:1.36;color:#cfe2ec;font-weight:420}}
.connBox{{display:flex;flex-direction:column;gap:16px;background:rgba(10,25,38,.82);border:1px solid rgba(250,248,242,.22);border-radius:22px;padding:24px 30px}}
.connRow{{display:flex;align-items:center;gap:16px;flex-wrap:nowrap}}
.connPlanned{{padding-top:14px;border-top:1px solid rgba(250,248,242,.12)}}
.connLabel{{font:600 20px g;letter-spacing:2.2px;text-transform:uppercase;color:#a8d4e8;min-width:215px}}
.connChip{{display:flex;align-items:center;gap:12px;background:rgba(255,255,255,.10);border:1px solid rgba(255,255,255,.18);padding:11px 20px;border-radius:14px;font-size:25px;font-weight:530;color:#faf8f2;white-space:nowrap}}
.connChip.small{{background:rgba(255,255,255,.05);border-color:rgba(255,255,255,.12);padding:9px 17px;font-size:23px;color:#d3e4ec}}
.connNote{{margin-left:auto;font-size:22px;color:#a8d4e8;opacity:.92;white-space:nowrap}}
</style><link rel="stylesheet" href="style.css"><body><main id="root" data-composition-id="main" data-width="1920" data-height="1080" data-start="0" data-duration="{TOTAL_SEC:.4f}" data-fps="30"></main>
<script>
const root=document.querySelector('#root'),tl=gsap.timeline({{paused:true}});window.__timelines={{main:tl}}
const mark='<img class="mark" src="logo.png">',bg='<img class="hero" src="mountain.png"><div class="tint"></div>'
const cards=(end=false)=>'<div class="cards">'+['A','B','C'].map((k,i)=>'<div class="card '+(end&&i===0?'accent':'')+'"><div class="sub">Candidate '+k+'</div><div class="big" style="'+(end?'font-size:88px;letter-spacing:-.045em;margin:-8px 0 0':'font-size:185px;margin:-10px 0 0')+'">'+(end?['Clear','Review','Flagged'][i]:'✓')+'</div><p>'+(end?['Fixed a real bug','Timing mismatch','Same commit × 3'][i]:'Requirements met')+'</p></div>').join('')+'</div>'
let sc,t;function scene(start,end,title,html,dark=false,corner='Fieldmark   /   Demo'){{
 sc=document.createElement('section');root.append(sc);t=start;sc.className=dark?'dark':'';sc.innerHTML=html+(title?'<div class="tag">'+mark+'<span class="wordmark">Fieldmark</span><span class="chapter">'+title+'</span>'+'</div><div class="num">'+corner+'</div>':'')
 if([{S("histories")},{S("candC_flag")},{S("cf_graph")},{S("rolemap")},{S("summit")}].some(x=>Math.abs(start-x)<.02)) sc.classList.add('ocean')
 if(Math.abs(start-{S("rewind")})<.02||Math.abs(start-{S("cf_jump")})<.02) sc.classList.add('dark','rust')
 if(Math.abs(start-{S("histories")})<.02||Math.abs(start-{S("card_lang")})<.02) sc.classList.add('dark','dawn')
 if([{S("rewind")},{S("histories")},{S("cf_jump")},{S("jev")}].some(x=>Math.abs(start-x)<.02)){{
  const wave='<svg class="wave" viewBox="0 0 1920 1080">'+Array.from({{length:40}},(_,i)=>'<path d="M-310 '+(676+10*i)+' Q120 '+(257+i*15)+' 600 '+(740+i*8)+' T1510 '+(574+i*9)+' T2350 '+(817+i*6)+'" fill="none" stroke="'+(sc.classList.contains('dark')?'#faf8f2':'#124d70')+'" stroke-width="1.5"/>').join('')+'</svg>'
  sc.insertAdjacentHTML('beforeend',wave);tl.fromTo(sc.querySelector('.wave'),{{x:-110,scale:1.21}},{{x:112,scale:1.25,duration:Math.min(2.85,end-start),ease:'power2.out'}},start)
 }}
 tl.set(sc,{{visibility:'visible'}},start).set(sc,{{visibility:'hidden'}},end)
}}
function enter(sel,at=0,props={{y:56}},dur=.62,stagger=.1){{const els=sc.querySelectorAll(sel);if(els.length)tl.from(els,{{...props,opacity:0,duration:dur,ease:'power3.out',stagger}},t+at)}}
function go(sel,at,props,dur,ease='power3.inOut'){{tl.to(sc.querySelectorAll(sel),{{...props,duration:dur,ease}},t+at)}}
function pan(f,w,h,z=1,x=.5,y=.5){{let W=w*z,H=W*9/16;return '<div class="pan" style="width:'+w+'px;height:'+h+'px"><img src="shots/'+f+'.png" style="width:'+W+'px;left:'+(w/2-x*W)+'px;top:'+(h/2-y*H)+'px"></div>'}}
function foot(a,b){{sc.insertAdjacentHTML('beforeend','<div class="strip"><span><span class="dot"></span>'+a+'</span><span>'+b+'</span></div>')}}
const stage='<div class="stage"><img src="scenery.png"></div>'
function web(a,b,title,desc,name,bar,z=1,x=.5,y=0,h=778,w=1700){{
 let sw=z*w,top=-y*sw
 scene(a,b,'',stage+'<div class="head"><h1>'+mark+title+'</h1><small>'+desc+'</small></div><div class="frame" style="width:'+w+'px;height:'+h+'px"><div class="window">'+bar+'</div><div class="viewport"><img class="pic" src="shots/'+name+'.png" style="width:'+sw+'px;left:'+(w/2-x*sw)+'px;top:'+top+'px"></div></div>',true)
 enter('.head>*',.07,{{y:26}},.5,.1);enter('.frame',0,{{scale:.935,y:42,rotationX:6}},.6)
}}
function focus(x,y,w,h,at,label=''){{
 const vp=sc.querySelector('.viewport')
 const box=document.createElement('div')
 box.className='spot'
 box.style.cssText='left:'+x+'px;top:'+y+'px;width:'+w+'px;height:'+h+'px'
 if(label) box.innerHTML='<div class="spot-tag">'+label+'</div>'
 vp.append(box)
 tl.fromTo(box,{{opacity:0,scale:.97}},{{opacity:1,scale:1,duration:.42,ease:'power3.out'}},t+at)
}}
function replacePhoto(name,at,z,x,y){{
 const frame=sc.querySelector('.viewport'),w=parseInt(sc.querySelector('.frame').style.width),sw=w*z
 let img=document.createElement('img');img.className='pic swap';img.src='shots/'+name+'.png';img.style.cssText='width:'+sw+'px;left:'+(w/2-x*sw)+'px;top:'+(-y*sw)+'px'
 frame.append(img);tl.from(img,{{opacity:0,duration:.14}},t+at)
}}
function reveal(at,txt){{
 sc.insertAdjacentHTML('beforeend','<div class="stamp" style="font-size:35px;color:#faf8f2;background:#ac4027;bottom:82px;right:95px;z-index:2;box-shadow:0 15px 44px #0f1f2e49">'+txt+'</div>')
 enter('.stamp',at,{{scale:1.5,rotation:8}},.38)
}}
function pointer(dx,dy,arrive){{
 const el=document.createElement('div')
 el.style.cssText='position:absolute;z-index:55;left:'+dx+'px;top:'+dy+'px;width:56px;height:70px;filter:drop-shadow(0 2px 4px #0a1a3755)'
 el.innerHTML='<svg viewBox="0 0 54 64"><path d="M5 4L45 34 28 36 39 54 29 60 18 40 6 54Z" fill="#132443" stroke="white" stroke-width="4" stroke-linejoin="round"/></svg>'
 sc.append(el)
 tl.from(el,{{x:325,y:162,opacity:0,duration:.72,ease:'power2.inOut'}},arrive-.72)
 tl.to(el,{{scale:.76,transformOrigin:'0 0',yoyo:true,repeat:1,duration:.1}},arrive)
 const ripple=document.createElement('div')
 ripple.style.cssText='position:absolute;z-index:54;border:4px solid #124d70;border-radius:50%;width:124px;height:124px;left:'+(dx-57)+'px;top:'+(dy-57)+'px;opacity:0'
 sc.append(ripple)
 tl.fromTo(ripple,{{opacity:1,scale:0}},{{scale:1,opacity:0,duration:.45,immediateRender:false}},arrive)
}}

// 0. Hook
scene(0,{HOOK_END:.4f},'','<video muted class="hero" data-start="0" data-duration="7.033" data-track-index="1" id="hook" src="hook.mp4"></video>',true)

// 1. Smooth real-world hiring dilemma
scene({S("dilemma")},{E("dilemma")},'One interview left',bg+'<div class="sub" style="margin-bottom:20px;font-size:30px;letter-spacing:.01em;opacity:.9">All three solved the OA &nbsp;·&nbsp; All three match the JD</div><div style="margin-bottom:46px"><h1 style="font-size:108px">Who gets <i>the interview?</i></h1></div>'+cards(),true);sc.classList.add('cinema');go('.hero',0,{{scale:1.18,x:-46}},{D("dilemma")},'none')
enter('h1',.12,{{y:30}},.75);enter('.card',.55,{{y:220,rotationY:48,rotationX:-14,rotationZ:6}},.68,.55);go('.card:first-child',2.4,{{rotationZ:-5,y:28}},.85);go('.card:last-child',2.4,{{rotationZ:5,y:28}},.85);go('.card:nth-child(2)',3.2,{{scale:1.07,y:-4}},.6);go('.cards',4.8,{{scale:1.05}},{round(max(1.5,D("dilemma")-5.0),3)},'sine.inOut');foot('On paper, they look identical.','One interview slot left')

// 2. Rewind bridge
scene({S("rewind")},{E("rewind")},'','<div class="rewind">‹‹‹  OA  ·  JD  ·  RÉSUMÉ  ‹‹‹</div><div class="front"><h1>Before you guess…</h1></div><div class="front" style="margin-top:24px"><h1><i>let’s rewind.</i></h1></div>',true)
go('.rewind',0,{{x:680}},{D("rewind")},'power3.in');enter('.front:nth-child(2)',0,{{x:140}});enter('.front:nth-child(3)',.82,{{x:-220}});go('.front',{round(max(.8,D("rewind")-.36),3)},{{x:-1650}},.36,'power3.in')

// 3. Explain Fieldmark + Tech Flex (Agentic x OSINT x Jev + Connects With Logos) + Consent
scene({S("home")},{E("home")},'','<img class="hero" src="shots/home.png">',true)
go('.hero',0,{{scale:1.07,x:40}},{D("home")},'sine.inOut')

scene({S("tech")},{E("tech")},'',{json.dumps(tech_html)},true)
enter('.techTop',.04,{{y:24}},.5);enter('.techTitle',.12,{{y:36}},.6);enter('.pillar',.35,{{y:56}},.58,.42);enter('.connBox',2.3,{{y:42}},.55);enter('.connChip',2.55,{{scale:.88,y:16}},.36,.09)

web({S("sources")},{E("sources")},'You choose the sources.','Candidate consent first','sources','Fieldmark   /   New collection',1.39,.50,.09)
replacePhoto('consent',{round(D("sources")*.35,3)},1.39,.50,.09)
focus(60,192,1580,505,{round(D("sources")*.45,3)},'Candidate picks exact accounts')

web({S("histories")},{E("histories")},'Now watch those three finalists.','Demo work sessions','sharing','Fieldmark   /   Candidate workspace',1.40,.5,.084)
go('.pic',.85,{{y:-318}},1.05)

// 4. Uncovering with clear spotlights!
web({S("candA")},{E("candA")},'Candidate A · Real debugging','A change that fixed a failing test','trail','Fieldmark   /   Skills &amp; evidence',1.42,.5,.021)
go('.pic',.65,{{y:-540}},.85)
focus(42,226,795,452,1.55,'Debugging Level 2 / 4 · Verified trail')
reveal({round(vo_start["a2"]-S("candA"),3)},'Fail  →  Fix  →  Pass')

web({S("candB")},{E("candB")},'Candidate B · Timing gap','14 logged passes   /   Activity check','moreterrace','Fieldmark   /   Evidence report',1.39,.5,.005)
focus(45,118,1610,378,1.55,'10 min claimed vs 6 min actual')

web({S("review")},{E("review")},'A second look.','Human review   /   Never auto-rejected','review','Fieldmark   /   Review desk',1.42,.5,.02)
go('.pic',.6,{{y:-130}},.75)
focus(642,84,995,512,1.45,'Sent to human reviewer')

scene({S("candC_intro")},{E("candC_intro")},'Candidate C','<h1>Three pull requests<i>?</i></h1><div class="nodes">'+[1,2,3].map(n=>'<div class="node" style="width:425px"><div class="sub">PR #0'+n+'</div><div class="same" style="color:#a22e1f">Same commit</div></div>').join('')+'</div>')
enter('h1');enter('.node',.25,{{x:120}},.5,.28);enter('.same',{round(max(1.2,D("candC_intro")-1.35),3)},{{y:30}},.38,.1)

web({S("candC_flag")},{E("candC_flag")},'Same commit. Three PRs.','Candidate C   /   Submitted 1m apart','moreridge','Fieldmark   /   Integrity checks',1.41,.50,.028)
focus(45,62,1610,380,.55,'Identical commit pushed 3× · 1 min apart')
reveal({round(max(1.0,D("candC_flag")-1.35),3)},'Flagged')

scene({S("summary3")},{E("summary3")},'Three different stories','<div class="cards">'+['summit','terrace','ridge'].map((f,i)=>'<div style="text-align:center"><p style="margin-bottom:22px;font-size:48px">'+['Clear','Review','Flagged'][i]+'</p>'+pan(f,555,420,1.63,.5,.477)+'</div>').join('')+'</div>')
enter('.cards>div',0,{{y:125,rotation:-4}},.52,.16);foot('Identical on paper','One clear hire   ·   One review   ·   One flag')

// 5. Public work: GitHub OSINT + Codeforces
scene({S("gh_grid")},{E("gh_grid")},'',stage+'<div class="sourceMark"><img style="width:80px" src="shots/gh.svg">GitHub<span class="badge">Public contribution graph</span></div><div class="plane" style="background:#0d1117;padding:44px 34px;border:1px solid #5b7080"><img class="calendar" style="width:1510px;display:block" src="shots/github-platform.png"></div><div style="position:relative;width:1560px;height:116px;margin-top:61px"><h1 style="font-size:89px;position:absolute" class="countLine">1,000 green squares?</h1><h1 style="font-size:89px;position:absolute" class="changed">What actually changed?</h1></div>',true)
enter('.sourceMark');enter('.plane',.1,{{scale:.92}});enter('.calendar',.31,{{clipPath:'inset(0 100% 0 0)'}},1.55)
enter('.countLine',.04,{{y:40}});go('.countLine',{round(D("gh_grid")*.58,3)},{{opacity:0,y:-40}},.3);enter('.changed',{round(D("gh_grid")*.62,3)},{{y:52}});go('.plane',{round(D("gh_grid")*.62,3)},{{scale:1.065}},1.8,'sine.inOut')

scene({S("gh_osint")},{E("gh_osint")},'',stage+'<div class="spread" style="justify-content:space-evenly"><div class="copy" style="width:785px"><div style="display:flex;align-items:center;gap:16px">'+mark+'Fieldmark   /   GitHub OSINT</div><h1>Agentic checks</h1><div>'+['Untouched forks','Bursts of tiny commits','Self-merged pull requests'].map((v,i)=>'<div class="rule"><strong>0'+(i+1)+'</strong>'+v+'</div>').join('')+'</div></div><img class="plane" style="width:624px" src="shots/github.png"></div>',true)
enter('.plane',0,{{x:100}});enter('.copy>*',.04);enter('.rule',.25,{{x:-70}},.45,.55)

scene({S("cf_graph")},{E("cf_graph")},'',stage+'<div class="sourceMark" style="margin-bottom:24px">{CF_SVG}Codeforces<span class="badge">Public rating history</span></div><div class="plane" style="background:white;padding:28px 40px;position:relative"><img style="display:block;width:1500px;" src="shots/cf-platform.png"><div class="graph-shine" style="position:absolute;inset:0;background:linear-gradient(108deg,transparent 35%,#fff4 48%,transparent 61%);transform:translateX(-115%)"></div></div><div style="margin-top:44px;font-size:47px;letter-spacing:-.04em">How did the rating change across contests?</div>',true)
enter('.sourceMark');enter('.plane',0,{{y:86,scale:.93}});go('.graph-shine',.27,{{x:1760}},1.68,'sine.inOut');go('.plane',1.95,{{scale:1.075}},1.6)

scene({S("cf_jump")},{E("cf_jump")},'Human in the loop','<div style="position:relative;width:1580px"><div style="font-size:69px;margin-bottom:45px">1,200  →  1,650</div><h1 style="font-size:117px">“What changed<br>in that contest?”</h1><p style="margin-top:60px;font-size:42px">A smart question for the interview.</p></div>',true,'Separate example   /   +450 points')
sc.classList.add('rust');enter('h1',0,{{x:-74}});enter('p',1.5,{{y:50}})

// 6. Unified report + Jev role matching (with spotlights!)
web({S("report")},{E("report")},'One clear evidence report.','42 verified records','fullsite','Fieldmark   /   Evidence report',1.435,.5,.045)
focus(45,232,1610,232,.65,'81 Skill depth · 100 Authenticity')

web({S("jev")},{E("jev")},'Jev decision model','Job description  →  Skill priorities','jev','Fieldmark   /   Create role',1.42,.50,.246)
go('.pic',1.2,{{y:-380}},.95)
focus(722,85,928,530,1.8,'JD mapped to editable skill rubric')

web({S("rolemap")},{E("rolemap")},'Where each point came from','Fixed rules   /   Zero black box','map','Fieldmark   /   Role match',1.48,.5,0)
focus(55,65,1590,605,.85,'91.7 / 100 · Every point traceable')

// 7. Signed card + Hindi + Tamper check
web({S("card_lang")},{E("card_lang")},'One card. Two languages.','English   /   हिन्दी','summit','Fieldmark   /   Public verification',1.56,.5,.065)
replacePhoto('hindi',{round(D("card_lang")*.68,3)},1.56,.5,.065);pointer(1611,365,{round(S("card_lang")+D("card_lang")*.65,3)})

web({S("card_sig")},{E("card_sig")},'Signature verified','Local browser check   /   1.03 s','summit','Fieldmark   /   Signed by Fieldmark',1.56,.5,.129)
focus(75,52,1550,235,.7,'Verified locally in browser')

web({S("tamper")},{E("tamper")},'Change one byte.','Original signature   /   Modified copy','change','Fieldmark   /   Tamper check',1.58,.5,.292)
pointer(449,821,{round(E("tamper")-.48,3)})

web({S("rejected")},{E("rejected")},'Rejected.','The original stays intact.','failed','Fieldmark   /   Verification failed',1.55,.5,.044,726,1650)

web({S("proves")},{E("proves")},'What does the signature prove?','Integrity  +  linked evidence','summit','Fieldmark   /   What this record proves',1.56,.5,.291)

// 8. Blind search + selective disclosure + revoke (with spotlights!)
web({S("search")},{E("search")},'Search by skill.','Name and college stay hidden','typed','Fieldmark   /   Hiring console',1.46,.5,.148)
pointer(1663,410,{round(S("search")+1.1,3)})
replacePhoto('filtered',1.22,1.46,.50,.148)
go('.swap',1.65,{{y:-295}},.66)
focus(55,258,1590,376,2.2,'Anonymous IDs · College hidden')

web({S("summit")},{E("summit")},'Summit only.','Name and college   /   One recipient','visible','Fieldmark   /   Identity disclosure',1.54,.5,.345,615)
focus(55,392,1590,152,.75,'Revealed to Summit Systems only')
reveal({round(D("summit")*.62,3)},'Orbit Works   /   Access denied')

web({S("revoke")},{E("revoke")},'Take access back.','Candidate control','sharing','Fieldmark   /   Sharing',1.46,.5,.165,626)
pointer(379,700,{round(S("revoke")+.9,3)})
replacePhoto('closed',1.02,1.46,.5,.348)
reveal(1.4,'Access revoked')

// 9. Smooth closing payoff
scene({S("end_pick")},{E("end_pick")},'One interview left',bg+'<h1 style="margin-bottom:62px">Who gets <i>the interview?</i></h1>'+cards(true),true);sc.classList.add('cinema');go('.hero',0,{{scale:1.11}},{D("end_pick")},'none')
enter('h1',.12);enter('.card',.35,{{y:125}},.6,.15);go('.card:first-child',{round(vo_start["e2"]-S("end_pick"),3)},{{scale:1.13,x:45,y:-10}},.65);go('.card:not(:first-child)',{round(vo_start["e2"]-S("end_pick"),3)},{{opacity:.64,x:93}},.62);foot('Candidate A','Bug found   →   Fixed   →   Verified')

scene({S("end_priv")},{E("end_priv")},'',bg+'<div class="front" style="width:1610px"><h1 style="font-size:136px">And the college?<br><i>Still private.</i></h1></div>',true)
enter('.front',0,{{y:44}});go('.hero',0,{{scale:1.08}},{D("end_priv")},'none')

scene({S("end_brand")},{E("end_brand")},'','<img class="hero" src="mountain.png"><div class="tint" style="background:linear-gradient(#0f1f2ec9,#0f1f2e77)"></div><div class="front" style="display:flex;gap:34px;align-items:center"><img src="logo.png" style="width:179px"><h1 style="font-size:155px">Fieldmark</h1></div><div class="front" style="font:500 78px g;letter-spacing:-.055em;margin-top:23px;color:#faf8f2">Let the work go first.</div>',true)
enter('.front',.08,{{y:55}},.68,.72);go('.hero',0,{{scale:1.09}},{D("end_brand")},'none')

for(let a of {json.dumps(curtains)}){{let c=document.createElement('div');c.className='curtain';root.append(c);tl.to(c,{{scaleX:1,duration:.21,ease:'power2.in'}},a-.21).set(c,{{transformOrigin:'right'}},a).to(c,{{scaleX:0,duration:.32,ease:'power3.out'}},a)}}
tl.to(root,{{opacity:0,duration:.42}},{round(TOTAL_SEC-0.42,4)})
</script></body></html>
"""

Path("film/index.html").write_text(html)
print("Wrote film/index.html")

# Build mix.wav & Fieldmark.srt
def ix(sec): return int(round(sec * SR))
def wav_read(p):
    with wave.open(str(p)) as r:
        assert r.getframerate() == SR
        return np.frombuffer(r.readframes(r.getnframes()), "<i2").reshape((-1, 2)).astype("f") / 32768
def db(x): return 10 ** (x / 20)
def env(a, pts):
    for (l, g), (r, h) in zip(pts, pts[1:]):
        i0, i1 = max(0, ix(l)), min(len(a), ix(r))
        if i1 > i0:
            a[i0:i1] *= np.linspace(g, h, i1 - i0, dtype="f")[:, None]
    return a
def fade(a, b=0.03, e=0.06):
    d = len(a) / SR
    b = min(b, d / 3); e = min(e, d / 3)
    return env(a, [(0, 0), (b, 1), (d - e, 1), (d, 0)])
def at(track, sec, clip):
    i0 = ix(sec)
    if i0 < 0 or i0 >= len(track): return
    n = min(len(clip), len(track) - i0)
    track[i0:i0 + n] += clip[:n]

mix = np.zeros((ix(TOTAL_SEC), 2), "f")
for ev in vo_events:
    raw = wav_read(Path("vo_v6") / f"{ev['id']}.wav")
    active = raw[(raw ** 2).mean(1) > 1e-6]
    rms = float((active ** 2).mean() ** 0.5) if len(active) else 1e-4
    gain = db(-19.5) / rms
    at(mix, ev["start"], fade(raw * gain, 0.015, 0.03))

def stamp(sec):
    n = round(sec * 1000)
    return "%02d:%02d:%02d,%03d" % (n // 3600000, n // 60000 % 60, n // 1000 % 60, n % 1000)

captions = []
for ev in sorted(vo_events, key=lambda x: x["start"]):
    line = ev["text"]
    if len(line) > 46:
        poss = [j for j, x in enumerate(line) if x == " "]
        if poss:
            k = min(poss, key=lambda j: abs(j - len(line) / 2) - (6 if line[j - 1] in ",.?—:" else 0))
            line = line[:k] + "\n" + line[k + 1:]
    captions.append(f"{len(captions)+1}\n{stamp(ev['start'])} --> {stamp(ev['end'])}\n{line}\n")
Path("Fieldmark.srt").write_text("\n".join(captions))
print(f"Wrote Fieldmark.srt ({len(captions)} cues)")

music = wav_read("music.wav")
bed = np.zeros_like(mix)
at(bed, 0.0, fade(music[ix(103.6):ix(110.64)].copy(), 0.025, 0.35))
d_end = S("home")
at(bed, 7.0, fade(music[ix(0.0):ix(min(15.5, d_end - 7.0 + 0.35))].copy(), 0.12, 0.35))
body_start = S("home") - 0.15
end_start = S("end_pick")
body_len = (end_start - body_start) + 0.25
if body_len <= 78.0:
    at(bed, body_start, fade(music[ix(16.0):ix(16.0 + body_len)].copy(), 0.18, 0.40))
else:
    first_len = 74.0
    rem = body_len - first_len + 0.40
    at(bed, body_start, fade(music[ix(16.0):ix(16.0 + first_len)].copy(), 0.18, 0.40))
    at(bed, body_start + first_len - 0.40, fade(music[ix(24.0):ix(24.0 + rem)].copy(), 0.40, 0.40))
tail_dur = TOTAL_SEC - (end_start - 0.20)
m_tail_start = max(60.0, 112.0 - tail_dur)
at(bed, end_start - 0.20, fade(music[ix(m_tail_start):ix(112.0)].copy(), 0.40, 1.60))

rej_s, rej_e = S("rejected"), E("rejected")
pts = [
    (0.0, 0.65), (3.95, 0.62), (4.25, 0.25), (6.85, 0.25),
    (7.05, 1.65), (7.80, 1.15), (S("rewind") - 0.1, 0.85),
    (S("home") - 0.05, 0.55), (S("home") + 0.25, 0.22),
    (S("tech") + 0.20, 0.26), (E("tech") - 0.20, 0.26), (S("sources") + 0.20, 0.22),
    (S("summary3") - 0.15, 0.22), (S("summary3") + 0.25, 0.42),
    (E("summary3") - 0.20, 0.42), (S("gh_grid") + 0.20, 0.22),
    (rej_s - 0.55, 0.22), (rej_s - 0.20, 0.02), (rej_s + 0.05, 0.0),
    (rej_e - 0.25, 0.0), (rej_e + 0.45, 0.22),
    (S("revoke") + 0.2, 0.22), (E("revoke") - 0.45, 0.45),
    (S("end_pick") + 0.45, 0.30), (S("end_priv") - 0.1, 0.32),
    (S("end_brand") - 0.2, 0.42), (S("end_brand") + 0.4, 0.26),
    (vo_end["e4"] + 0.1, 0.26), (vo_end["e4"] + 0.55, 0.68),
    (TOTAL_SEC - 0.05, 0.45),
]
clean_pts = []
for p_t, p_g in pts:
    p_t = max(0.0, min(TOTAL_SEC, p_t))
    if not clean_pts or p_t > clean_pts[-1][0] + 0.01:
        clean_pts.append((p_t, p_g))
env(bed, clean_pts)
mix += bed
del music, bed

def cue(f, ts, g):
    x = np.frombuffer(
        sp.check_output(["ffmpeg", "-loglevel", "error", "-threads", "1", "-i", f"sfx/{f}.mp3", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-"]),
        "<f",
    ).reshape(-1, 2)
    x = fade(x * db(g) / np.max(abs(x)), 0.001, 0.04)
    for t_c in ts:
        at(mix, t_c, x)

cue("click-soft", [j / 30 for j in [0,2,4,6,8,10,12,14,16,19,22,25,29,33,37,42,47,52,58,65,72,80,89,98,109,120,133,146,161,177]], -17)
cue("click", [
    S("dilemma") + 0.65, S("dilemma") + 1.20, S("dilemma") + 1.75,
    S("sources") + D("sources") * 0.35,
    S("candC_intro") + 0.28, S("candC_intro") + 0.56, S("candC_intro") + 0.84,
    S("card_lang") + D("card_lang") * 0.65,
    E("tamper") - 0.48,
    S("search") + 1.10,
    S("revoke") + 0.90,
    vo_start["e2"],
], -18)
cue("impact-bass-1", [0.01, S("dilemma") + 3.25, S("tech") + 0.12, S("gh_grid") + 0.02, S("rejected") - 0.03, S("end_brand") - 0.02], -20)
cue("whoosh-short", [1.95, 6.86, S("rewind") - 0.12] + [c - 0.18 for c in curtains], -24)
cue("whoosh", [0.10, 4.15, S("candC_flag") - 0.15, S("proves") - 0.15, S("end_brand") - 0.55], -22)
cue("ping", [vo_start["a2"], S("tech") + 2.65, S("cf_graph") + 1.2, S("card_sig") + 0.5, S("summit") + D("summit") * 0.62], -24)
cue("error", [S("rejected") + 0.04], -19)
cue("chime", [5.88, S("end_brand") + 0.65], -25)

out = np.tanh(mix)
with wave.open("mix.wav", "wb") as w:
    w.setparams((2, 2, SR, 0, "NONE", ""))
    w.writeframes((np.clip(out, -0.999, 0.999) * 32767).astype("<i2").tobytes())
print("Wrote mix.wav")

spans = [(0, HOOK_FRAMES)]
cur_f = HOOK_FRAMES
while cur_f < TOTAL_FRAMES:
    nxt = min(TOTAL_FRAMES, cur_f + 560)
    if TOTAL_FRAMES - nxt < 180 and nxt < TOTAL_FRAMES:
        nxt = TOTAL_FRAMES
    spans.append((cur_f, nxt))
    cur_f = nxt
Path("vo_v6/spans.json").write_text(json.dumps(spans))
print("SPANS:", " ".join(f"{a}-{b}" for a, b in spans[1:]))
