"""The relationship map: formulas/map.html, "the map of how science's formulas connect".

Everything on the page comes from graph.json (built by library.graph): the nodes, the links and their notes, the
fields. The layout is computed here, at build time, so the map is the same on every visit and the browser runs no
simulation: fields sit on a ring as soft regions, each field's formulas are arranged inside their region by a small
seeded force layout (links inside the field pull together; links to other fields pull a formula towards that
field's side), and the shared building blocks sit at the centre, facing the fields that rest on them.

The page draws the map on a canvas, and has a full list view with the same search and filters, so nothing is
canvas-only. Data goes into the page only as escaped JSON (read with JSON.parse) or through E().

    map_page(g, css, shell, reverse) -> html
"""
from __future__ import annotations

import json
import math
from collections import defaultdict

from safety import E, check_id

BUILT = {"built on", "uses"}          # "this formula is computed from that one"
TYPE_ORDER = {"built on": 0, "uses": 1, "same structure": 2, "limit of": 3}


def _num(n: int) -> str:
    return f"{n:,}"


# ---- layout ---------------------------------------------------------------------------------------------------------

def _field_order(fields: list[str], weight: dict) -> list[str]:
    """Fields round the ring so that fields with many links between them sit side by side (greedy, deterministic)."""
    w = lambda a, b: weight.get((a, b) if a < b else (b, a), 0)
    total = {f: sum(w(f, g) for g in fields if g != f) for f in fields}
    order = [max(fields, key=lambda f: (total[f], f))]
    left = set(fields) - set(order)
    while left:
        end, start = order[-1], order[0]
        f = max(sorted(left), key=lambda g: (max(w(end, g), w(start, g)), total[g]))
        if w(start, f) > w(end, f):
            order.insert(0, f)
        else:
            order.append(f)
        left.remove(f)
    return order


def _relax(n: int, edges: list[tuple[int, int]], pulls: list[tuple[float, float]], r: float) -> list[list[float]]:
    """A small force layout inside a disc of radius r: start on a sunflower spiral (most-linked formulas in the
    middle), then repel, pull along links, and pull towards the other fields each formula links to."""
    golden = math.pi * (3 - math.sqrt(5))
    c = r * 0.86 / math.sqrt(max(n, 1))
    pos = [[c * math.sqrt(i + 0.5) * math.cos(i * golden), c * math.sqrt(i + 0.5) * math.sin(i * golden)]
           for i in range(n)]
    if n < 2:
        return pos
    k = r * math.sqrt(math.pi / n) * 0.62
    temp = r * 0.12
    for _ in range(70):
        disp = [[0.0, 0.0] for _ in range(n)]
        for i in range(n):
            xi, yi = pos[i]
            di = disp[i]
            for j in range(i + 1, n):
                dx, dy = xi - pos[j][0], yi - pos[j][1]
                d2 = dx * dx + dy * dy or 0.01
                f = k * k / d2
                di[0] += dx * f
                di[1] += dy * f
                disp[j][0] -= dx * f
                disp[j][1] -= dy * f
        for i, j in edges:
            dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
            d = math.hypot(dx, dy) or 0.01
            f = d / k
            disp[i][0] -= dx * f
            disp[i][1] -= dy * f
            disp[j][0] += dx * f
            disp[j][1] += dy * f
        for i, (px, py) in enumerate(pulls):
            disp[i][0] += px * k * 0.9
            disp[i][1] += py * k * 0.9
        for i in range(n):
            dx, dy = disp[i]
            d = math.hypot(dx, dy)
            if d > 0:
                s = min(d, temp) / d
                pos[i][0] += dx * s
                pos[i][1] += dy * s
            d = math.hypot(*pos[i])
            if d > r - 6:
                pos[i][0] *= (r - 6) / d
                pos[i][1] *= (r - 6) / d
        temp *= 0.955
    return pos


def layout(g: dict) -> dict:
    """World coordinates for every node and field region. Deterministic: the same graph gives the same map."""
    nodes = g["nodes"]
    idx = {n["id"]: i for i, n in enumerate(nodes)}
    fld = [n["field"] for n in nodes]
    by_field = defaultdict(list)
    for i, n in enumerate(nodes):
        if n["kind"] == "formula":
            by_field[n["field"]].append(i)
    weight, adj = defaultdict(int), defaultdict(set)
    for l in g["links"]:
        a, b = idx.get(l["from"]), idx.get(l["to"])
        if a is None or b is None or a == b:
            continue
        adj[a].add(b)
        adj[b].add(a)
        fa, fb = fld[a], fld[b]
        if fa != fb and "shared" not in (fa, fb):
            weight[(fa, fb) if fa < fb else (fb, fa)] += 1
    fields = [f for f in g["fields"] if by_field.get(f)] + sorted(f for f in by_field if f not in g["fields"])
    order = _field_order(fields, weight)
    radius = {f: 14.0 * math.sqrt(len(by_field[f])) + 26 for f in order}
    gap = 34.0
    span = {f: 2 * radius[f] + gap for f in order}
    ring = sum(span.values()) / (2 * math.pi)
    centre, a = {}, -math.pi / 2
    for f in order:
        da = 2 * math.pi * span[f] / sum(span.values())
        mid = a + da / 2
        centre[f] = (ring * math.cos(mid), ring * math.sin(mid))
        a += da
    xy = [None] * len(nodes)
    for f in order:
        members = sorted(by_field[f], key=lambda i: (-len(adj[i]), nodes[i]["id"]))
        local = {i: k for k, i in enumerate(members)}
        edges = sorted({(min(local[i], local[j]), max(local[i], local[j]))
                        for i in members for j in adj[i] if j in local and i != j})
        cx, cy = centre[f]
        pulls = []
        for i in members:
            px = py = 0.0
            outs = [j for j in adj[i] if fld[j] != f]
            for j in outs:
                tx, ty = centre.get(fld[j], (0.0, 0.0))
                dx, dy = tx - cx, ty - cy
                d = math.hypot(dx, dy) or 1
                px += dx / d
                py += dy / d
            s = math.sqrt(len(outs)) if outs else 1
            pulls.append((px / s * 0.5, py / s * 0.5))
        pos = _relax(len(members), edges, pulls, radius[f])
        for i, (x, y) in zip(members, pos):
            xy[i] = (cx + x, cy + y)
    pieces = sorted((i for i, n in enumerate(nodes) if n["kind"] != "formula"), key=lambda i: nodes[i]["id"])
    ang = []
    for i in pieces:
        sx = sy = 0.0
        for j in adj[i]:
            if xy[j] is not None:
                d = math.hypot(*xy[j]) or 1
                sx += xy[j][0] / d
                sy += xy[j][1] / d
        ang.append([math.atan2(sy, sx) if (sx or sy) else 0.0, i])
    ang.sort()
    gapa = 2 * math.pi / max(len(ang), 1) * 0.7          # keep the hubs apart
    for _ in range(40):
        for k in range(len(ang)):
            nxt = ang[(k + 1) % len(ang)]
            diff = (nxt[0] - ang[k][0]) % (2 * math.pi) if len(ang) > 1 else 9
            if diff < gapa:
                push = (gapa - diff) / 2
                ang[k][0] -= push
                nxt[0] += push
    for k, (t, i) in enumerate(ang):
        rr = ring * (0.24 if k % 2 == 0 else 0.34)
        xy[i] = (rr * math.cos(t), rr * math.sin(t))
    for i, p in enumerate(xy):        # a node in no known field (should not happen): park it at the centre
        if p is None:
            xy[i] = (0.0, 0.0)
    return {"order": order, "centre": centre, "radius": radius, "ring": ring, "xy": xy, "adj": adj, "idx": idx}


# ---- tour: the most striking cross-field links, from the data -------------------------------------------------------

