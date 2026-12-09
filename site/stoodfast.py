"""Stoodfast: the pages around the library and the ledger. Home, how we verify, for agents, AI in science and get
involved, all sharing one Apple-clean design, each with a machine-readable twin for agents.

Built by site/build.py after the findings page and the formula library (it reads what they wrote).
"""
from __future__ import annotations

import html
import json
import math
from datetime import datetime, timezone
from pathlib import Path

def E(t, quote=True):
    t = str(t).replace("(p = 0)", "(p < 0.001)").replace(" uV/K", " \u00b5V/K")
    return html.escape(t, quote)
ROOT = Path(__file__).resolve().parent.parent
BASE = "https://stoodfast.com/"
REPO = "https://github.com/mark-hallam/nullius"
LEDGER = "https://github.com/mark-hallam/nullius-ledger"
NAV = [("Library", "formulas/"), ("Map", "formulas/map.html"), ("Findings", "findings/"),
       ("AI in science", "ai-science/"), ("How we verify", "verify/"), ("For agents", "agents/"),
       ("Get involved", "get-involved/")]

CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#d2d2d7;--soft:#e8e8ed;--card:#f5f5f7;--acc:#0066cc;--ok:#1e7a34;--warn:#b25000;--hero:#fbfbfd}
@media (prefers-color-scheme:dark){:root{--bg:#000;--fg:#f5f5f7;--mut:#a1a1a6;--line:#424245;--soft:#2c2c2e;--card:#1c1c1e;--acc:#2997ff;--ok:#30d158;--warn:#ff9f0a;--hero:#0b0b0d}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;scroll-padding-top:68px}
.eq{position:relative}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
.bar{position:sticky;top:0;z-index:10;background:color-mix(in srgb,var(--bg) 80%,transparent);backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);border-bottom:1px solid var(--soft)}
.bar .in{max-width:1080px;margin:0 auto;padding:0 22px;height:52px;display:flex;align-items:center;gap:22px}
.brand{font-weight:600;font-size:19px;letter-spacing:-.01em;color:var(--fg)}.brand:hover{text-decoration:none}
.by{color:var(--mut);font-size:13px;margin-left:-12px}.by:hover{color:var(--acc)}
.nav{display:flex;gap:18px;margin-left:auto;font-size:13px;overflow-x:auto;scrollbar-width:none}.nav::-webkit-scrollbar{display:none}
.nav a{color:var(--fg);opacity:.8;white-space:nowrap}.nav a[aria-current]{opacity:1;font-weight:600}.nav a:hover{opacity:1;text-decoration:none}
main{max-width:1080px;margin:0 auto;padding:0 22px 80px}
.hero{text-align:center;padding:88px 0 56px}
.hero h1{font-size:clamp(40px,7vw,72px);line-height:1.04;letter-spacing:-.03em;margin:0 auto 18px;max-width:14em;font-weight:700}
.jump{font-size:15px!important;margin-top:22px!important}.stats a{color:inherit;text-decoration:none}.stats a:hover div{background:var(--soft)}
.hero p{font-size:clamp(19px,2.4vw,24px);line-height:1.35;color:var(--mut);max-width:34em;margin:0 auto 30px}
.cta{display:flex;gap:14px;justify-content:center;flex-wrap:wrap}
.btn{display:inline-block;padding:12px 22px;border-radius:999px;font-size:17px;font-weight:500;background:#0071e3;color:#fff}
.btn:hover{text-decoration:none;filter:brightness(1.08)}.btn.ghost{background:transparent;color:var(--acc);border:1px solid var(--acc)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin:8px 0 64px}
.stats div{height:100%;background:var(--card);border-radius:18px;padding:20px 22px}.stats b{display:block;font-size:34px;letter-spacing:-.02em}
.stats span{color:var(--mut);font-size:14px}
section{margin:0 0 72px}section>h2,.h2{font-size:clamp(28px,4vw,40px);letter-spacing:-.02em;line-height:1.1;margin:0 0 10px}
.lead{color:var(--mut);font-size:19px;max-width:40em;margin:0 0 28px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}
.hide{display:none!important}.beta{font-size:11px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--acc);border:1px solid var(--acc);border-radius:6px;padding:1px 6px;margin-left:8px;vertical-align:middle}.card,.gcard{background:var(--card);border-radius:20px;padding:24px;display:flex;flex-direction:column;gap:8px}
.gcard{color:inherit;text-decoration:none}.gcard:hover{text-decoration:none;background:var(--soft)}.gcard h3{margin:0;font-size:20px}.gcard p{margin:0;color:var(--mut)}
.card h3{margin:0;font-size:20px;letter-spacing:-.01em}.card p{margin:0;color:var(--mut)}
.big{font-size:44px;font-weight:700;letter-spacing:-.03em;color:var(--acc);line-height:1}
.tag{align-self:flex-start;font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;border:1px solid var(--line);color:var(--mut)}
.tag.ok{color:var(--ok);border-color:var(--ok)}
.steps{counter-reset:s;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:16px}
.step{background:var(--card);border-radius:20px;padding:24px}.step:before{counter-increment:s;content:counter(s);display:inline-grid;place-items:center;width:30px;height:30px;border-radius:50%;background:var(--acc);color:#fff;font-weight:600;font-size:15px;margin-bottom:10px}
.step h3{margin:0 0 6px;font-size:19px}.step p{margin:0;color:var(--mut);font-size:16px}
pre,code{font:14px/1.55 ui-monospace,SFMono-Regular,Menlo,monospace}
pre{background:var(--card);border-radius:16px;padding:18px 20px;overflow-x:auto;margin:0;white-space:pre-wrap;word-break:break-word}
.split{display:grid;grid-template-columns:1fr 1fr;gap:28px;align-items:start}@media (max-width:760px){.split{grid-template-columns:1fr}}
.list{background:var(--card);border-radius:20px;overflow:hidden}
.item{display:block;padding:18px 22px;border-top:1px solid var(--soft);color:var(--fg)}.item:first-child{border-top:0}
.item:hover{background:var(--soft);text-decoration:none}.item b{display:block;font-size:17px}.item span{color:var(--mut);font-size:15px}
.item small{display:block;color:var(--mut);font-size:13px;margin-top:4px}
.note{color:var(--mut);font-size:14px}.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;z-index:20;background:var(--bg);padding:8px 12px;border-radius:8px}.more{color:var(--acc);font-size:15px;margin-top:auto}
.menu{display:none;margin-left:auto}.menu summary{list-style:none;cursor:pointer;font-size:15px;color:var(--acc);padding:10px 4px}
.menu summary::-webkit-details-marker{display:none}
.menu .sheet{position:absolute;right:12px;top:50px;background:var(--bg);border:1px solid var(--soft);border-radius:14px;box-shadow:0 12px 40px rgba(0,0,0,.18);padding:6px;min-width:220px}
.menu .sheet a{display:block;padding:12px 14px;border-radius:10px;color:var(--fg);font-size:17px}.menu .sheet a:hover{background:var(--card);text-decoration:none}
@media (max-width:760px){.nav{display:none}.menu{display:block}.by{display:none}}
.status{font-size:12px;font-weight:600;color:var(--mut);border:1px solid var(--line);border-radius:999px;padding:1px 8px;margin-right:6px}
.copy{float:right;font:13px -apple-system,sans-serif;border:1px solid var(--line);background:var(--bg);color:var(--acc);border-radius:8px;padding:4px 10px;cursor:pointer}
footer{border-top:1px solid var(--soft);color:var(--mut);font-size:13px}footer .in{max-width:1080px;margin:0 auto;padding:26px 22px 48px;display:flex;flex-wrap:wrap;gap:10px 26px}
footer a{color:var(--mut)}
.page{padding-top:56px}.page h1{font-size:clamp(34px,5vw,52px);letter-spacing:-.03em;line-height:1.08;margin:0 0 12px}
.prose{max-width:44em}.prose h2{font-size:26px;letter-spacing:-.01em;margin:44px 0 8px}.prose p,.prose li{color:var(--fg)}
.prose ul{padding-left:22px}.prose li{margin:0 0 8px}
"""


def shell(title: str, body: str, active: str = "", depth: int = 0, desc: str = "", alt: str = "") -> str:
    up = "../" * depth
    cur = ' aria-current="page"'
    nav = "".join(f'<a href="{up}{href}"{cur if name == active else ""}>{E(name)}</a>' for name, href in NAV)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{E(title)}</title><meta name="description" '
            f'content="{E(desc)}"><meta name="color-scheme" content="light dark">{alt}<style>{CSS}</style></head><body>'
            f'<a class="skip" href="#content">Skip to content</a>'
            f'<header class="bar"><div class="in"><a class="brand" href="{up}./">Stoodfast<span class="beta">Beta</span></a><a class="by" '
            f'href="{up}verify/">verified by Nullius</a><nav class="nav" aria-label="Sections">{nav}</nav><details class="menu"><summary aria-label="Menu">Menu</summary>'
            f'<nav class="sheet" aria-label="Sections">{nav}</nav></details></div></header><main id="content">{body}</main>'
            f'<script>document.querySelectorAll(".copy").forEach(b=>b.addEventListener("click",()=>{{navigator.clipboard.writeText(b.nextElementSibling.innerText);b.textContent="Copied"}}))</script>'
            f'<footer><div class="in"><span>Stoodfast: the formulas of science, exact and verified.</span>'
            f'<a href="{up}llms.txt">llms.txt</a><a href="{up}stoodfast.json">stoodfast.json</a>'
            f'<a href="{REPO}">Nullius, the referee</a><a href="{LEDGER}">The public ledger</a>'
            f'<span>A reference, not professional advice.</span>'
            f'<span>Stoodfast is in beta. It is the work of Mark Hallam: more at '
            f'<a href="https://markhallam.com.au" rel="author">markhallam.com.au</a>.</span></div></footer></body></html>')


def header(active: str = "", depth: int = 0) -> str:
    up = "../" * depth
    cur = ' aria-current="page"'
    nav = "".join(f'<a href="{up}{href}"{cur if name == active else ""}>{E(name)}</a>' for name, href in NAV)
    return (f'<header class="bar"><div class="in"><a class="brand" href="{up}./">Stoodfast<span class="beta">Beta</span></a><a class="by" '
            f'href="{up}verify/">verified by Nullius</a><nav class="nav" aria-label="Sections">{nav}</nav><details class="menu">'
            f'<summary aria-label="Menu">Menu</summary><nav class="sheet" aria-label="Sections">{nav}</nav></details></div></header>')


BAR_CSS = None      # filled below from CSS: the bar, menu and colour variables, for pages built elsewhere


def rebrand(html_: str, active: str, depth: int) -> str:
    """Give a page built by the library or findings builder the same Stoodfast bar and colours."""
    css = BAR_CSS
    html_ = html_.replace("</head>", f"<style>{css}</style></head>", 1)
    html_ = html_.replace("<body>", "<body>" + header(active, depth), 1)
    html_ = html_.replace('<p class="crumbs"><a href="../">Nullius</a></p>', "")
    return html_


def pct_up(x):
    """A PROVEN bound as a percentage, rounded UP to two significant figures: a page must never print a bound tighter
    than its certificate."""
    if x is None or not math.isfinite(x):
        return ""
    import decimal
    p = decimal.Decimal(repr(x)) * 100           # exact: 100 * x in floating point can add a stray last digit
    q = decimal.Decimal(1).scaleb(p.adjusted() - 1)
    return f"{(p / q).to_integral_value(rounding=decimal.ROUND_CEILING) * q:f}".rstrip("0").rstrip(".") + "%"


def pct(x):
    if x is None or not math.isfinite(x):
        return ""
    p = 100 * x
    d = 2 if p >= 1 else 3 if p >= 0.01 else 4 if p >= 0.001 else 5
    return f"{p:.{d}f}".rstrip("0").rstrip(".") + "%"


def greatest(lib: dict, n: int = 6) -> list[dict]:
    meta = json.loads((ROOT / "site" / "problems.json").read_text())["problems"]
    """The greatest verified results: the most exact formulas that beat the formula in use by the widest margin,
    proven bounds first among equals."""
    rows = []
    for fid, v in lib.items():
        b = v.get("most_exact_formula")
        k = (v.get("in_range") or {}).get("times_more_accurate") or v.get("times_more_accurate")
        if not b or not k or k < 2 or not str(b.get("label", "")).startswith("New formula"):
            continue                       # only new formulas headline: a better fit is tuning, never a discovery
        proof = v.get("proven_error_bound") or {}
        in_use = (v.get("formula_in_use") or {}).get("name") or ""
        rows.append({"id": fid, "title": v["title"], "times": k, "error": b.get("largest_error"),
                     "in_use": in_use[:1].lower() + in_use[1:] if in_use.startswith("The ") else in_use,
                     "partial": bool(v.get("in_range")), "range": (v.get("in_range") or {}).get("range"),
                     "checked_lit": fid in {x for x in meta if meta[x].get("literature", {}).get("laws")}
                                    and b.get("id") in meta.get(fid, {}).get("literature", {}).get("laws", []),
                     "label": b.get("label", ""),
                     "tuned": len(b.get("tuned_numbers") or []), "proven": bool(proof.get("proven") and proof.get("bound")),
                     "bound": proof.get("bound"), "name": b.get("name")})
    rows.sort(key=lambda r: (-math.log10(r["times"]), not r["proven"]))
    return rows[:n]


def _finding_card(r, up=""):
    lit = "Literature-checked" if r["checked_lit"] else "Literature not yet checked"
    proof = (f'<span class="tag ok">Its own error is also proven: never more than {pct_up(r["bound"])}</span>' if r["proven"] else
             f'<span class="tag">Measured: largest error {pct(r["error"])}</span>')
    where = f' in the range it was made for ({r["range"]})' if r["partial"] else ""
    return (f'<a class="gcard" href="{up}formulas/{E(r["id"])}.html">'
            f'<h3>{E(r["title"])}</h3><div class="big">{"at least " if r["partial"] else ""}{r["times"]:,.0f}&times;</div>'
            f'<p>more accurate than {E(r["in_use"] or "the formula in use")}{E(where)}: measured, the ratio of the two '
            f'largest errors on the same points.</p>{proof}<p>This formula uses {r["tuned"]} tuned '
            f'number{"" if r["tuned"] == 1 else "s"}. New formula, {lit.lower()}.</p>'
            f'<span class="more">Open the formula &rsaquo;</span></a>')


def greatest_grid(lib: dict, up: str = "") -> str:
    return '<div class="grid">' + "".join(_finding_card(r, up) for r in greatest(lib)) + '</div>'


def ai_items(limit=None) -> dict:
    path = ROOT / "site" / "ai-science.json"
    d = json.loads(path.read_text()) if path.exists() else {"updated": None, "items": []}
    d["items"] = sorted(d.get("items", []), key=lambda x: x.get("date", ""), reverse=True)
    if limit:
        d["items"] = d["items"][:limit]
    return d


def _ai_list(items, up=""):
    return "".join(f'<div class="item"><span class="status">{E(x.get("status", "Reported"))}</span> '
                   f'<h3 style="display:inline;font-size:17px;margin:0"><a href="{E(x["source_url"])}" target="_blank" '
                   f'rel="noopener" style="color:inherit">{E(x["title"])}<span class="sr"> (opens in a new tab)</span></a></h3>'
                   f'<span style="display:block">{E(x["what"])}</span><small>{E(x.get("field", ""))} &middot; '
                   f'{E(x.get("who", ""))} &middot; {E(x.get("date", ""))} &middot; {E(x.get("source_name", ""))} '
                   f'&middot; <a class="more" href="{E(x["source_url"])}" target="_blank" rel="noopener" '
                   f'aria-label="Read the source: {E(x["title"])} (opens in a new tab)">Read the source &#x2197;</a>'
                   f'</small></div>' for x in items)


def home(lib: dict, graph: dict, findings: dict, up="") -> str:
    top = greatest(lib)
    proven = sum(1 for v in lib.values() if (v.get("proven_error_bound") or {}).get("proven"))
    records = len(findings.get("laws", []))
    passed = sum(1 for x in findings.get("laws", []) if x.get("level", 0) >= 1)
    fields = len({f for v in lib.values() for f in v.get("fields", [])})
    ai = ai_items(5)
    cards = "".join(_finding_card(r) for r in top)
    _ = cards
    links = len(graph.get("links", []))
    n = len(lib)
    body = f'''
<div class="hero"><p class="note" style="margin:0 0 10px"><span class="beta" style="margin:0 8px 0 0">Beta</span>Open to everyone while the library grows.</p><h1>The formulas of science. Exact, verified, ready for agents.</h1>
<p>For scientists, engineers and the AI agents they use: each formula in its exact form, with the most exact everyday version beside it, checked by <a href="verify/">Nullius</a>, our open referee, with every check public. {n} formulas so far, and growing.</p>
<div class="cta"><a class="btn" href="formulas/">Explore the library</a><a class="btn ghost" href="agents/">Connect your agent</a></div>
<p class="jump"><a href="#greatest">Greatest findings</a> &middot; <a href="ai-science/">AI in science</a> &middot; <a href="get-involved/">Get involved</a></p></div>
<div class="stats"><a href="formulas/"><div><b>{len(lib)}</b><span>formulas in the library</span></div></a><a href="formulas/"><div><b>{proven}</b><span>with an error bound proven over the whole range, not sampled</span></div></a>
<a href="findings/"><div><b>{records}</b><span>formulas judged: {passed} passed, {records - passed} rejected</span></div></a><a href="formulas/map.html"><div><b>{links}</b><span>relationships mapped across {fields} fields</span></div></a></div>

<section id="greatest"><h2>The greatest findings</h2><p class="lead">The most exact formulas on record, against the formulas people use today. Updated every time the ledger changes.</p>
<div class="grid">{cards}</div><p class="note" style="margin-top:14px"><a href="findings/">Every formula judged &rsaquo;</a></p>
<div class="card" style="margin-top:22px"><h3 style="margin:0">New: proven errors of formulas engineers use daily</h3><p style="margin:0;color:var(--mut)">More than twenty formulas from pipe flow, groundwater, heat transfer, spectroscopy, coastal engineering, astronomy, magnetism, bearings and colloids, each with its worst error proven over the range people quote, beside the claim made for it. Several quoted claims are too optimistic.</p><a class="more" href="findings/#proven-in-use">See the proven errors &rsaquo;</a></div></section>

<section><h2>How a formula earns its place</h2><p class="lead">Nothing is taken on trust: not a formula, not a reviewer, not an AI.</p>
<div class="steps">
<div class="step"><h3>The pure form</h3><p>One exact master for each formula: exact fractions and named constants, units on every symbol, a fingerprint. Every other form is generated from it and checked to read back exactly.</p></div>
<div class="step"><h3>Checked by Nullius</h3><p>Units proved in Lean. Tested on data it was not tuned on, and against exact theory at the extremes. Judged again on reshuffled data at 50 digits.</p></div>
<div class="step"><h3>Proven, not sampled</h3><p>Where it can, Nullius proves the largest error over the whole range with ball arithmetic. Tuned numbers are named; tuning is never called a discovery.</p></div>
<div class="step"><h3>On public record</h3><p>Every judgement, review and objection is in an append-only public ledger. Anyone can replay any verdict.</p></div>
</div><p class="note" style="margin-top:14px"><a href="verify/">How we verify, in full &rsaquo;</a></p></section>

<section class="split"><div><h2>How formulas connect</h2><p class="lead">Formulas share building blocks across fields. Perfect one piece and every formula built on it improves; two formulas that share structure but were never linked are where new connections are found.</p>
<a class="btn ghost" href="formulas/map.html">Open the map</a></div>
<div class="list"><a class="item" href="formulas/map.html"><b>Fermi&ndash;Dirac integrals</b><span>behind 8 formulas in the library</span></a>
<a class="item" href="formulas/map.html"><b>Bose&ndash;Einstein integrals</b><span>the glow of a hot object and the resistance of a metal</span></a>
<a class="item" href="formulas/map.html"><b>The BCS gap equation</b><span>the gap and critical field of a superconductor</span></a></div></section>

<section class="split"><div><h2>Agent first</h2><p class="lead">Built for AI agents as much as for people, and for any agent: Claude, ChatGPT, Codex, Cursor or your own. Every page has a machine-readable twin; a plain guide tells an agent how to use it from a bare link.</p>
<a class="btn ghost" href="agents/">The agent guide</a></div>
<pre><code># any agent, any language
curl {BASE}formulas/hall-factor.json

# the exact definition, the most exact formula,
# its tuned numbers, its proven bound, test values
nullius lookup hall-factor

# where to start: {BASE}llms.txt</code></pre></section>

<section><h2>AI in science</h2><p class="lead">The latest discoveries reported with AI in mathematics, physics and the sciences: other people&rsquo;s reports, each linked to its primary source, not checked by Stoodfast. Collected automatically and updated daily.</p>
<div class="list">{_ai_list(ai["items"]) or '<div class="item"><span>The first collection runs today.</span></div>'}</div>
<p class="note" style="margin-top:14px"><a href="ai-science/">All of it &rsaquo;</a></p></section>

<section><h2>Get involved</h2><p class="lead">Stoodfast grows with every person and agent that adds to it, and every addition is checked the same way.</p>
<div class="grid">
<a class="card" href="get-involved/#scientists" style="color:inherit"><h3>Scientists and engineers</h3><p>Add the formulas of your field, correct one, or challenge a verdict with a test Nullius can compute.</p></a>
<a class="card" href="get-involved/#hunt" style="color:inherit"><h3>Lend your AI</h3><p>Run the hunt with the AI subscription you already have, and your findings go to the public ledger with your name on them.</p></a>
<a class="card" href="get-involved/#check" style="color:inherit"><h3>Check our work</h3><p>Replay any verdict on your own machine. Every record says exactly how it was judged.</p></a>
<a class="card" href="get-involved/#agents" style="color:inherit"><h3>Connect an agent</h3><p>Point your agent at Stoodfast and it uses the most exact formula there is, with its proof.</p></a>
</div></section>'''
    return shell("Stoodfast: the formulas of science, exact and verified", body, "", 0,
                 "The formulas of science in their pure form, verified by Nullius, for people and AI agents.",
                 '<link rel="alternate" type="application/json" href="stoodfast.json">')


def verify_page() -> str:
    body = '''<div class="page prose"><h1>How we verify</h1>
<p class="lead">Stoodfast&rsquo;s rule is the Royal Society&rsquo;s motto, <i>nullius in verba</i>: take nobody&rsquo;s word for it. Nullius, the referee, applies it to every formula, every review and every AI.</p>
<h2>1. The pure form</h2><p>Each formula has one exact master: an expression tree whose numbers are exact fractions and named constants (&pi;, Euler&rsquo;s &gamma;, the zeta values), whose symbols carry their units, meanings and ranges, and whose functions carry their definitions. A decimal written into a formula is a tuned number: it is kept as written and flagged, and never merges into an exact one. The text, the typeset mathematics and the code are generated from the master, never copied by hand; each is checked to read back to the identical master and to agree with it to 40 digits. A fingerprint identifies the formula however it is written, and 20 test values to 30 digits let anyone check a copy.</p>
<h2>2. The exact definition, anchored</h2><p>Every entry states its exact definition (an integral, a sum, an equation, a closed form) in a small language that Nullius evaluates itself to any precision; nothing an AI writes is ever run as code. It must give the same value at 30 and 50 digits, reproduce its stated limits, and reproduce at least one value published in an outside source. Infinite sums are computed by three independent methods, two of which must agree.</p>
<h2>3. Three gates for every formula</h2><ul><li><b>Units:</b> the Lean proof assistant proves the formula dimensionally consistent.</li><li><b>Data:</b> fitted constants are fitted on half the points (the even rows) and the formula is scored on the other half; a formula with no fitted constants is scored on every point. It is rejected if the chi-squared test of its errors, against a model error of 0.1% fixed before any fitting, gives p below 0.001.</li><li><b>Exact theory:</b> it must match the exact relation everywhere on a dense grid, and approach every limit the right way.</li></ul>
<p>A formula that beats the one in use is judged again with the fitting and scoring data swapped, on three more random splits, and re-checked in 50-digit arithmetic.</p>
<h2>Proved from physics, in Lean</h2><p>Beyond the units proof, the <a href="https://github.com/mark-hallam/stoodfast-lean">Stoodfast Lean libraries</a> prove formulas from the definitions they rest on, in layers: physics first, then chemistry, transport, materials, biology and medicine, each built on the one below. Every step is checked by the Lean kernel and nothing is left unproved. A formula page says exactly what is proved, what is assumed, and what is not; fitted models are proved consistent, never proved true. The libraries are open, and anyone can check or extend them.</p>
<h2>4. Proven error bounds</h2><p>A largest error measured at 400 points is strong evidence, not a guarantee. Where it can, Nullius proves the bound over the whole range with ball arithmetic (Arb): every number is a ball guaranteed to contain the true value, and the range is split until every piece is inside the bound. What cannot yet be evaluated rigorously is labelled as measured, never as proven.</p>
<h2>5. Honest labels</h2><ul><li><b>New formula:</b> at least twice as accurate as the formula in use, with no more tuned numbers.</li><li><b>Better fit:</b> more accurate through tuning: useful, never a discovery.</li><li><b>Tuned numbers</b> are counted and named, and two AIs from different makers audit every number before anything is called new.</li><li><b>New</b> is claimed only after a literature search and a trace back to the original derivations; it is never a claim to be first.</li></ul>
<h2>6. Reviews that can be checked</h2><p>Each library entry is reviewed by an AI from a different maker than its author. An objection counts only if it comes with a test Nullius can compute, a value or a law at a stated point; if the computation confirms it, the entry is blocked; if it refutes it, the objection is set aside and recorded.</p>
<h2>Audit one verdict yourself</h2><p>Without installing anything: every formula page shows test values to 30 digits (all 20 are in its JSON file); compute the formula at one of them with any tool you trust and compare. To replay the whole judgement:</p><ol>
<li>Open a formula&rsquo;s record, for example <a href="records/hall-factor/R8-848f05e3.html">the Hall factor&rsquo;s</a> (or <a href="https://github.com/mark-hallam/nullius-ledger/blob/main/ledger/hall-factor/84.jsonl">the raw line</a>). It names the referee version, its code commit, the hash of the data and every gate&rsquo;s result.</li>
<li>Install the referee and fetch the ledger (about two minutes):<pre style="margin:10px 0"><button class="copy" type="button">Copy</button><code>pip install git+https://github.com/mark-hallam/nullius
git clone https://github.com/mark-hallam/nullius-ledger</code></pre></li>
<li>Replay that one verdict (seconds):<pre style="margin:10px 0"><button class="copy" type="button">Copy</button><code>nullius rejudge --ledger nullius-ledger --record hall-factor/R8</code></pre>It prints the verdict it gets from scratch and whether it matches the record. A verdict that does not reproduce is a finding in itself: please <a href="https://github.com/mark-hallam/nullius-ledger/issues/new?title=A%20verdict%20that%20does%20not%20reproduce%3A%20">report it</a>.</li></ol>
<h2>7. A public, append-only ledger</h2><p>Every judgement is a record in <a href="https://github.com/mark-hallam/nullius-ledger">the public ledger</a>, with the referee&rsquo;s version, the code commit and the data hashes. Records are never edited; every pull request is judged again by the pinned referee. Anyone can replay any verdict.</p></div>'''
    return shell("How Stoodfast verifies formulas", body, "How we verify", 1, "Nullius, the referee behind Stoodfast.")


def agents_page(lib: dict) -> str:
    v = lib.get("hall-factor") or next(iter(lib.values()))
    b = v.get("most_exact_formula") or {}
    proof = v.get("proven_error_bound") or {}
    excerpt = json.dumps({"id": v["id"], "title": v["title"], "exact_definition": {"text": v["exact_definition"]["text"][:90] + "..."},
                          "most_exact_formula": {"name": b.get("name"), "largest_error": b.get("largest_error"),
                                                 "error_kind": b.get("error_kind", "")[:40] + "...",
                                                 "tuned_numbers": b.get("tuned_numbers")},
                          "proven_error_bound": {"proven": proof.get("proven"), "bound": proof.get("bound")},
                          "pure": {"file": f"{BASE}formulas/pure/{v['id']}.json"}}, indent=1, ensure_ascii=False)
    prompt = (f"For science formulas, check Stoodfast first ({BASE}llms.txt). Look the formula up in "
              f"{BASE}formulas/index.json; if it is listed, use its most exact formula and quote its largest error, "
              "saying whether it is proven or measured, and its tuned numbers, and check your result against its test "
              "values. If it is not listed, say so and do not cite Stoodfast for it.")
    body = f'''<div class="page prose"><h1>For agents</h1>
<p class="lead">Stoodfast is agent first and agent agnostic: anything that can read a web page or JSON can use it, from Claude, ChatGPT, Codex and Cursor to your own code.</p>
<h2>Paste this into your agent</h2><pre><button class="copy" type="button">Copy</button><code>{E(prompt)}</code></pre>
<h2>Start from one link</h2><p>Give your agent <a href="../llms.txt">{E(BASE)}llms.txt</a>. It lists every resource below in plain words.</p>
<h2>Try one formula now</h2><p><a href="../formulas/{v["id"]}.json">formulas/{v["id"]}.json</a> &middot; <a href="../formulas/pure/{v["id"]}.json">its pure form</a>. What comes back, shortened:</p>
<pre><code>{E(excerpt)}</code></pre>
<pre style="margin-top:12px"><button class="copy" type="button">Copy</button><code>curl {BASE}formulas/{v["id"]}.json</code></pre>
<h2>Everything, as data</h2><ul>
<li><a href="../stoodfast.json">stoodfast.json</a>: every section and resource of the site.</li>
<li><a href="../formulas/index.json">formulas/index.json</a>: every formula, with its exact definition, most exact formula, tuned numbers, error (with <code>error_kind</code>: measured or proven) and links.</li>
<li><a href="../formulas/{v["id"]}.json">formulas/&lt;id&gt;.json</a> and <a href="../formulas/pure/{v["id"]}.json">formulas/pure/&lt;id&gt;.json</a>: one formula, and its pure form (master tree, fingerprint, LaTeX, MathML, Python, test values).</li>
<li><a href="../formulas/graph.json">formulas/graph.json</a>: how formulas relate.</li>
<li><a href="../findings.json">findings.json</a>: every formula judged, with its verdict and record.</li>
<li><a href="../ai-science.json">ai-science.json</a>: the latest AI-driven discoveries, with primary sources.</li></ul>
<h2>From a terminal</h2><p>The <a href="{REPO}">nullius</a> package (open source, Python 3.10 or later) looks formulas up and replays verdicts.</p>
<pre><button class="copy" type="button">Copy</button><code>pip install git+{REPO}
nullius lookup {v["id"]}</code></pre>
<h2>How to use a formula honestly</h2><ul><li>Need the exact answer? Compute the exact definition (the Python path is given).</li><li>Need one equation? Use the most exact formula and quote its largest error, saying whether it is proven or measured, and its tuned numbers.</li><li>Check your copy against the test values.</li><li>Never present a formula as new unless its entry says the literature was checked.</li></ul></div>'''
    return shell("Stoodfast for agents", body, "For agents", 1, "How AI agents use Stoodfast.")


def involved_page() -> str:
    body = '''<div class="page prose"><h1>Get involved</h1>
<p class="lead">Every addition is checked the same way, whoever or whatever makes it.</p>
<h2 id="scientists">Scientists and engineers</h2><p><a class="btn" style="font-size:15px;padding:9px 18px" href="https://github.com/mark-hallam/nullius-ledger/issues/new?title=Propose%20a%20formula%3A%20&amp;body=What%20it%20computes%3A%0AIts%20exact%20definition%3A%0AA%20published%20value%20and%20its%20source%3A%0AThe%20formula%20in%20use%20and%20its%20source%3A">Propose a formula on GitHub</a></p><p>The quickest way: nothing to install, just a free GitHub account: <a href="https://github.com/mark-hallam/nullius-ledger/issues/new?title=Propose%20a%20formula%3A%20&amp;body=What%20it%20computes%3A%0AIts%20exact%20definition%3A%0AA%20published%20value%20and%20its%20source%3A%0AThe%20formula%20in%20use%20and%20its%20source%3A">propose a formula</a> in plain words: what it computes, its exact definition, a published value with its source, and the formula people use today. We turn it into a spec and it goes through the same checks as every other.</p>
<p>If you use GitHub: copy <a href="https://github.com/mark-hallam/nullius-ledger/blob/main/library/specs/thermoelectrics/hall-factor.json">a finished spec</a>, write yours, and open a pull request (a proposed change that others can review) on <a href="https://github.com/mark-hallam/nullius-ledger">the ledger</a>; the pinned referee checks it again before anything is merged. To challenge a verdict, give a test Nullius can compute: a value or a law at a stated point.</p>
<h2 id="hunt">Lend your AI</h2><p>The hunt runs on the AI subscription you already have. It proposes formulas, Nullius judges them, and what passes goes to the public ledger, credited to you.</p><p>On your computer:</p><pre><button class="copy" type="button">Copy</button><code>pip install git+https://github.com/mark-hallam/nullius
git clone https://github.com/mark-hallam/nullius-ledger
nullius hunt --ledger nullius-ledger --max-hours 4</code></pre>
<h2 id="check">Check our work</h2><p>Every record names the referee&rsquo;s version, its code commit and the hash of its data. Replay one in seconds: <code>nullius rejudge --ledger nullius-ledger --record hall-factor/R8</code> (see <a href="../verify/">how we verify</a>). Find a verdict that does not reproduce, and that is a finding too.</p>
<h2 id="agents">Connect an agent</h2><p>Point any agent at <a href="../llms.txt">llms.txt</a>; <a href="../agents/">For agents</a> has a prompt to paste.</p></div>'''
    return shell("Get involved with Stoodfast", body, "Get involved", 1, "Add formulas, lend your AI, check our work.")


def ai_page() -> str:
    d = ai_items()
    upd = d.get("updated") or "today"
    body = (f'<div class="page"><h1>AI in science</h1><p class="lead">The latest reported discoveries made with AI in '
            f'mathematics, physics, chemistry, biology and medicine. Collected automatically every day and summarised '
            f'in our own words; each links to its primary source, which is where the evidence is. Last updated '
            f'{E(upd)}.</p><p class="note">Peer-reviewed: published in a reviewed journal. Preprint: not yet peer '
            f'reviewed. Lean-checked: the proof is machine-checked in Lean. Lean-checked claim: a Lean proof is '
            f'published by the authors, not yet confirmed by others. Sources open in a new tab.</p>'
            f'<div class="list">{_ai_list(d["items"]) or "<div class=item><span>The first collection runs today.</span></div>"}</div>'
            f'<p class="note" style="margin-top:14px">These are reports by others, collected and linked, not results '
            f'Stoodfast has checked. As data: <a href="../ai-science.json">ai-science.json</a>.</p></div>')
    return shell("AI in science: the latest discoveries", body, "AI in science", 1,
                 "The latest discoveries made with AI in the sciences, with primary sources.",
                 '<link rel="alternate" type="application/json" href="../ai-science.json">')


def guide(lib: dict, top: list) -> str:
    lines = ["# Stoodfast", "", f"> The formulas of science in their pure, exact form ({len(lib)} so far, growing), with "
             "the most exact everyday version, verified by Nullius (an open referee: Lean units proofs, data and exact-theory gates, proven error bounds, "
             "a public append-only ledger). Agent first and agent agnostic.", "",
             "Status: beta. Stoodfast is the work of Mark Hallam (https://markhallam.com.au).", "",
             "Proven errors of more than 20 formulas in everyday use (among them Voigt width, Cooper-Jacob, Swamee-Jain, Haaland, "
             "Shah-London, Fenton-McKee, Sersic b_n, Ohshima, Wheeler): published-claims.json gives each proven worst error, the claim as quoted with its source, and "
             "the verdict.", "",
             "Lean proofs: formulas whose entry has a 'lean' field are machine-checked in the Stoodfast Lean "
             "libraries (https://github.com/mark-hallam/stoodfast-lean); the field says exactly what is proved, "
             "what is assumed and what is not proved, pinned to a commit.", "",
             "## Use it", "", "- formulas/index.json: every formula (exact definition, most exact formula, tuned numbers, "
             "proven or measured largest error, lineage, links)", "- formulas/<id>.json and formulas/pure/<id>.json: one "
             "formula, and its pure form (master tree, fingerprint, LaTeX, MathML, Python, test values)",
             "- formulas/graph.json: relationships between formulas", "- findings.json: every formula judged",
             "- ai-science.json: the latest AI-driven discoveries, with primary sources",
             "- From a terminal: `pip install git+https://github.com/mark-hallam/nullius`, then `nullius lookup <id>`", "",
             "Rules: quote a formula's largest error and say whether it is proven or measured; name its tuned numbers; "
             "never call it new unless its entry says the literature was checked. If a formula is not in "
             "formulas/index.json, say so and do not cite Stoodfast for it. Errors are relative fractions "
             "(5.38e-5 = 0.0054%).", "", "## Greatest findings", ""]
    for r in top:
        lines.append(f"- {r['title']}: {'at least ' if r['partial'] else ''}{r['times']:,.0f} times more accurate than "
                     f"{r['in_use'] or 'the formula in use'}"
                     + (f" in the range it was made for ({r['range']})" if r["partial"] else "")
                     + (f"; proven never off by more than {pct_up(r['bound'])}" if r["proven"] else
                        f"; largest error {pct(r['error'])}, measured") + f" (formulas/{r['id']}.json)")
    lines += ["", "## Formulas", ""] + [f"- {k}: {v['title']} (formulas/{k}.json)" for k, v in sorted(lib.items())]
    return "\n".join(lines) + "\n"


def check_bounds():
    """Refuse to build if any displayed proven bound would be tighter than its certificate."""
    for p in (ROOT / "library" / "certified").glob("*.json"):
        c = json.loads(p.read_text())
        if c.get("proven") and c.get("bound"):
            import decimal                     # compared exactly: a float division would misreport 0.038% as too small
            shown = decimal.Decimal(pct_up(c["bound"]).rstrip("%")) / 100
            if shown < decimal.Decimal(repr(c["bound"])):
                raise SystemExit(f"{p.name}: a page would show {shown} for a proven bound of {c['bound']}")


GATE_NAMES = {"formal": "Units (proved in Lean)", "data": "Data", "simulation": "Exact theory"}


def _cert_line(r) -> str:
    p = Path(__file__).resolve().parent.parent / "library" / "certified" / f'{r.get("pack")}.json'
    if not p.exists():
        return ""
    c = json.loads(p.read_text())
    if not c.get("proven") or (c.get("formula") or {}).get("id") != r.get("id"):
        return ""
    return (f'<h2>Proven error bound</h2><p>Never off by more than <b>{pct_up(c["bound"])}</b> anywhere in the range, '
            f'proved piece by piece ({c.get("pieces", 0):,} pieces) with {E(c["method"].split(":")[0])} on {E(c["certified"])}. The data gate '
            f'above scores the held-out half of the points; the largest error over all 400 points is on the formula page.</p>')


def record_page(law: dict, title: str) -> str:
    r = law["_record"]
    v = r.get("versions") or {}
    gates = "".join(
        f'<div class="item"><b>{E(GATE_NAMES.get(g.get("gate", ""), g.get("gate", "").capitalize()))}: {"passed" if g.get("passed") else "did not pass"}</b>'
        f'<span>{E(g.get("summary", ""))}</span></div>' for g in r.get("gates", []))
    data = "; ".join(f"{k} (sha256 {h[:16]}&hellip;)" for k, h in (v.get("data") or {}).items())
    rid = f'{r.get("pack")}/{r.get("id")}'
    body = f'''<div class="page prose"><p class="note"><a href="../../formulas/{E(r.get("pack", ""))}.html">&lsaquo; {E(title)}</a></p>
<h1>Verdict {E(rid)}</h1><p class="lead">{E(r.get("name", ""))}: <b>{"survived every gate" if r.get("survived") else "rejected"}</b>{(" &mdash; " + E(r.get("reason", ""))) if not r.get("survived") and r.get("reason") else ""}.</p>
<pre>{E(r.get("expression", ""))}</pre>
<h2>The gates</h2><div class="list">{gates}</div>
{_cert_line(r)}<h2>How it was judged</h2><ul><li>Referee: Nullius {E(v.get("nullius", ""))}, code commit {E(v.get("nullius_commit") or "")}; Lean {E((v.get("lean") or "").split(",")[0].replace("Lean (version", "").strip())}.</li>
<li>Data: {data or "none"}.</li><li>Units proof certificate: sha256 {E(((r.get("certificate") or {}).get("sha256") or "")[:24])}&hellip;</li>
<li>Judged {E(r.get("time", ""))}, submitted by {E(r.get("contributor", ""))}, proposed by {E(r.get("proposer", ""))}.</li>
<li>Fingerprint (the formula, however it is written): {E(r.get("fingerprint", "")[:24])}&hellip;</li></ul>
<h2>Replay it yourself</h2><pre><button class="copy" type="button">Copy</button><code>nullius rejudge --ledger nullius-ledger --record {E(rid)}</code></pre>
<p class="note">The raw record: <a href="{LEDGER}/blob/main/{E(law["file"])}">{E(law["file"])}</a> (files are named by the first characters of the fingerprint).</p></div>'''
    return shell(f"Verdict {rid} - Stoodfast", body, "Findings", 2, f"The verdict on {rid}, gate by gate.")


PROOFS = "https://github.com/mark-hallam/nullius/tree/main/docs/findings/published-claims"
IN_USE_PROVEN = [   # from docs/findings/published-claims (results.json, batch-2a, batch-2b), Nullius 0.12.0 (10 December 2026)
    ("Voigt line width (Olivero and Longbothum)", "spectroscopy", "every width ratio", "0.02368%",
     "0.02%; also quoted as under 0.01%", "Holds only to rounding; the 0.01% figures are too optimistic."),
    ("Cooper&ndash;Jacob well test", "groundwater", "u &le; 0.05", "2.002%", "under 2%", "Holds only to rounding."),
    ("Cooper&ndash;Jacob well test", "groundwater", "u &le; 0.1", "5.354%", "under 5%", "Too optimistic."),
    ("One-term heat rule, plane wall, centre", "heat transfer", "Bi 0.01&ndash;100, Fo &ge; 0.2", "1.817%",
     "under 2%", "Holds."),
    ("One-term heat rule, plane wall, surface", "heat transfer", "Bi 0.01&ndash;100, Fo &ge; 0.2", "3.655%",
     "under 2%", "Too optimistic as a share of the temperature; holds as a share of the starting difference."),
    ("Swamee&ndash;Jain pipe friction", "fluids", "Re 5,000&ndash;10<sup>8</sup>, &epsilon;/D &le; 0.01", "2.83%",
     "1% (no checkable source)", "Too optimistic."),
    ("Haaland pipe friction", "fluids", "Re 4,000&ndash;10<sup>8</sup>, &epsilon;/D &le; 0.05", "1.425%",
     "up to 1.5%", "Holds."),
    ("Shah&ndash;London duct flow (fRe)", "fluids, microchannels", "aspect ratio 0&ndash;1", "0.06337%",
     "0.05% (usually quoted); 0.1%", "0.05% is too optimistic; 0.1% holds."),
    ("Roark rectangle torsion constant", "structures", "b/a 0&ndash;1", "0.4881%", "not greater than 4%", "Holds."),
    ("Forbes barrier function v(f)", "field emission", "f 0&ndash;1", "0.332%", "within 0.33%",
     "Holds only to rounding."),
    ("Wheeler single-layer coil", "electronics", "length &gt; 0.8 &times; radius", "0.5851%", "within &plusmn;1%", "Holds."),
    ("Wheeler single-layer coil", "electronics", "radius/length &lt; 1.5", "at least 1.126%", "within 1%",
     "Too optimistic."),
    ("Sato&ndash;Ishii cylinder demagnetizing factor", "magnetism", "length/diameter &lt; 100", "4.255%",
     "less than 4.25%", "Holds only to rounding."),
    ("Brewe&ndash;Hamrock contact deformation", "bearings, gears", "R<sub>y</sub>/R<sub>x</sub> 1&ndash;34.9",
     "5.41%", "within 3%", "Too optimistic near round contacts; holds from R<sub>y</sub>/R<sub>x</sub> = 2.82."),
    ("Fenton&ndash;McKee wavelength", "coastal engineering", "all depths", "1.66%", "always better than 1.7%",
     "Holds."),
    ("Guo wavelength (m = 2.4908)", "coastal engineering", "all depths", "0.7575%", "0.75%",
     "Slightly too optimistic."),
    ("Ciotti&ndash;Bertin S&eacute;rsic b<sub>n</sub> (to n<sup>&minus;2</sup>)", "astronomy", "n &ge; 1",
     "0.000386%", "smaller than about 10<sup>&minus;6</sup> (0.0001%)", "Too optimistic."),
    ("Ciotti&ndash;Bertin S&eacute;rsic b<sub>n</sub> (full printed series)", "astronomy", "n &gt; 0.36", "0.053%",
     "better than 10<sup>&minus;4</sup> (0.01%)", "Too optimistic."),
    ("MacArthur S&eacute;rsic b<sub>n</sub>", "astronomy", "0.1 &le; n &le; 0.36", "4.132% (0.00156 absolute)",
     "better than two parts in 10<sup>3</sup>", "Too optimistic as a relative error; holds as an absolute one."),
    ("Ohshima&rsquo;s Henry function", "colloids, zeta potential", "all &kappa;a", "0.9662%", "less than 1%", "Holds."),
    ("Paterson log-mean temperature difference", "heat exchangers", "end-gap ratio 1&ndash;10", "0.8414%",
     "within 1%", "Holds."),
    ("Underwood log-mean temperature difference", "heat exchangers", "end-gap ratio 1&ndash;27", "1.412%",
     "about 1%", "Holds only to rounding."),
]


def in_use_section() -> str:
    rows = "".join(f'<tr><td><b>{n}</b><br><span class="note">{fld} &middot; {rng}</span></td><td><b>&le; {e}</b></td>'
                   f'<td>{c}</td><td>{v}</td></tr>' for n, fld, rng, e, c, v in IN_USE_PROVEN)
    return (f'<h2 id="proven-in-use">Proven errors of formulas in everyday use</h2><p class="lead">Formulas other people '
            f'published and engineers use daily, checked against the exact answer on the range their users quote. '
            f'Each error is proven: it never exceeds the figure shown anywhere in that range, and a named point shows '
            f'it reaches almost exactly that size. Where an original paper could be read, the claim is quoted from it; where it '
            f'could not, the claim is tested as later textbooks and papers quote it, and no original author is said to be wrong.</p>'
            f'<div style="overflow-x:auto"><table class="r"><tr><th>Formula</th><th>Proven worst error</th>'
            f'<th>Claim quoted for it</th><th>Verdict</th></tr>{rows}</table></div>'
            f'<p class="note">Every proof, claim, source and witness point, and a script that re-runs them: '
            f'<a href="{PROOFS}">the proofs</a> &middot; <a href="../published-claims.json">published-claims.json</a></p>')


def build(out: Path):
    global BAR_CSS
    check_bounds()
    keep = [l for l in CSS.splitlines() if l.startswith((":root", "@media (prefers-color-scheme", ".bar", ".brand", ".by",
                                                         ".nav", ".menu", "@media (max-width:760px)", ".hide", ".card,.gcard",
                                                         ".gcard", ".grid", ".big", ".tag", ".more"))]
    BAR_CSS = "\n".join(keep)
    for page in (out / "formulas").glob("*.html"):
        active = "Map" if page.name == "map.html" else "Library"
        page.write_text(rebrand(page.read_text(), active, 1))
    fp = out / "findings" / "index.html"
    lib0 = json.loads((out / "formulas" / "index.json").read_text())["formulas"]
    fh = rebrand(fp.read_text(), "Findings", 1)
    fh = fh.replace("<h2>Latest findings</h2>", '<h2>The greatest findings</h2>' + greatest_grid(lib0, "../")
                    + in_use_section() + "<h2>Every formula judged</h2>", 1)
    fp.write_text(fh)
    lib = json.loads((out / "formulas" / "index.json").read_text())["formulas"]
    graph = json.loads((out / "formulas" / "graph.json").read_text())
    findings = json.loads((out / "findings.json").read_text())
    (out / "index.html").write_text(home(lib, graph, findings))
    for name, html_ in (("verify", verify_page()), ("agents", agents_page(lib)), ("get-involved", involved_page()),
                        ("ai-science", ai_page())):
        (out / name).mkdir(exist_ok=True)
        (out / name / "index.html").write_text(html_)
    (out / "published-claims.json").write_text((ROOT / "site" / "published-claims.json").read_text())
    ai = ai_items()
    (out / "ai-science.json").write_text(json.dumps({"about": "AI-driven discoveries in the sciences, collected "
                                                      "automatically with primary sources; reports by others, not "
                                                      "checked by Stoodfast.", **ai}, indent=1, ensure_ascii=False) + "\n")
    top = greatest(lib)
    (out / "llms.txt").write_text(guide(lib, top))
    (out / "stoodfast.json").write_text(json.dumps({
        "name": "Stoodfast", "status": "beta", "by": {"name": "Mark Hallam", "url": "https://markhallam.com.au"}, "about": f"The formulas of science, exact and verified, for people and agents: {len(lib)} so far, growing.",
        "verified_by": "Nullius", "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "resources": {"formulas": "formulas/index.json", "pure_forms": "formulas/pure/", "graph": "formulas/graph.json",
                      "findings": "findings.json", "proven_errors_in_use": "published-claims.json", "ai_in_science": "ai-science.json", "guide": "llms.txt"},
        "greatest_findings": top, "counts": {"formulas": len(lib), "findings": len(findings.get("laws", []))},
        "code": REPO, "ledger": LEDGER}, indent=1, ensure_ascii=False) + "\n")
    return len(top)
