"""Presentation only: styles and HTML snippets. All report text is escaped."""
from html import escape

# type: (symbol, Font Awesome marker icon, marker color)
HAZARDS = {
    "flooding": ("🌊", "tint", "cadetblue"),
    "blockade": ("⛔", "ban", "red"),
    "fallen tree": ("🌳", "tree", "darkgreen"),
    "bridge damage": ("🌉", "road", "darkred"),
    "road obstruction": ("🪨", "cubes", "orange"),
    "landslide": ("⛰️", "exclamation-triangle", "orange"),
    "fighting": ("⚠️", "exclamation-circle", "darkred"),
}
OTHER = ("📍", "map-marker", "red")

CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800&family=Source+Sans+3:wght@400;600;700&display=swap');
:root{--forest:#0F2E24;--emerald:#17694B;--sage:#B9CDBB;--amber:#E9A23B;--champagne:#F5E6C4;--coral:#B94A32;--ivory:#FBF8F0;--ink:#1E2725}
html,body,.stApp,input,textarea,button{font-family:'Source Sans 3',system-ui,sans-serif}
h1,h2,h3{font-family:'Bricolage Grotesque','Source Sans 3',sans-serif!important;color:var(--forest);letter-spacing:-.015em}
.stApp{background:radial-gradient(70rem 30rem at 100% 0,#F5E6C4aa,transparent 70%),var(--ivory)}
.block-container{max-width:1180px;padding-top:3.5rem}
[data-testid="stSidebar"]{background:linear-gradient(170deg,#1E2725,#0F2E24 60%,#17533D)}
[data-testid="stSidebar"] :is(h2,h3,p,label,span){color:var(--ivory)}
[data-testid="stSidebar"] input{color:var(--ink)}
.nav a{display:block;padding:.55rem .8rem;margin:.15rem 0;color:var(--ivory)!important;text-decoration:none;border-left:3px solid transparent;transition:.2s}
.nav a:hover,.nav a:focus-visible{background:linear-gradient(90deg,#E9A23B40,transparent);border-color:var(--amber);padding-left:1.1rem}
.hero{color:var(--ivory);padding:clamp(1.5rem,5vw,3.2rem);border-radius:6px 48px 6px 6px;
 background:repeating-radial-gradient(circle at 90% 20%,transparent 0 26px,#F5E6C41f 27px 28px),linear-gradient(120deg,#0F2E24,#17694B 55%,#5F8069,#0F2E24);
 background-size:auto,220% 100%;animation:drift 18s ease-in-out 2 alternate}
.hero h1{color:var(--ivory)!important;font-size:clamp(2rem,5vw,3.6rem);line-height:1.05;max-width:15ch;padding:0 0 .6rem}
.hero p{max-width:52ch;font-size:1.15rem}
.hero a{display:inline-block;margin-top:.6rem;padding:.75rem 1.4rem;border-radius:4px;font-weight:700;color:var(--forest)!important;text-decoration:none;background:linear-gradient(100deg,var(--amber),var(--champagne));transition:transform .15s}
.hero a:hover{transform:translateY(-2px)} .hero a:active{transform:scale(.97)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin:1rem 0;border-block:1px solid var(--sage)}
.stats div{padding:.8rem 1rem;border-left:3px solid var(--c)} .stats b{display:block;font:800 2.2rem 'Bricolage Grotesque',sans-serif;color:var(--forest)}
.row{display:flex;flex-wrap:wrap;gap:.6rem 1rem;align-items:center;padding:.65rem 0;border-bottom:1px solid #B9CDBB88}
.row span:nth-child(2){flex:1;min-width:12rem}
.badge{padding:.15rem .7rem;border-radius:99px;font-weight:700;font-size:.85rem;background:var(--champagne);color:var(--forest)}
.Verified{background:var(--emerald);color:#fff;animation:pop .5s} .Unverified{background:#F8D9A0} .Resolved{background:var(--sage)}
.empty{padding:1.2rem;border:1px dashed var(--emerald);text-align:center}
.steps{display:flex;gap:4px;margin:1rem 0} .steps span{flex:1;padding:.4rem;border-bottom:4px solid var(--sage);font-weight:600}
.steps .done{border-color:var(--emerald)} .steps .now{border-color:var(--amber)}
.stButton button{border-radius:4px;font-weight:700;min-height:2.9rem;transition:transform .15s,box-shadow .15s}
.stButton button[kind="primary"]{background:linear-gradient(105deg,#0F2E24,#17694B);border:0;color:#fff}
.stButton button:hover{transform:translateY(-2px);box-shadow:0 8px 18px #0F2E2440} .stButton button:active{transform:scale(.98)}
textarea,[data-testid="stNumberInput"] input{background:#fff!important}
[data-testid="stCheckbox"]{padding:1rem;border:2px solid var(--amber);border-radius:4px;background:var(--champagne)}
[data-testid="stMetric"]{border-left:4px solid var(--emerald);padding-left:1rem}
@keyframes drift{to{background-position:0 0,100% 0}}
@keyframes pop{from{transform:scale(.7)}to{transform:scale(1)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style>"""

NAV = '<nav class="nav"><a href="#overview" target="_self">🧭 Command center</a><a href="#report" target="_self">📝 Report a hazard</a><a href="#review" target="_self">🔎 Review and verify</a><a href="#route" target="_self">🛣️ Safe route</a></nav>'

HERO = """<div id="overview" class="hero"><h1>Know the road before the truck does.</h1>
<p>Turn a field message into a reviewed hazard and a safer route. Nothing is marked verified until you say so.</p>
<a href="#report" target="_self">Report a hazard</a></div>"""


def overview(history: list[dict]) -> str:
    count = {s: sum(h["status"] == s for h in history) for s in ("Unverified", "Verified", "Resolved")}
    stats = [("Reports this session", len(history), "#E9A23B"), ("Active, unverified", count["Unverified"], "#B94A32"),
             ("Verified by you", count["Verified"], "#17694B"), ("Reported clear", count["Resolved"], "#8FAE96")]
    html = '<div class="stats">' + "".join(f'<div style="--c:{c}"><b>{n}</b>{label}</div>' for label, n, c in stats) + "</div><h3>Recent reports</h3>"
    if not history:
        return html + '<div class="empty">No reports yet. Add a field message below to start.</div>'
    return html + "".join(
        f'<div class="row"><span>{HAZARDS.get(h["hazard"], OTHER)[0]} <b>{escape(h["hazard"].capitalize())}</b></span>'
        f'<span>{escape(h["location"])}</span><span class="badge {h["status"]}">{h["status"]}</span></div>'
        for h in reversed(history[-5:]))


def steps(current: int) -> str:
    names = ["Report", "Review", "Verify", "Route"]
    return '<div class="steps">' + "".join(
        f'<span class="{"done" if i < current else "now" if i == current else ""}">{n}</span>' for i, n in enumerate(names)) + "</div>"