def tour(g: dict, lay: dict, labels: dict, n_links: int = 9) -> list[dict]:
    nodes, idx, adj = g["nodes"], lay["idx"], lay["adj"]
    fld = [n["field"] for n in nodes]
    reach = lambda ids: {fld[j] for i in ids for j in adj[i] if fld[j] != "shared"} | \
                        {fld[i] for i in ids if fld[i] != "shared"}
    out = []
    pieces = [i for i, n in enumerate(nodes) if n["kind"] != "formula"]
    rows = []
    for i in pieces:
        forms = [j for j in adj[i] if nodes[j]["kind"] == "formula"]
        fs = {fld[j] for j in forms}
        if len(fs) >= 2:
            rows.append((-len(forms), -len(fs), nodes[i]["id"], i, len(forms), len(fs)))
    for _, _, _, i, nf, nfs in sorted(rows)[:3]:
        out.append({"kind": "piece", "a": i, "count": nf, "fields": nfs,
                    "text": f"One piece of mathematics behind {nf} formulas in {nfs} fields."})
    cands = []
    for k, l in enumerate(g["links"]):
        a, b = idx.get(l["from"]), idx.get(l["to"])
        if a is None or b is None or "shared" in (fld[a], fld[b]) or fld[a] == fld[b] or not l.get("note"):
            continue
        r = len(reach([a, b]))
        cands.append((-r, TYPE_ORDER.get(l["type"], 9), -(len(adj[a]) + len(adj[b])), l["from"], l["to"], k, a, b, r))
    used_pairs, used_nodes = set(), set()
    for *_, k, a, b, r in sorted(cands):
        pair = tuple(sorted((fld[a], fld[b])))
        if pair in used_pairs or a in used_nodes or b in used_nodes:
            continue
        used_pairs.add(pair)
        used_nodes.update((a, b))
        out.append({"kind": "link", "link": k, "a": a, "b": b, "reach": r})
        if sum(1 for x in out if x["kind"] == "link") >= n_links:
            break
    return out


# ---- the page -------------------------------------------------------------------------------------------------------

ICON_SEARCH = ('<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.75"/>'
               '<path d="M12.8 12.8 17 17"/></svg>')
ICON_PATH = ('<svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="4.5" cy="15.5" r="2"/><circle cx="15.5" cy="4.5" r="2"/>'
             '<path d="M6.3 14.2c3.5-1 2-5.4 4.7-7.2.9-.6 1.9-.9 2.8-1.1"/></svg>')
ICON_PLUS = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg>'
ICON_MINUS = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12"/></svg>'
ICON_FIT = ('<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M3.5 7.5v-4h4M12.5 3.5h4v4M16.5 12.5v4h-4M7.5 16.5h-4v-4"/></svg>')
ICON_X = '<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/></svg>'

CSS = """
html body main{max-width:84rem}
.a-path[hidden],.a-stage[hidden],.a-group[hidden],.a-sug[hidden],.a-err[hidden],.a-about[hidden],.a-open[hidden]{display:none!important}
.a-head{max-width:53.75rem;margin:0 auto;text-align:center;padding:2.25rem 0 1.25rem}
.a-head .crumbs{text-align:left}
.a-h1{font-size:clamp(2rem,5.4vw,3.5rem);line-height:1.05;letter-spacing:-.03em;margin:0 auto .75rem;max-width:15em;font-weight:700}
.a-sub{color:var(--mut);font-size:clamp(1.0625rem,2vw,1.3125rem);line-height:1.4;max-width:36em;margin:0 auto 1.5rem}
.a-stats{display:flex;justify-content:center;gap:clamp(1.25rem,5vw,3.5rem);flex-wrap:wrap;margin:0 0 .5rem}
.a-stats div{min-width:6rem}.a-stats b{display:block;font-size:clamp(1.75rem,4vw,2.5rem);letter-spacing:-.03em;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.a-stats span{color:var(--mut);font-size:.875rem}
.a-tools{display:flex;gap:.625rem;align-items:center;flex-wrap:wrap;margin:1.5rem 0 .625rem}
.a-search{position:relative;flex:1 1 18rem;max-width:32rem}
.a-search svg,.a-btn svg,.a-zoom svg,.a-x svg{width:1.125rem;height:1.125rem;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.a-search>svg{position:absolute;left:.8rem;top:50%;transform:translateY(-50%);color:var(--mut);pointer-events:none}
.a-in{width:100%;font:inherit;font-size:1.0625rem;min-height:2.75rem;padding:.5rem .875rem .5rem 2.4rem;border-radius:12px;border:1px solid var(--line);background:var(--bg);color:var(--fg)}
.a-in::placeholder{color:var(--mut)}
.a-in:focus-visible,.a-btn:focus-visible,.a-chip:focus-visible,.a-seg button:focus-visible,.a-zoom button:focus-visible,.a-card:focus-visible,.a-x:focus-visible,.a-con button:focus-visible,.a-open:focus-visible,.a-row a:focus-visible,.a-row button:focus-visible{outline:3px solid var(--acc);outline-offset:2px}
.a-sug{position:absolute;z-index:30;left:0;right:0;top:calc(100% + .375rem);margin:0;padding:.375rem;list-style:none;background:var(--bg);border:1px solid var(--line);border-radius:14px;box-shadow:0 14px 40px rgba(0,0,0,.16);max-height:22rem;overflow:auto}
.a-sug li{display:flex;flex-direction:column;justify-content:center;min-height:2.75rem;padding:.375rem .75rem;border-radius:9px;cursor:pointer;margin:0}
.a-sug li span{color:var(--mut);font-size:.8125rem}.a-sug li[aria-selected=true],.a-sug li:hover{background:var(--card)}
.a-sug li[aria-selected=true]{box-shadow:inset 3px 0 0 var(--acc)}
.a-seg{display:inline-flex;background:var(--card);border-radius:10px;padding:.1875rem}
.a-seg button{font:inherit;font-size:.9375rem;border:0;background:transparent;color:var(--fg);min-height:2.75rem;min-width:4.25rem;padding:0 .875rem;border-radius:8px;cursor:pointer}
.a-seg button[aria-pressed=true]{background:var(--bg);box-shadow:0 1px 3px rgba(0,0,0,.18);font-weight:600}
.a-btn{display:inline-flex;align-items:center;gap:.4rem;font:inherit;font-size:.9375rem;min-height:2.75rem;padding:0 .95rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer}
.a-btn[aria-expanded=true]{border-color:var(--acc);color:var(--acc)}
.a-chips{display:flex;gap:.5rem;overflow-x:auto;scrollbar-width:none;padding:.25rem .125rem .625rem;margin:0 -.125rem;-webkit-mask-image:linear-gradient(90deg,#000 94%,transparent);mask-image:linear-gradient(90deg,#000 94%,transparent)}
.a-chips::-webkit-scrollbar{display:none}
.a-chip{flex:none;font:inherit;font-size:.875rem;min-height:2.75rem;padding:0 .95rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer;white-space:nowrap}
.a-chip span{color:var(--mut);margin-left:.3rem;font-variant-numeric:tabular-nums}
.a-chip[aria-pressed=true]{background:var(--acc);border-color:var(--acc);color:#fff}.a-chip[aria-pressed=true] span{color:#fff;opacity:.85}
.a-path{display:flex;gap:.625rem;flex-wrap:wrap;align-items:center;background:var(--card);border-radius:16px;padding:.75rem;margin:0 0 .75rem}
.a-path .a-search{flex:1 1 14rem}.a-path label{font-size:.875rem;color:var(--mut);margin-right:-.25rem}
.a-pathout{flex:1 1 100%;margin:0;font-size:.9375rem;display:flex;flex-wrap:wrap;gap:.375rem;align-items:center}
.a-pathout button{font:inherit;font-size:.875rem;min-height:2.75rem;padding:0 .75rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer}
.a-stage{position:relative;height:clamp(28rem,76vh,54rem);border-radius:24px;overflow:hidden;background:var(--a-bg);isolation:isolate}
.a-stage canvas{position:absolute;inset:0;width:100%;height:100%;display:block;touch-action:none;cursor:grab}
.a-stage canvas.drag{cursor:grabbing}.a-stage canvas.hot{cursor:pointer}
.a-focus{position:absolute;inset:0;border-radius:24px;pointer-events:none}
.a-kb:focus-visible+.a-focus{box-shadow:inset 0 0 0 3px var(--acc)}
.a-kb{position:absolute;width:1px;height:1px;opacity:0;overflow:hidden}
.a-zoom{position:absolute;left:.875rem;bottom:.875rem;display:flex;flex-direction:column;background:color-mix(in srgb,var(--bg) 82%,transparent);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border-radius:14px;box-shadow:0 2px 14px rgba(0,0,0,.12);overflow:hidden}
.a-zoom button{width:2.75rem;height:2.75rem;display:grid;place-items:center;border:0;background:transparent;color:var(--fg);cursor:pointer}
.a-zoom button+button{border-top:1px solid var(--line)}.a-zoom button:hover{background:var(--card)}
.a-legend{position:absolute;left:.875rem;top:.875rem;display:flex;gap:1rem;flex-wrap:wrap;align-items:center;font-size:.8125rem;color:var(--fg);background:color-mix(in srgb,var(--bg) 82%,transparent);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border-radius:12px;padding:.5rem .8rem;box-shadow:0 2px 14px rgba(0,0,0,.10);max-width:calc(100% - 20rem)}
.a-legend i{display:inline-block;vertical-align:middle;margin-right:.375rem}
.a-legend .dot{width:.5rem;height:.5rem;border-radius:50%;background:var(--fg);opacity:.6}
.a-legend .hub{width:.75rem;height:.75rem;border-radius:50%;background:var(--acc);box-shadow:0 0 0 3px color-mix(in srgb,var(--acc) 30%,transparent)}
.a-legend .arc{width:1.25rem;height:.5rem;border:1.5px solid var(--acc);border-color:var(--acc) transparent transparent;border-radius:50% 50% 0 0;opacity:.8}
.a-hint{position:absolute;right:.875rem;top:.875rem;font-size:.8125rem;color:var(--mut);background:color-mix(in srgb,var(--bg) 82%,transparent);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);border-radius:999px;padding:.375rem .75rem;transition:opacity .4s}
.a-sheet{position:absolute;z-index:5;right:.875rem;top:.875rem;bottom:.875rem;width:min(23rem,calc(100% - 1.75rem));display:flex;flex-direction:column;background:color-mix(in srgb,var(--bg) 90%,transparent);backdrop-filter:saturate(180%) blur(24px);-webkit-backdrop-filter:saturate(180%) blur(24px);border-radius:20px;box-shadow:0 10px 40px rgba(0,0,0,.18);overflow:hidden}
.a-sheet[hidden]{display:none}
.a-sh{padding:1.125rem 1.25rem .75rem;position:relative}
.a-grab{display:none}
.a-kind{font-size:.75rem;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--acc);margin:0 2.5rem .25rem 0}
.a-sheet h2{font-size:1.375rem;line-height:1.2;letter-spacing:-.01em;margin:0 2.5rem .375rem 0}
.a-meta{color:var(--mut);font-size:.9375rem;margin:0 0 .25rem}.a-err{font-size:.9375rem;margin:0 0 .25rem}
.a-about{font-size:.9375rem;margin:.375rem 0 0}
.a-x{position:absolute;right:.625rem;top:.625rem;width:2.75rem;height:2.75rem;display:grid;place-items:center;border:0;border-radius:50%;background:transparent;color:var(--mut);cursor:pointer}
.a-x:hover{background:var(--card)}
.a-open{display:flex;align-items:center;justify-content:center;gap:.25rem;margin:.875rem 0 0;min-height:2.75rem;border-radius:12px;background:#0071e3;color:#fff!important;font-weight:600;font-size:1rem}
.a-open:hover{text-decoration:none;filter:brightness(1.08)}
.a-sb{overflow:auto;padding:0 1.25rem 1.25rem;flex:1;overscroll-behavior:contain}
.a-sb h3{font-size:.8125rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);margin:1rem 0 .375rem}
.a-con{list-style:none;margin:0;padding:0;background:var(--card);border-radius:14px;overflow:hidden}
.a-con li{margin:0;border-top:1px solid var(--line)}.a-con li:first-child{border-top:0}
.a-con button{display:block;width:100%;text-align:left;font:inherit;border:0;background:transparent;color:var(--fg);padding:.625rem .875rem;min-height:2.75rem;cursor:pointer}
.a-con button:hover{background:var(--line)}
.a-con b{display:block;font-weight:600;font-size:.9375rem}.a-con small{display:block;color:var(--mut);font-size:.8125rem;line-height:1.35;margin-top:.125rem}
.a-con em{font-style:normal;color:var(--acc)}
.a-tour{margin:2.75rem 0 0}
.a-tour h2,.a-read h2,.a-list h2{font-size:clamp(1.5rem,3.4vw,2rem);letter-spacing:-.02em;margin:0 0 .375rem}
.a-lead{color:var(--mut);margin:0 0 1rem;max-width:44em}
.a-cards{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(16.5rem,19rem);gap:.875rem;overflow-x:auto;scroll-snap-type:x mandatory;padding:.25rem .125rem 1rem;scrollbar-width:thin}
.a-card{scroll-snap-align:start;text-align:left;font:inherit;border:1px solid transparent;background:var(--card);color:var(--fg);border-radius:20px;padding:1.125rem 1.25rem;cursor:pointer;display:flex;flex-direction:column;gap:.375rem;height:100%;min-height:13.5rem}
.a-card:hover{border-color:var(--line)}.a-card[aria-pressed=true]{border-color:var(--acc);box-shadow:0 0 0 1px var(--acc)}
.a-card .k{font-size:.75rem;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--acc)}
.a-card b{font-size:1.0625rem;line-height:1.3}.a-card .n{color:var(--mut);font-size:.875rem;line-height:1.4;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.a-card .r{margin-top:auto;font-size:.8125rem;color:var(--mut)}
.a-read{margin:2.5rem 0 0;display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:.875rem}
.a-read>div{background:var(--card);border-radius:20px;padding:1.125rem 1.25rem}.a-read h3{margin:0 0 .25rem;font-size:1.0625rem}
.a-read p{margin:0;color:var(--mut);font-size:.9375rem}.a-read .c{color:var(--fg);font-variant-numeric:tabular-nums}
.a-list{margin:0}.a-list[hidden]{display:none}
.a-count{color:var(--mut);font-size:.9375rem;margin:.25rem 0 1rem}
.a-group h3{font-size:1.125rem;margin:1.5rem 0 .5rem}.a-group h3 span{color:var(--mut);font-weight:400}
.a-rows{list-style:none;margin:0;padding:0;background:var(--card);border-radius:16px;overflow:hidden}
.a-row{display:flex;align-items:center;gap:.5rem;margin:0;border-top:1px solid var(--line);padding:0 .5rem 0 0}
.a-row:first-child{border-top:0}.a-row[hidden]{display:none}
.a-row a,.a-row .t{flex:1;display:flex;flex-direction:column;justify-content:center;min-height:3.25rem;padding:.5rem 1rem;color:var(--fg)}
.a-row a:hover{text-decoration:none;background:var(--line)}
.a-row small{color:var(--mut);font-size:.8125rem}
.a-row button{flex:none;font:inherit;font-size:.875rem;min-height:2.75rem;padding:0 .875rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--acc);cursor:pointer}
.a-foot{margin:1.75rem 0 0}
@media (max-width:760px){
 .a-head{padding-top:1.5rem;text-align:left}.a-sub{margin-left:0}.a-stats{display:grid;grid-template-columns:repeat(3,auto);justify-content:start;gap:1.25rem}.a-stats div{min-width:0}.a-stats b{font-size:1.625rem}.a-stats span{font-size:.8125rem;line-height:1.25;display:block}
 .a-stage{height:68vh;border-radius:18px;margin:0 -.5rem}
 .a-legend{display:none}.a-hint{left:.875rem;right:auto}
 .a-sheet{position:fixed;left:0;right:0;bottom:0;top:auto;width:auto;max-height:62vh;border-radius:20px 20px 0 0;box-shadow:0 -8px 40px rgba(0,0,0,.22);padding-bottom:env(safe-area-inset-bottom)}
 .a-grab{display:block;width:2.25rem;height:.3125rem;border-radius:3px;background:var(--line);margin:.5rem auto 0}
 .a-search{flex-basis:100%;max-width:none}
}
"""

JS = r"""(()=>{'use strict';
const D=JSON.parse(document.getElementById('a-data').textContent);
const $=s=>document.getElementById(s),RM=matchMedia('(prefers-reduced-motion: reduce)'),ID=/^[a-z0-9-]{3,60}$/;
const N=D.nodes.map((a,i)=>({i,id:a[0],t:a[1],piece:a[2]===1,f:a[3],x:a[4],y:a[5],err:a[6],about:a[7],adj:[],sx:0,sy:0}));
const F=D.fields.map((a,i)=>({i,key:a[0],label:a[1],x:a[2],y:a[3],r:a[4],n:a[5]}));
const byId=new Map(N.map(n=>[n.id,n]));
const L=D.links.map((a,k)=>{const l={k,a:N[a[0]],b:N[a[1]],type:D.types[a[2]],note:a[3]};l.cross=l.a.f>=0&&l.b.f>=0&&l.a.f!==l.b.f;l.piece=l.a.piece||l.b.piece;
 l.a.adj.push(l);l.b.adj.push(l);return l});
N.forEach(n=>{n.deg=n.adj.length;const nb=new Set(n.adj.map(l=>l.a===n?l.b:l.a));n.nb=nb;
 n.rw=n.piece?6+1.9*Math.sqrt(n.adj.filter(l=>!(l.a===n?l.b:l.a).piece).length):2.2+1.0*Math.sqrt(n.deg)});
const fieldOf=n=>n.f>=0?F[n.f].label:'Shared building block';
const shortT=(t,m)=>t.length>m?t.slice(0,m-1).trimEnd()+'…':t;
const live=$('a-live');const say=t=>{live.textContent='';setTimeout(()=>{live.textContent=t},40)};
// ---------- canvas
const stage=$('a-stage'),cv=$('a-cv'),ctx=cv.getContext('2d'),kb=$('a-kb');
let moved0=false,W=0,H=0,dpr=1,cam={x:0,y:0,k:1},fitK=1,col={},intro=RM.matches?1:0,introT0=0;
let sel=null,hov=null,fieldF=-1,pinLink=null,path=null,focusSet=null,need=false;
function hex(c){c=c.trim();if(c[0]==='#'){if(c.length===4)c='#'+c[1]+c[1]+c[2]+c[2]+c[3]+c[3];return[parseInt(c.slice(1,3),16),parseInt(c.slice(3,5),16),parseInt(c.slice(5,7),16)]}
 const m=c.match(/\d+(\.\d+)?/g);return m?m.slice(0,3).map(Number):[0,0,0]}
function theme(){const s=getComputedStyle(document.documentElement),g=v=>hex(s.getPropertyValue(v)||'#000');
 const st=getComputedStyle(stage);col={fg:g('--fg'),acc:g('--acc'),mut:g('--mut'),bg:hex(st.getPropertyValue('--a-bg')||'#fff'),dark:matchMedia('(prefers-color-scheme: dark)').matches};req()}
const rgba=(c,a)=>`rgba(${c[0]},${c[1]},${c[2]},${a})`;
function size(){const r=stage.getBoundingClientRect();if(r.width<10||r.height<10)return;dpr=Math.min(devicePixelRatio||1,2);W=r.width;H=r.height;cv.width=Math.round(W*dpr);cv.height=Math.round(H*dpr);
 fitK=Math.min(W,H)/(2*D.extent);if(!moved0&&!sel&&!path&&fieldF<0)cam=home();req()}
function home(){return{x:0,y:0,k:fitK*(W<560?.94:1)}}
const sx=x=>(x-cam.x)*cam.k+W/2,sy=y=>(y-cam.y)*cam.k+H/2;
const wx=x=>(x-W/2)/cam.k+cam.x,wy=y=>(y-H/2)/cam.k+cam.y;
function req(){if(!need){need=true;requestAnimationFrame(draw)}}
let fly=null;
function flyTo(t,ms){const k=Math.max(fitK*.6,Math.min(t.k,fitK*14));if(RM.matches||!ms){cam={x:t.x,y:t.y,k};fly=null;req();return}
 fly={a:{...cam},b:{x:t.x,y:t.y,k},t0:performance.now(),ms};req()}
function fitNodes(ns,pad){if(!ns.length)return;let x0=1e9,y0=1e9,x1=-1e9,y1=-1e9;ns.forEach(n=>{x0=Math.min(x0,n.x);y0=Math.min(y0,n.y);x1=Math.max(x1,n.x);y1=Math.max(y1,n.y)});
 const sheetW=(!$('a-sheet').hidden&&W>760)?Math.min(368,W*.45):0,sheetH=(!$('a-sheet').hidden&&W<=760)?H*.0:0;
 const k=Math.min((W-sheetW-2*pad)/Math.max(x1-x0,60),(H-sheetH-2*pad)/Math.max(y1-y0,60));
 flyTo({x:(x0+x1)/2+sheetW/2/k,y:(y0+y1)/2,k:Math.min(k,fitK*5)},650)}
const ease=t=>t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2,easeOut=t=>1-Math.pow(1-t,3);
function nbOf(n){const s=new Set([n]);n.nb.forEach(m=>s.add(m));return s}
function computeFocus(){const f=hov||sel;if(path){focusSet=new Set(path.nodes);return}
 focusSet=f?nbOf(f):null;if(pinLink){focusSet=new Set([pinLink.a,pinLink.b])}}
function pos(n,e){if(e>=1)return[n.x,n.y];const c=n.f>=0?F[n.f]:{x:0,y:0};const t=.35+.65*e;return[c.x+(n.x-c.x)*t,c.y+(n.y-c.y)*t]}
function draw(now){need=false;if(!W||stage.hidden)return;now=now||performance.now();
 if(fly){const t=Math.min(1,(now-fly.t0)/fly.ms),e=ease(t);cam={x:fly.a.x+(fly.b.x-fly.a.x)*e,y:fly.a.y+(fly.b.y-fly.a.y)*e,k:Math.exp(Math.log(fly.a.k)+(Math.log(fly.b.k)-Math.log(fly.a.k))*e)};if(t>=1)fly=null;else req()}
 let e=1;if(intro<1){if(!introT0)introT0=now;intro=Math.min(1,(now-introT0)/1300);e=easeOut(intro);if(intro<1)req()}
 computeFocus();
 ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,W,H);
 const k=cam.k,fg=col.fg,acc=col.acc,dark=col.dark;
 N.forEach(n=>{const p=pos(n,e);n.sx=sx(p[0]);n.sy=sy(p[1]);n.rs=Math.max(1.5,n.rw*(W<560?.58:.72)*Math.pow(Math.min(k/fitK,8),.5))});
 // regions
 F.forEach(f=>{const r=f.r*k*(.35+.65*e);const on=fieldF<0||fieldF===f.i;ctx.beginPath();ctx.arc(sx(f.x),sy(f.y),r,0,7);
  ctx.fillStyle=rgba(fg,(dark?.055:.045)*(on?1:.45)*e);ctx.fill();ctx.lineWidth=1;ctx.strokeStyle=rgba(fg,(fieldF===f.i?.22:dark?.09:.08)*e);ctx.stroke()});
 // centre glow behind the shared building blocks
 const g0=ctx.createRadialGradient(sx(0),sy(0),0,sx(0),sy(0),D.ring*.5*k);g0.addColorStop(0,rgba(acc,dark?.16:.09));g0.addColorStop(1,rgba(acc,0));
 ctx.fillStyle=g0;ctx.globalAlpha=e;ctx.fillRect(0,0,W,H);ctx.globalAlpha=1;
 // links
 const fade=focusSet||fieldF>=0;const la=e*e;
 const curve=(l)=>{const a=l.a,b=l.b;ctx.moveTo(a.sx,a.sy);if(l.cross){const mx=(a.sx+b.sx)/2,my=(a.sy+b.sy)/2,cx0=sx(0),cy0=sy(0);ctx.quadraticCurveTo(mx+(cx0-mx)*.55,my+(cy0-my)*.55,b.sx,b.sy)}else ctx.lineTo(b.sx,b.sy)};
 const lw=Math.max(.5,Math.min(1.1,.55*Math.sqrt(k/fitK)));
 const groups=[[l=>!l.cross&&!l.piece,rgba(fg,(dark?.13:.11)*(fade?.35:1)*la)],[l=>l.cross,rgba(acc,(dark?.15:.10)*(fade?.3:1)*la)],[l=>l.piece,rgba(acc,(dark?.5:.42)*(fade?.3:1)*la)]];
 ctx.lineWidth=lw;
 groups.forEach(([test,style])=>{ctx.beginPath();for(const l of L){if(!test(l))continue;if(fieldF>=0&&!focusSet&&l.a.f!==fieldF&&l.b.f!==fieldF)continue;curve(l)}ctx.strokeStyle=style;ctx.stroke()});
 if(fieldF>=0&&!focusSet){ctx.beginPath();for(const l of L)if(l.a.f===fieldF||l.b.f===fieldF)curve(l);ctx.strokeStyle=rgba(acc,.38*la);ctx.lineWidth=lw*1.2;ctx.stroke()}
 if(focusSet){const f=hov||sel;ctx.beginPath();let hl=[];
  if(path)hl=path.links;else if(pinLink)hl=[pinLink];else if(f)hl=f.adj;
  hl.forEach(curve);ctx.strokeStyle=rgba(acc,.9);ctx.lineWidth=Math.max(1.4,lw*2.2);ctx.stroke()}
 // nodes
 const inView=n=>n.sx>-30&&n.sx<W+30&&n.sy>-30&&n.sy<H+30;
 ctx.beginPath();N.forEach(n=>{if(n.piece||!inView(n))return;const dim=(focusSet&&!focusSet.has(n))||(fieldF>=0&&n.f!==fieldF&&!focusSet);if(dim)return;ctx.moveTo(n.sx+n.rs,n.sy);ctx.arc(n.sx,n.sy,n.rs,0,7)});
 ctx.fillStyle=rgba(fg,(dark?.7:.6)*e);ctx.fill();
 ctx.beginPath();N.forEach(n=>{if(n.piece||!inView(n))return;const dim=(focusSet&&!focusSet.has(n))||(fieldF>=0&&n.f!==fieldF&&!focusSet);if(!dim)return;ctx.moveTo(n.sx+n.rs,n.sy);ctx.arc(n.sx,n.sy,n.rs,0,7)});
 ctx.fillStyle=rgba(fg,(dark?.16:.13)*e);ctx.fill();
 if(focusSet){ctx.beginPath();focusSet.forEach(n=>{if(n.piece)return;ctx.moveTo(n.sx+n.rs+.5,n.sy);ctx.arc(n.sx,n.sy,n.rs+.5,0,7)});ctx.fillStyle=rgba(acc,1);ctx.fill()}
 N.forEach(n=>{if(!n.piece)return;const dim=focusSet&&!focusSet.has(n);const r=n.rs;
  const g=ctx.createRadialGradient(n.sx,n.sy,r*.4,n.sx,n.sy,r*3.2);g.addColorStop(0,rgba(acc,(dim?.08:.38)*e));g.addColorStop(1,rgba(acc,0));
  ctx.fillStyle=g;ctx.beginPath();ctx.arc(n.sx,n.sy,r*3.2,0,7);ctx.fill();
  ctx.beginPath();ctx.arc(n.sx,n.sy,r,0,7);ctx.fillStyle=rgba(acc,(dim?.35:1)*e);ctx.fill();
  ctx.lineWidth=2;ctx.strokeStyle=rgba(col.bg,.9*e);ctx.stroke()});
 const s=sel;if(s){ctx.beginPath();ctx.arc(s.sx,s.sy,s.rs+5,0,7);ctx.lineWidth=2.5;ctx.strokeStyle=rgba(acc,1);ctx.stroke();ctx.beginPath();ctx.arc(s.sx,s.sy,s.rs+2,0,7);ctx.lineWidth=2.5;ctx.strokeStyle=rgba(col.bg,1);ctx.stroke()}
 if(e<.6)return;
 // labels: fields first, then the focus, the hubs and the most-linked formulas that fit
 const boxes=[];const free=(x,y,w,h)=>{for(const b of boxes)if(x<b[0]+b[2]&&x+w>b[0]&&y<b[1]+b[3]&&y+h>b[1])return false;boxes.push([x,y,w,h]);return true};
 const la2=(e-.6)/.4;ctx.textBaseline='middle';ctx.lineJoin='round';
 const label=(text,x,y,font,color,align,force)=>{ctx.font=font;const w=ctx.measureText(text).width,h=parseFloat(font.match(/(\d+)px/)[1])+4;
  const bx=align==='center'?x-w/2:align==='right'?x-w:x;if(!force&&(bx<4||bx+w>W-4))return false;if(!free(bx-3,y-h/2,w+6,h)&&!force)return false;ctx.textAlign=align;
  ctx.lineWidth=4;ctx.strokeStyle=rgba(col.bg,.92*la2);ctx.strokeText(text,x,y);ctx.fillStyle=color;ctx.fillText(text,x,y);return true};
 const SF='-apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif';
 const todo=[];
 if(s)todo.push([s,0]);if(hov&&hov!==s)todo.push([hov,0]);
 if(focusSet)focusSet.forEach(n=>{if(n!==s&&n!==hov)todo.push([n,1])});
 N.forEach(n=>{if(n.piece&&!(focusSet&&focusSet.has(n)))todo.push([n,2])});
 todo.forEach(([n,p])=>{if(!inView(n))return;const big=p===0;label(shortT(n.t,big?60:34),n.sx+n.rs+6,n.sy,`${big?600:n.piece?600:400} ${big?14:n.piece?12.5:12}px ${SF}`,rgba(fg,(focusSet&&!focusSet.has(n)?.4:big||n.piece?1:.92)*la2),'left',big)});
 F.forEach(f=>{const d=Math.hypot(f.x,f.y)||1,ux=f.x/d,uy=f.y/d,x=sx(f.x)+ux*(f.r*k+10),y=sy(f.y)+uy*(f.r*k+12);if(x<-160||x>W+160||y<-20||y>H+20)return;const on=fieldF<0||fieldF===f.i;const al=ux>.35?'left':ux<-.35?'right':'center';
  label(W<560&&k<fitK*1.6?shortT(f.label,18).toUpperCase():f.label.toUpperCase(),x,y,`600 ${W<560?10:11}px ${SF}`,rgba(col.mut,(on?1:.5)*la2),al,false)});
 if(!focusSet||path){const minR=k>fitK*2.2?0:k>fitK*1.4?3.2:99;
  const cand=N.filter(n=>!n.piece&&inView(n)&&n.rs>=minR&&(fieldF<0||n.f===fieldF)).sort((a,b)=>b.deg-a.deg).slice(0,140);
  cand.forEach(n=>label(shortT(n.t,30),n.sx+n.rs+5,n.sy,`400 12px ${SF}`,rgba(fg,.85*la2),'left',false))}
}
// ---------- hit testing
function hit(px,py){let best=null,bd=1e9;for(const n of N){const dx=n.sx-px,dy=n.sy-py,d=Math.hypot(dx,dy),lim=Math.max(n.rs+4,W<760?22:12);if(d<lim&&d-n.rs<bd){bd=d-n.rs;best=n}}return best}
// ---------- selection and the sheet
const sheet=$('a-sheet');
function select(n,opts={}){sel=n;pinLink=opts.link||null;if(!opts.keepPath)path=null;
 if(!n){sheet.hidden=true;history.replaceState(null,'',location.pathname+location.search);req();return}
 renderSheet(n);sheet.hidden=false;
 if(ID.test(n.id))history.replaceState(null,'','#'+n.id);
 if(opts.fit)fitNodes(opts.fit,60);else if(opts.fly!==false)fitNodes([...nbOf(n)],70);
 say(`${n.t}. ${fieldOf(n)}. ${n.deg} connection${n.deg===1?'':'s'}.${n.piece?'':' Press Enter to open its page.'}`);req()}
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e}
const REV=D.reverse;
function renderSheet(n){$('a-skind').textContent=n.piece?'Shared building block':fieldOf(n);$('a-st').textContent=n.t;
 const forms=n.adj.map(l=>l.a===n?l.b:l.a).filter(m=>!m.piece),fs=new Set(forms.map(m=>m.f));
 $('a-smeta').textContent=n.piece?`${forms.length} formula${forms.length===1?'':'s'} in ${fs.size} field${fs.size===1?'':'s'} rest on it`:`${n.deg} connection${n.deg===1?'':'s'}, ${n.adj.filter(l=>l.cross).length} to other fields`;
 const er=$('a-serr');er.hidden=!n.err;er.textContent=n.err?'Largest error of the most exact formula on record: '+n.err:'';
 const ab=$('a-sabout');ab.hidden=!n.about;ab.textContent=n.about||'';
 const op=$('a-sopen');if(!n.piece&&ID.test(n.id)){op.hidden=false;op.href=n.id+'.html';op.setAttribute('aria-label','Open the formula page: '+n.t)}else op.hidden=true;
 const box=$('a-scon');box.replaceChildren();
 const groups=[['Built on',[]],['Builds on this',[]],['Other connections',[]]];
 n.adj.slice().sort((a,b)=>(b.cross-a.cross)||(a.a===n?a.b:a.a).t.localeCompare((b.a===n?b.b:b.a).t)).forEach(l=>{const out=l.a===n,m=out?l.b:l.a;
  const verb=out?l.type:(REV[l.type]||l.type);const g=D.built.includes(l.type)?(out?0:1):2;groups[g][1].push([l,m,verb])});
 groups.forEach(([h,items])=>{if(!items.length)return;box.append(el('h3',null,`${h} (${items.length})`));const ul=el('ul','a-con');
  items.forEach(([l,m,verb])=>{const li=el('li'),b=el('button');b.type='button';const bt=el('b',null,m.t);b.append(bt);
   const sm=el('small');const v=el('em',null,verb.charAt(0).toUpperCase()+verb.slice(1));sm.append(v,document.createTextNode(' · '+fieldOf(m)+(l.note?' · '+l.note:'')));b.append(sm);
   b.addEventListener('click',()=>{select(m);kb.focus({preventScroll:true})});b.addEventListener('mouseenter',()=>{hov=m;req()});b.addEventListener('mouseleave',()=>{hov=null;req()});li.append(b);ul.append(li)});box.append(ul)});
 sheet.querySelector('.a-sb').scrollTop=0}
$('a-sx').addEventListener('click',()=>{select(null);clearCards();kb.focus({preventScroll:true})});
// ---------- pointer: pan, pinch, wheel, hover, tap
const pts=new Map();let drag=null,pinch=null,moved=false;
cv.addEventListener('pointerdown',ev=>{cv.setPointerCapture(ev.pointerId);moved0=true;pts.set(ev.pointerId,[ev.offsetX,ev.offsetY]);fly=null;hideHint();
 if(pts.size===1){drag={x:ev.offsetX,y:ev.offsetY,cx:cam.x,cy:cam.y};moved=false}
 else if(pts.size===2){const[a,b]=[...pts.values()];pinch={d:Math.hypot(a[0]-b[0],a[1]-b[1]),k:cam.k,mx:(a[0]+b[0])/2,my:(a[1]+b[1])/2,wx:wx((a[0]+b[0])/2),wy:wy((a[1]+b[1])/2)};drag=null;moved=true}});
cv.addEventListener('pointermove',ev=>{if(pts.has(ev.pointerId))pts.set(ev.pointerId,[ev.offsetX,ev.offsetY]);
 if(pinch&&pts.size===2){const[a,b]=[...pts.values()];const d=Math.hypot(a[0]-b[0],a[1]-b[1]);const mx=(a[0]+b[0])/2,my=(a[1]+b[1])/2;
  cam.k=Math.max(fitK*.6,Math.min(fitK*14,pinch.k*d/pinch.d));cam.x=pinch.wx-(mx-W/2)/cam.k;cam.y=pinch.wy-(my-H/2)/cam.k;req();return}
 if(drag){const dx=ev.offsetX-drag.x,dy=ev.offsetY-drag.y;if(!moved&&Math.hypot(dx,dy)>5){moved=true;cv.classList.add('drag')}
  if(moved){cam.x=drag.cx-dx/cam.k;cam.y=drag.cy-dy/cam.k;req()}return}
 if(ev.pointerType==='mouse'){const n=hit(ev.offsetX,ev.offsetY);cv.classList.toggle('hot',!!n);if(n!==hov){hov=n;req()}}});
function up(ev){const wasTap=drag&&!moved;pts.delete(ev.pointerId);if(pts.size<2)pinch=null;cv.classList.remove('drag');
 if(wasTap){const n=hit(ev.offsetX,ev.offsetY);path=null;clearCards();if(n){select(n,{fly:false})}else select(null)}
 if(pts.size===0)drag=null;else if(pts.size===1){const[p]=[...pts.values()];drag={x:p[0],y:p[1],cx:cam.x,cy:cam.y};moved=true}}
cv.addEventListener('pointerup',up);cv.addEventListener('pointercancel',up);
cv.addEventListener('pointerleave',()=>{if(hov){hov=null;req()}});
cv.addEventListener('wheel',ev=>{ev.preventDefault();moved0=true;fly=null;hideHint();const f=Math.exp(-ev.deltaY*(ev.ctrlKey?.01:.0018));zoomAt(ev.offsetX,ev.offsetY,f)},{passive:false});
function zoomAt(px,py,f){const x=wx(px),y=wy(py);cam.k=Math.max(fitK*.6,Math.min(fitK*14,cam.k*f));cam.x=x-(px-W/2)/cam.k;cam.y=y-(py-H/2)/cam.k;req()}
$('a-zin').addEventListener('click',()=>{const t={...cam,k:cam.k*1.6};flyTo(t,280)});
$('a-zout').addEventListener('click',()=>{const t={...cam,k:cam.k/1.6};flyTo(t,280)});
$('a-zfit').addEventListener('click',()=>{flyTo(home(),500)});
const hint=$('a-hint');if(matchMedia('(pointer: coarse)').matches)hint.textContent='Drag to move · pinch to zoom · tap a dot';function hideHint(){hint.style.opacity=0}
// ---------- keyboard on the map
kb.addEventListener('focus',()=>{if(!sel)say('Map focused. Arrow keys move between formulas and their connections. Enter opens a formula. Escape clears.')});
kb.addEventListener('keydown',ev=>{const k=ev.key;
 if(k==='Escape'){if(sel){select(null);clearCards();ev.preventDefault()}return}
 if(k==='Enter'&&sel&&!sel.piece&&ID.test(sel.id)){location.href=sel.id+'.html';return}
 if(k==='+'||k==='='){zoomAt(W/2,H/2,1.4);ev.preventDefault();return}if(k==='-'||k==='_'){zoomAt(W/2,H/2,1/1.4);ev.preventDefault();return}
 if(k==='0'){flyTo(home(),400);return}
 const dir={ArrowRight:[1,0],ArrowLeft:[-1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[k];if(!dir)return;ev.preventDefault();hideHint();
 if(!sel){const c=[wx(W/2),wy(H/2)];let best=null,bd=1e18;N.forEach(n=>{if(fieldF>=0&&n.f!==fieldF)return;const d=(n.x-c[0])**2+(n.y-c[1])**2-n.deg*400;if(d<bd){bd=d;best=n}});select(best);return}
 const pick=pool=>{let best=null,bs=1e18;pool.forEach(m=>{const dx=m.x-sel.x,dy=m.y-sel.y,d=Math.hypot(dx,dy)||1,cos=(dx*dir[0]+dy*dir[1])/d;if(cos<.35)return;const s=d/(cos*cos);if(s<bs){bs=s;best=m}});return best};
 const n=pick(sel.nb)||pick(N.filter(m=>m!==sel&&(fieldF<0||m.f===fieldF)));if(n)select(n,{fly:false}),keepInView(n)});
function keepInView(n){const x=sx(n.x),y=sy(n.y),m=80;if(x<m||x>W-m-(sheet.hidden||W<=760?0:380)||y<m||y>H-m)flyTo({x:n.x+(sheet.hidden||W<=760?0:180/cam.k),y:n.y,k:Math.max(cam.k,fitK*1.8)},450);req()}
// ---------- search with suggestions (also used by the path finder)
const norm=s=>s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'').replace(/[–—-]/g,' ');
N.forEach(n=>n.q=norm(n.t+' '+n.id.replace(/-/g,' ')));
function find(q,max){q=norm(q).trim();if(!q)return[];const words=q.split(/\s+/);const out=[];
 for(const n of N){if(!words.every(w=>n.q.includes(w)))continue;const t=norm(n.t);const s=(t.startsWith(q)?0:t.includes(' '+words[0])?1:2)*1000-n.deg;out.push([s,n])}
 return out.sort((a,b)=>a[0]-b[0]).slice(0,max).map(x=>x[1])}
function combo(input,list,onPick,onType){let items=[],act=-1;
 const close=()=>{list.hidden=true;input.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');act=-1};
 const paint=()=>{[...list.children].forEach((li,i)=>li.setAttribute('aria-selected',i===act?'true':'false'));if(act>=0){input.setAttribute('aria-activedescendant',list.children[act].id);list.children[act].scrollIntoView({block:'nearest'})}};
 input.addEventListener('input',()=>{if(onType)onType(input.value);items=find(input.value,8);list.replaceChildren();act=-1;
  items.forEach((n,i)=>{const li=el('li');li.id=list.id+'-'+i;li.setAttribute('role','option');li.append(document.createTextNode(n.t),el('span',null,fieldOf(n)+' · '+n.deg+' connections'));
   li.addEventListener('pointerdown',ev=>{ev.preventDefault();input.value=n.t;close();onPick(n)});list.append(li)});
  if(items.length){list.hidden=false;input.setAttribute('aria-expanded','true')}else close();say(items.length?`${items.length} suggestion${items.length===1?'':'s'}`:'')});
 input.addEventListener('keydown',ev=>{if(ev.key==='ArrowDown'&&items.length){act=(act+1)%items.length;paint();ev.preventDefault()}
  else if(ev.key==='ArrowUp'&&items.length){act=(act-1+items.length)%items.length;paint();ev.preventDefault()}
  else if(ev.key==='Enter'){const n=items[act>=0?act:0];if(n&&!list.hidden){ev.preventDefault();input.value=n.t;close();onPick(n)}}
  else if(ev.key==='Escape'){close()}});
 input.addEventListener('blur',()=>setTimeout(close,120))}
combo($('a-q'),$('a-sug'),n=>{if(view==='list'){showView('map')}path=null;clearCards();select(n);kb.focus({preventScroll:true})},v=>{if(view==='list')filterList()});
// ---------- field chips
const chips=[...document.querySelectorAll('.a-chip')];
chips.forEach(c=>c.addEventListener('click',()=>{fieldF=c.dataset.f===''?-1:+c.dataset.f;chips.forEach(x=>x.setAttribute('aria-pressed',x===c?'true':'false'));
 path=null;pinLink=null;if(sel&&fieldF>=0&&sel.f!==fieldF)select(null);
 if(fieldF>=0){const f=F[fieldF];flyTo({x:f.x,y:f.y,k:Math.min(W,H)/(2*f.r+120)},600);say(`${f.label}: ${f.n} formulas`)}else{flyTo(home(),600);say('All fields')}
 filterList();req()}));
// ---------- map | list
let view='map';const vm=$('a-vmap'),vl=$('a-vlist'),list=$('a-list');
function showView(v){view=v;vm.setAttribute('aria-pressed',v==='map');vl.setAttribute('aria-pressed',v==='list');stage.hidden=v!=='map';list.hidden=v!=='list';
 if(v==='map'){size()}else filterList()}
vm.addEventListener('click',()=>showView('map'));vl.addEventListener('click',()=>showView('list'));
const rows=[...list.querySelectorAll('.a-row')],groupsEl=[...list.querySelectorAll('.a-group')];
function filterList(){const q=norm($('a-q').value).trim(),words=q?q.split(/\s+/):[];let c=0;
 rows.forEach(r=>{const n=byId.get(r.dataset.id);const on=n&&(fieldF<0||n.f===fieldF)&&words.every(w=>n.q.includes(w));r.hidden=!on;c+=on});
 groupsEl.forEach(g=>{g.hidden=!g.querySelector('.a-row:not([hidden])')});
 $('a-count').textContent=`Showing ${c.toLocaleString()} of ${rows.length.toLocaleString()}`}
list.addEventListener('click',ev=>{const b=ev.target.closest('button[data-show]');if(!b)return;const n=byId.get(b.dataset.show);if(!n)return;showView('map');stage.scrollIntoView({block:'center',behavior:RM.matches?'auto':'smooth'});select(n);kb.focus({preventScroll:true})});
// ---------- surprising connections
const cards=[...document.querySelectorAll('.a-card')];
function clearCards(){cards.forEach(c=>c.setAttribute('aria-pressed','false'))}
cards.forEach(c=>c.addEventListener('click',()=>{const t=D.tour[+c.dataset.t];clearCards();c.setAttribute('aria-pressed','true');if(view!=='map')showView('map');
 if(fieldF>=0){fieldF=-1;chips.forEach(x=>x.setAttribute('aria-pressed',x.dataset.f===''?'true':'false'))}
 path=null;const a=N[t.a];
 if(t.kind==='piece')select(a,{fit:[...nbOf(a)]});else{const l=L[t.link];select(a,{link:l,fit:[l.a,l.b]})}
 const r=stage.getBoundingClientRect();if(r.top<0||r.bottom>innerHeight)stage.scrollIntoView({block:'center',behavior:RM.matches?'auto':'smooth'})}));
// ---------- shortest path
const pb=$('a-pathbtn'),pbar=$('a-pathbar');let pA=null,pB=null;
pb.addEventListener('click',()=>{const o=pbar.hidden;pbar.hidden=!o;pb.setAttribute('aria-expanded',o?'true':'false');if(o)$('a-pa').focus();else{path=null;req()}});
combo($('a-pa'),$('a-pas'),n=>{pA=n;runPath()});combo($('a-pb'),$('a-pbs'),n=>{pB=n;runPath()});
function runPath(){const out=$('a-pathout');out.replaceChildren();if(!pA||!pB)return;
 const prev=new Map([[pA,null]]),q=[pA];while(q.length){const n=q.shift();if(n===pB)break;for(const l of n.adj){const m=l.a===n?l.b:l.a;if(!prev.has(m)){prev.set(m,[n,l]);q.push(m)}}}
 if(!prev.has(pB)){out.textContent='These two are not connected through the map.';path=null;req();return}
 const ns=[pB],ls=[];let c=pB;while(prev.get(c)){const[p,l]=prev.get(c);ls.push(l);ns.push(p);c=p}ns.reverse();ls.reverse();
 path={nodes:ns,links:ls};sel=null;pinLink=null;sheet.hidden=true;clearCards();
 out.append(el('span',null,`${ls.length} step${ls.length===1?'':'s'}:`));ns.forEach((n,i)=>{const b=el('button',null,shortT(n.t,40));b.type='button';b.addEventListener('click',()=>{select(n,{keepPath:true,fly:false})});out.append(b);if(i<ns.length-1)out.append(el('span',null,'›'))});
 fitNodes(ns,70);say(`Shortest path: ${ns.map(n=>n.t).join(', then ')}`);req()}
// ---------- start
theme();size();addEventListener('resize',size);matchMedia('(prefers-color-scheme: dark)').addEventListener('change',theme);
new ResizeObserver(size).observe(stage);cam=home();
function fromHash(){const id=decodeURIComponent(location.hash.slice(1));const n=byId.get(id);if(n&&n!==sel){select(n)}}
addEventListener('hashchange',fromHash);
if(location.hash)setTimeout(fromHash,RM.matches?0:900);
req();
})();"""


def map_page(g: dict, css: str, shell, reverse: dict) -> str:
    nodes, links = g["nodes"], g["links"]
    lay = layout(g)
    order, idx = lay["order"], lay["idx"]
    labels = {f: g["fields"].get(f, f) for f in order}
    fpos = {f: i for i, f in enumerate(order)}
    fld = [n["field"] for n in nodes]
    types = sorted({l["type"] for l in links})
    tix = {t: i for i, t in enumerate(types)}
    count = defaultdict(int)
    for n in nodes:
        if n["kind"] == "formula":
            count[n["field"]] += 1
    rr = lambda v: round(v, 1)
    data = {
        "nodes": [[n["id"], n["title"], 0 if n["kind"] == "formula" else 1, fpos.get(n["field"], -1),
                   rr(x), rr(y), n.get("error") or "", n.get("about") or ""] for n, (x, y) in zip(nodes, lay["xy"])],
        "fields": [[f, labels[f], rr(lay["centre"][f][0]), rr(lay["centre"][f][1]), rr(lay["radius"][f]), count[f]]
                   for f in order],
        "links": [[idx[l["from"]], idx[l["to"]], tix[l["type"]], l.get("note") or ""] for l in links
                  if l["from"] in idx and l["to"] in idx],
        "types": types, "reverse": reverse, "built": sorted(BUILT),
        "ring": rr(lay["ring"]), "extent": rr(lay["ring"] + max(lay["radius"].values()) + 70),
    }
    tr = tour(g, lay, labels)
    data["tour"] = tr
    js_data = json.dumps(data, ensure_ascii=False, separators=(",", ":")) \
        .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")

    # numbers for the headline, all from the data
    n_form = sum(1 for n in nodes if n["kind"] == "formula")
    n_piece = len(nodes) - n_form
    n_cross = sum(1 for l in links if l["from"] in idx and l["to"] in idx and fld[idx[l["from"]]] != fld[idx[l["to"]]]
                  and "shared" not in (fld[idx[l["from"]]], fld[idx[l["to"]]]))
    by_type = defaultdict(int)
    for l in links:
        by_type[l["type"]] += 1
    n_built = sum(by_type[t] for t in BUILT)
    n_same = by_type.get("same structure", 0)
    n_other = len(links) - n_built - n_same

    chips = '<button class="a-chip" type="button" data-f="" aria-pressed="true">All fields</button>' + "".join(
        f'<button class="a-chip" type="button" data-f="{fpos[f]}" aria-pressed="false">{E(labels[f])}'
        f'<span aria-label="{count[f]} formulas">{count[f]}</span></button>'
        for f in sorted(order, key=lambda f: labels[f].lower()))

    def card(i, t):
        if t["kind"] == "piece":
            n = nodes[t["a"]]
            return (f'<button class="a-card" type="button" data-t="{i}" aria-pressed="false"><span class="k">Shared building block</span>'
                    f'<b>{E(n["title"])}</b><span class="n">{E(n.get("about") or "")}</span>'
                    f'<span class="r">Behind {t["count"]} formulas in {t["fields"]} fields</span></button>')
        l = links[t["link"]]
        a, b = nodes[t["a"]], nodes[t["b"]]
        return (f'<button class="a-card" type="button" data-t="{i}" aria-pressed="false">'
                f'<span class="k">{E(labels[a["field"]])} &harr; {E(labels[b["field"]])}</span>'
                f'<b>{E(a["title"])} <span aria-hidden="true">&middot;</span> {E(b["title"])}</b>'
                f'<span class="n">{E(cap1(l["type"]))}: {E(l.get("note") or "")}</span>'
                f'<span class="r">Together they reach {t["reach"]} fields</span></button>')

    cards = "".join(card(i, t) for i, t in enumerate(tr))

    deg = defaultdict(int)
    for l in links:
        deg[l["from"]] += 1
        deg[l["to"]] += 1
    groups = ""
    for f in sorted(order, key=lambda f: labels[f].lower()):
        members = sorted((n for n in nodes if n["field"] == f and n["kind"] == "formula"), key=lambda n: n["title"].lower())
        rows = ""
        for n in members:
            fid = check_id(n["id"], "formula id", "graph.json")
            err = f' &middot; largest error {E(n["error"])}' if n.get("error") else ""
            rows += (f'<li class="a-row" data-id="{E(fid)}"><a href="{E(fid)}.html"><span>{E(n["title"])}</span>'
                     f'<small>{deg[fid]} connection{"s" if deg[fid] != 1 else ""}{err}</small></a>'
                     f'<button type="button" data-show="{E(fid)}" aria-label="Show {E(n["title"])} on the map">Map</button></li>')
        groups += (f'<section class="a-group" aria-labelledby="g-{E(f).replace(" ", "-")}"><h3 id="g-{E(f).replace(" ", "-")}">'
                   f'{E(labels[f])} <span>{len(members)}</span></h3><ul class="a-rows">{rows}</ul></section>')
    prow = ""
    for n in sorted((n for n in nodes if n["kind"] != "formula"), key=lambda n: n["title"].lower()):
        pid = check_id(n["id"], "piece id", "graph.json")
        prow += (f'<li class="a-row" data-id="{E(pid)}"><span class="t"><span>{E(n["title"])}</span>'
                 f'<small>{E(n.get("about") or "")}</small></span>'
                 f'<button type="button" data-show="{E(pid)}" aria-label="Show {E(n["title"])} on the map">Map</button></li>')
    groups = (f'<section class="a-group" aria-labelledby="g-shared"><h3 id="g-shared">Shared building blocks '
              f'<span>{n_piece}</span></h3><ul class="a-rows">{prow}</ul></section>') + groups

    n_fields = len(order)
    body = f'''<div class="a-head">
<p class="crumbs"><a href="index.html">&#x2039; Formula library</a></p>
<h1 class="a-h1">The map of how science&rsquo;s formulas connect</h1>
<p class="a-sub">{_num(n_form)} formulas from {n_fields} fields, and every link between them. The blue arcs cross between fields: the same mathematics, turning up in different sciences.</p>
<div class="a-stats"><div><b>{_num(n_form)}</b><span>formulas</span></div><div><b>{_num(n_piece)}</b><span>shared building blocks</span></div><div><b>{_num(n_cross)}</b><span>links between fields</span></div></div>
</div>
<div class="a-tools">
<div class="a-search" role="search">{ICON_SEARCH}<input id="a-q" class="a-in" type="search" autocomplete="off" spellcheck="false" placeholder="Search {_num(n_form)} formulas" aria-label="Search formulas" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="a-sug"><ul id="a-sug" class="a-sug" role="listbox" aria-label="Suggestions" hidden></ul></div>
<div class="a-seg" role="group" aria-label="View"><button type="button" id="a-vmap" aria-pressed="true">Map</button><button type="button" id="a-vlist" aria-pressed="false">List</button></div>
<button type="button" class="a-btn" id="a-pathbtn" aria-expanded="false" aria-controls="a-pathbar">{ICON_PATH}Find a path</button>
</div>
<div class="a-path" id="a-pathbar" hidden>
<label for="a-pa">From</label><div class="a-search">{ICON_SEARCH}<input id="a-pa" class="a-in" type="search" autocomplete="off" placeholder="A formula" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="a-pas"><ul id="a-pas" class="a-sug" role="listbox" aria-label="Suggestions" hidden></ul></div>
<label for="a-pb">To</label><div class="a-search">{ICON_SEARCH}<input id="a-pb" class="a-in" type="search" autocomplete="off" placeholder="Another formula" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="a-pbs"><ul id="a-pbs" class="a-sug" role="listbox" aria-label="Suggestions" hidden></ul></div>
<p class="a-pathout" id="a-pathout" aria-live="polite">The fewest links from one formula to another.</p>
</div>
<div class="a-chips" role="group" aria-label="Show one field">{chips}</div>
<section class="a-stage" id="a-stage" aria-label="Map">
<canvas id="a-cv" aria-hidden="true"></canvas>
<div class="a-kb" id="a-kb" tabindex="0" role="application" aria-roledescription="map" aria-label="Map of {_num(n_form)} formulas. Arrow keys move between a formula and its connections; Enter opens the formula; plus and minus zoom; Escape clears. The List view has the same content as text."></div><div class="a-focus"></div>
<p class="a-hint" id="a-hint" aria-hidden="true">Drag to move &middot; scroll or pinch to zoom &middot; tap a dot</p>
<div class="a-zoom"><button type="button" id="a-zin" aria-label="Zoom in">{ICON_PLUS}</button><button type="button" id="a-zout" aria-label="Zoom out">{ICON_MINUS}</button><button type="button" id="a-zfit" aria-label="Show the whole map">{ICON_FIT}</button></div>
<div class="a-legend" aria-hidden="true"><span><i class="dot"></i>Formula (size: number of links)</span><span><i class="hub"></i>Shared building block</span><span><i class="arc"></i>Link between fields</span></div>
<aside class="a-sheet" id="a-sheet" aria-labelledby="a-st" hidden><div class="a-grab"></div><div class="a-sh">
<p class="a-kind" id="a-skind"></p><h2 id="a-st"></h2><p class="a-meta" id="a-smeta"></p><p class="a-err" id="a-serr"></p><p class="a-about" id="a-sabout"></p>
<a class="a-open" id="a-sopen" href="index.html">Open formula &#x203A;</a>
<button type="button" class="a-x" id="a-sx" aria-label="Close">{ICON_X}</button></div>
<div class="a-sb" id="a-scon"></div></aside>
</section>
<section class="a-list" id="a-list" aria-label="All formulas as a list" hidden>
<h2>Every formula and building block</h2><p class="a-count" id="a-count" aria-live="polite"></p>{groups}</section>
<section class="a-tour" aria-labelledby="a-tour-h"><h2 id="a-tour-h">Surprising connections</h2>
<p class="a-lead">The shared building blocks behind the most formulas, then links between two different fields, ranked by how many fields their two formulas reach together (one per pair of fields). Tap one to see it on the map.</p>
<div class="a-cards">{cards}</div></section>
<section class="a-read" aria-label="How to read the map">
<div><h3>Built on</h3><p>One formula is computed from another, or from a shared building block. <span class="c">{_num(n_built)} links</span> (the data&rsquo;s &ldquo;built on&rdquo; and &ldquo;uses&rdquo;).</p></div>
<div><h3>Same structure</h3><p>The same mathematics appears in both, such as the same integral or the same zeros of a Bessel function. <span class="c">{_num(n_same)} links.</span></p></div>
<div><h3>Related</h3><p>Every other named relation: a limit of, used with, contrasts with and more. Each link&rsquo;s note says how. <span class="c">{_num(n_other)} links.</span></p></div>
<div><h3>Where things sit</h3><p>Each field is a region; formulas are drawn towards the fields they link to. Positions are worked out once from the links, so the map is the same on every visit; distance is a guide, not a measurement.</p></div>
</section>
<p class="note a-foot">Machine-readable: <a href="graph.json">graph.json</a> (every node and link, with notes).</p>
<div id="a-live" class="sr" aria-live="polite"></div>
<script id="a-data" type="application/json">{js_data}</script>
<script>{JS}</script>'''
    style = f'<link rel="alternate" type="application/json" href="graph.json"><style>:root{{--a-bg:#f5f5f7}}@media (prefers-color-scheme:dark){{:root{{--a-bg:#0a0a0c}}}}{CSS}</style>'
    return shell("The map of how science's formulas connect - Stoodfast", body, css,
                 f"An interactive map of {n_form} formulas across {n_fields} fields of science and the "
                 f"{_num(len(links))} links between them.", style)


def cap1(t: str) -> str:
    return t[:1].upper() + t[1:] if t else t
