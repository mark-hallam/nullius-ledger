"""The Nullius formula library: one page and one JSON file per formula, a relationship map, and a plain-text guide
for AI agents. Built from site/library.json (curated: exact definitions, lineage, links) and the ledger (judged:
every formula on record and how accurate it is).

    python site/build.py _site      (builds the findings page and, through this module, _site/formulas/)
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path

from safety import DATA_NOTE, E, FIELD, check_id, clean, link, load_json, one_line, sanitize_mathml
from map_page import map_back, map_page as atlas_page, resting_on

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/mark-hallam/nullius-ledger/blob/main/"
SITE = "https://stoodfast.com/"


def cap(text):
    """First letter upper case, the rest as written (str.capitalize would lower 'Seebeck')."""
    return text[:1].upper() + text[1:]


def pct_up(x):
    """A PROVEN bound as a percentage, rounded UP to two significant figures: a page must never print a bound tighter
    than its certificate."""
    if x is None or not math.isfinite(x):
        return ""
    import decimal
    p = decimal.Decimal(repr(x)) * 100
    q = decimal.Decimal(1).scaleb(p.adjusted() - 1)
    return f"{(p / q).to_integral_value(rounding=decimal.ROUND_CEILING) * q:f}".rstrip("0").rstrip(".") + "%"


def pct(x):
    if x is None:
        return None
    if not math.isfinite(x):
        return "no value in part of the range"
    p = 100 * x
    if p >= 100:
        return f"{p:,.0f}%"
    d = 2 if p >= 1 else 3 if p >= 0.01 else 4 if p >= 0.001 else 5 if p >= 1e-4 else 7
    return f"{p:.{d}f}".rstrip("0").rstrip(".") + "%"


NOT_CLOSED = ("integral(", "nsum(", "root(", "fermi(", "polylog(", "lambertw(")


def spec_entries(lib):
    """Formulas added as specs (library/specs/**/*.json, checked by the referee on every pull request), in the
    shape of the curated entries of library.json. Curated entries take priority."""
    out, where = {}, {}
    for p in sorted((ROOT / "library" / "specs").glob("**/*.json")):
        try:
            d = load_json(p)
        except ValueError:
            continue
        rel = p.relative_to(ROOT).as_posix()
        check_id(d.get("id"), "formula id", rel)
        if d["id"] in where:
            raise SystemExit(f"refused: formula id {d['id']!r} is used by two specs, {where[d['id']]} and {rel}; "
                             "each formula needs its own id")
        where[d["id"]] = rel
        if d["id"] in lib["formulas"]:                   # a curated entry of library.json takes priority, by design
            continue
        ex = d.get("exact", {})
        if ex.get("form") == "parametric":
            text = (f"{d['target']['name']} = {ex.get('target')}, with "
                    + ", ".join(f"{k} = {v}" for k, v in (ex.get("inputs") or {}).items())
                    + f", as {ex.get('parameter')} runs over {ex.get('range')}")
        else:
            text = f"{d['target']['name']} = {ex.get('expression')}"
        closed = ex.get("form") != "parametric" and not any(f in text for f in NOT_CLOSED)
        checked = d.get("_checked") or {}
        rev = checked.get("review") or {}
        out[d["id"]] = {"fields": d.get("fields") or ["general"], "computes": d.get("computes", ""),
                        "title": d.get("title"), "plain": d.get("plain", ""),
                        "exact": {"text": text, "code": REPO + p.relative_to(ROOT).as_posix(),
                                  "closed_form_exists": closed},
                        "lineage": d.get("lineage") or [], "in_use": d.get("in_use") or [],
                        "known_values": d.get("known_values") or [], "sources": d.get("sources") or [],
                        "checked": {"author": checked.get("author"), "reviewer": rev.get("by"),
                                    "review": rev.get("verdict"), "reference": rev.get("standard_reference")},
                        "spec_links": d.get("links") or []}
    return out


def pure_forms():
    """The pure forms written by `nullius pure` (library/pure/<id>.json)."""
    out = {}
    for p in sorted((ROOT / "library" / "pure").glob("*.json")):
        try:
            d = load_json(p)
            out[d["id"]] = d
        except (ValueError, KeyError):
            continue
    return out


def _pure_summary(pf):
    """What a page and an agent need from a pure form; the whole of it is published as formulas/pure/<id>.json."""
    if not pf:
        return None
    return {"fingerprint": pf["fingerprint"], "format": pf["format"], "text": pf["text"], "latex": pf["latex"],
            "mathml": pf["mathml"], "python": pf["python"], "symbols": pf["symbols"], "constants": pf["constants"],
            "functions": pf["functions"], "checks": pf.get("checks"), "test_values": (pf.get("test_values") or [])[:20]}


def connections():
    path = ROOT / "library" / "connections.jsonl"
    rows = [clean(json.loads(l)) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []
    return [r for r in rows if r.get("verdict") == "holds" and r.get("label") != "trivial"]


def entries(meta, by_pack):
    """The library entries, judged numbers filled in from the ledger."""
    lib = load_json(ROOT / "site" / "library.json")
    lean_ix = load_json(ROOT / "site" / "lean-links.json") if (ROOT / "site" / "lean-links.json").exists() else {}
    spec_checks, spec_known, spec_computes = {}, {}, {}
    for sp in (ROOT / "library" / "specs").glob("**/*.json"):
        try:
            d = load_json(sp)
            c = d.get("_checked") or {}
            rev = c.get("review") or {}
            spec_known[d["id"]] = d.get("known_values") or []
            spec_computes[d["id"]] = d.get("computes") or ""
            spec_checks[d["id"]] = {"author": c.get("author"), "reviewer": rev.get("by"), "review": rev.get("verdict"),
                                    "status": c.get("status"), "cross_check": c.get("cross_check"),
                                    "settled": c.get("settled"),
                                    "spec": REPO + sp.relative_to(ROOT).as_posix()}
        except (ValueError, KeyError):
            continue
    specs = spec_entries(lib)
    lib["formulas"].update(specs)
    for v in specs.values():
        for f in v["fields"]:
            lib["fields"].setdefault(f, f[:1].upper() + f[1:])
        for l_ in v["spec_links"]:
            if isinstance(l_, dict) and l_.get("to"):
                lib["links"].append({"from": [k for k, x in specs.items() if x is v][0], "to": l_["to"],
                                     "type": l_.get("type", "related"), "note": l_.get("note", "")})
    for fid, cur in lib["formulas"].items():         # every id names a file (formulas/<id>.html) and a link
        check_id(fid, "formula id", "the library")
        for f in cur.get("fields") or []:
            check_id(f, "field", f"formula {fid}", FIELD)
    for k in lib["pieces"]:
        check_id(k, "piece id", "site/library.json")
    for f in lib["fields"]:
        check_id(f, "field", "site/library.json", FIELD)
    conns = connections()
    for c in conns:
        lib["links"].append({"from": c["a"], "to": c["b"], "type": "verified connection",
                             "note": f"{c.get('statement', '')} [{c.get('label', '')}; holds to 50 digits]",
                             "connection": c})
    probs = meta["problems"]
    out = {}
    for fid, cur in lib["formulas"].items():
        p, items = probs.get(fid, {}), by_pack.get(fid, [])
        # most exact first; formulas judged against measurements (no exact answer to compare with) come after,
        # fewest tuned numbers first
        passed = sorted((x for x in items if x["survived"] and (x["error"] is None or math.isfinite(x["error"]))),
                        key=lambda x: (x["error"] is None, x["error"] or 0, x["tuned"]))
        use = [x for x in items if x["id"] in p.get("in_use", [])]
        use_best = min(use, key=lambda x: x["error"] if x["error"] is not None else math.inf) if use else None

        def law(x):
            data = ((x.get("_record") or {}).get("versions") or {}).get("data") or {}
            return {"id": x["id"], "name": x["name"], "expression": x["expression"], "largest_error": x["error"],
                    "data_hash": next(iter(data.values()), None), "survived": x["survived"], "reason": x.get("reason", ""),
                    "error_kind": ("measured: the largest gap from the exact answer over the referee's 400-point grid"
                                   if x["error"] is not None else "agrees with measurements within their uncertainty"),
                    "largest_error_text": pct(x["error"]) if x["error"] is not None else
                    "within the measurements' uncertainty", "tuned_numbers": x["tuned_names"],
                    "label": x.get("kind") or ("exact: no tuned numbers" if not x["tuned_names"] and x["error"] is not None
                                               and x["error"] < 1e-9 else ""),
                    "record": f'{SITE}records/{fid}/{x["id"]}-{x["fingerprint"][:8]}.html', "record_raw": REPO + x["file"],
                    "judged": x["last"][:10], "referee": x["referee"]}

        lit = p.get("literature", {})
        best = passed[0] if passed else None
        out[fid] = {
            "id": fid, "title": p.get("title") or cur.get("title") or cap(cur["computes"]), "computes": cur["computes"],
            "plain": p.get("plain", ""), "fields": cur["fields"],
            "exact_definition": cur["exact"],
            "most_exact_formula": law(best) if best else None,
            "formula_in_use": ({"name": p.get("in_use_name"), **law(use_best)} if use_best else
                               ({"name": p.get("in_use_name"), "note": "not in the ledger"} if p.get("in_use_name") else
                                ({"name": cur["in_use"][0].get("name"), "expression": cur["in_use"][0].get("expression"),
                                  "source": cur["in_use"][0].get("source"), "note": "not yet judged"}
                                 if cur.get("in_use") else None))),
            "times_more_accurate": (use_best["error"] / best["error"] if best and use_best and use_best["error"]
                                    and math.isfinite(use_best["error"]) and best["error"] > 0 else None),
            "in_range": ({**p["in_use_in_range"], "times_more_accurate": p["in_use_in_range"]["error"] / best["error"]}
                         if p.get("in_use_in_range") and best and best["error"] else None),
            "every_formula_by_accuracy": [law(x) for x in passed[:8]],
            "comparison_note": p.get("comparison_note", ""),
            "error_unit": "relative fraction (multiply by 100 for percent)",
            "lean": ({"repository": lean_ix["repository"], "commit": lean_ix["commit"],
                      **lean_ix["specs"][fid]} if fid in lean_ix.get("specs", {}) else None),
            "lineage": cur["lineage"],
            "checked": cur.get("checked") or spec_checks.get(fid),
            "published_values": cur.get("known_values") or spec_known.get(fid, []),
            "defined_for": spec_computes.get(fid, ""),
            "newness": (lit.get("note") or "Not yet traced back to the original derivations: until it is, nothing here "
                        "is claimed as new, only as more accurate."),
            "links": [], "page": f"{SITE}formulas/{fid}.html", "json": f"{SITE}formulas/{fid}.json",
        }
    lib["links"] = [l_ for l_ in lib["links"] if (l_["from"] in out or l_["from"] in lib["pieces"])
                    and (l_["to"] in out or l_["to"] in lib["pieces"])]
    for l_ in lib["links"]:
        for a, b, way in ((l_["from"], l_["to"], "out"), (l_["to"], l_["from"], "in")):
            if a in out:
                name = out[b]["title"] if b in out else lib["pieces"].get(b, {}).get("title", b)
                out[a]["links"].append({"type": l_["type"], "direction": way, "to": b, "to_title": name,
                                        "kind": "formula" if b in out else "piece", "note": l_.get("note", "")})
    return lib, out


def graph(lib, out):
    nodes = [{"id": k, "title": v["title"], "kind": "formula", "field": v["fields"][0],
              "error": (v["most_exact_formula"] or {}).get("largest_error_text")} for k, v in out.items()]
    nodes += [{"id": k, "title": v["title"], "kind": "piece", "field": "shared", "about": v["about"]}
              for k, v in lib["pieces"].items()]
    return {"about": "Nodes are formulas and the shared mathematical pieces they are built on; links say how they relate.",
            "fields": lib["fields"], "nodes": nodes, "links": lib["links"]}


CSS_EXTRA = """
.crumbs{font-size:0.9375rem;margin:0 0 1.125rem}.eq{overflow-x:auto;margin:0.625rem 0;padding:0.625rem 0}
.eq.wide{-webkit-mask-image:linear-gradient(90deg,#000 92%,transparent);mask-image:linear-gradient(90deg,#000 92%,transparent)}
.eq .tn{color:#c2410c;text-decoration:underline}@media (prefers-color-scheme:dark){.eq .tn{color:#fdba74}}
html{scroll-padding-top:4.25rem}.eq .plain{display:block;font-size:0.8125rem}
math{font-size:1.1875rem}.chips{display:flex;gap:0.5rem;flex-wrap:wrap;margin:0.5rem 0 1.125rem}
.chip{font-size:0.8125rem;color:var(--mut);background:var(--card);border-radius:999px;padding:0.1875rem 0.625rem}
.search{width:100%;font:inherit;font-size:1.0625rem;padding:0.625rem 0.875rem;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--fg);margin:0 0 0.75rem}
.list{background:var(--card);border-radius:16px;overflow:hidden;margin:0 0 1.875rem}
.row{display:flex;align-items:center;gap:0.875rem;padding:0.875rem 1.125rem;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}
.row:first-child{border-top:0}.row:hover{background:var(--line);text-decoration:none}.row .t{flex:1}.row .t b{display:block}
.row .t span{color:var(--mut);font-size:0.875rem}.row .e{text-align:right;font-size:0.9375rem;color:var(--acc);white-space:nowrap}
.row .e span{display:block;color:var(--mut);font-size:0.75rem}.chev{color:var(--mut);font-size:1.25rem}
.box{background:var(--card);border-radius:18px;padding:1.25rem 1.375rem;margin:0 0 1.125rem}.box h3{margin-top:0}
table.r{width:100%;border-collapse:collapse;font-size:0.875rem}table.r td,table.r th{text-align:left;padding:0.5rem 0.375rem;border-top:1px solid var(--line);vertical-align:top}
table.r th{color:var(--mut);font-weight:500;border-top:0}code{font:0.8125rem ui-monospace,SFMono-Regular,Menlo,monospace}
ul.l{padding-left:1.25rem}ul.l li{margin:0 0 0.5rem}.hide{display:none}
#map{width:100%;height:auto;background:var(--card);border-radius:18px}
#map text{font:0.75rem -apple-system,BlinkMacSystemFont,sans-serif;fill:var(--fg)}#map .p text{fill:var(--mut)}
#map line{stroke:var(--line);stroke-width:1.5}#map line.on{stroke:var(--acc);stroke-width:2.5}
#map circle{fill:var(--acc)}#map .p circle{fill:var(--mut)}#map g{cursor:pointer}#map g.dim{opacity:.25}
"""


REVERSE = {"verified connection": "verified connection", "uses": "used by", "built on": "underlies", "limit of": "has as a limit", "same structure": "same structure as",
           "shared method": "shared method with", "extends": "extended by", "metal limit": "metal limit of",
           "semiconductor limit": "semiconductor limit of"}


def _shell(title, body, css, desc="", alt=""):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{E(title)}</title><meta name="description" '
            f'content="{E(desc)}">{alt}<style>{css}{CSS_EXTRA}</style></head><body><main>{body}<p class="note" style="margin-top:2.75rem">Stoodfast is in beta. It is the work of '
            f'Mark Hallam: more at <a href="https://markhallam.com.au" rel="author">markhallam.com.au</a>. A reference, '
            f'not professional advice.</p></main></body></html>')


def index_page(lib, out, css):
    rows = ""
    for fid, v in sorted(out.items(), key=lambda kv: kv[1]["title"]):
        best = v["most_exact_formula"]
        proven = (v.get("proven_error_bound") or {})
        if best and best["largest_error"] is not None and proven.get("proven") and proven.get("bound"):
            err = f'&le; {E(pct_up(proven["bound"]))}<span>proven bound</span>'
        elif best and best["largest_error"] is not None:
            err = f'{E(best["largest_error_text"])}<span>largest error, measured</span>'
        elif best:
            err = '<span>matches the measurements</span>'
        elif v["exact_definition"].get("closed_form_exists"):
            err = '<span>exact closed form</span>'
        elif v["exact_definition"].get("text", "").startswith("No exact"):
            err = '<span>open question</span>'
        else:
            err = '<span>exact definition</span>'

        pr = "1" if best and best["largest_error"] is not None and proven.get("proven") and proven.get("bound") else ""
        rows += (f'<a class="row" href="{E(fid)}.html" data-proven="{pr}" data-fields="{E("|".join(v["fields"]))}" data-text="{E((v["title"] + " " + v["computes"]).lower())}">'
                 f'<div class="t"><b>{E(v["title"])}</b><span>{E(cap(v["computes"]))}</span></div>'
                 f'<div class="e">{err}</div><div class="chev" aria-hidden="true">&#x203A;</div></a>')
    n_proven = rows.count('data-proven="1"')
    used = sorted({f for v in out.values() for f in v["fields"]}, key=list(lib["fields"]).index)
    found = [l_["connection"] for l_ in lib["links"] if l_.get("connection")]
    items = "".join(f'<li><b>{E(c.get("label", ""))}</b>: <a href="{E(c["a"])}.html">{E(out[c["a"]]["title"])}</a> and '
                    f'<a href="{E(c["b"])}.html">{E(out[c["b"]]["title"])}</a>. {E(c.get("statement", ""))}</li>'
                    for c in found if c["a"] in out and c["b"] in out)
    news = (f'<div class="box"><h3>Connections between formulas</h3><p>Each is an identity that holds to 50 digits at '
            'random points, then checked against the literature. A connection not found in print is a finding of its '
            f'own.</p><ul class="l">{items}</ul></div>') if items else ""
    seg = '<button data-f="" aria-pressed="true">All</button>' + "".join(
        f'<button data-f="{E(f)}" aria-pressed="false">{E(lib["fields"][f])}</button>' for f in used)
    body = f'''<p class="crumbs"><a href="../">Nullius</a></p>
<h1>Formula library</h1>
<p class="sub">The most exact formula on record for each problem, with its exact definition, where every piece comes from, and how it connects to other formulas. For people and AI agents.</p>
<input class="search" id="q" type="search" placeholder="Search formulas" aria-label="Search formulas">
<div class="fchips"><button type="button" class="chipf" id="pf" aria-pressed="false">Proven error bound ({n_proven})</button></div>
<div class="seg" role="group" aria-label="Field">{seg}</div>
<div class="list" id="list">{rows}</div>
<p id="none" class="note hide">No formula matches.</p>
<div class="box"><h3>How formulas connect</h3><p>Formulas share mathematical pieces: {resting_on(lib["links"], "fermi-dirac-integrals", out)} formulas in the library rest on the same Fermi&ndash;Dirac integrals, and the low-temperature resistance of a metal uses the same integral family as the glow of a hot object. Perfect one piece and every formula built on it can improve.</p><p><a href="map.html#fermi-dirac-integrals">Open the relationship map &#x203A;</a></p></div>
{news}<div class="box"><h3>For AI agents</h3><p>Everything here is machine-readable: <a href="catalog.json">catalog.json</a> (the catalogue), <a href="index.json">index.json</a> (every formula in full; also at all.json), <code>formulas/&lt;id&gt;.json</code> (one formula), <a href="graph.json">graph.json</a> (the relationships), and <a href="llms.txt">llms.txt</a> (how to use them). From a terminal: <code>nullius lookup bcs-gap</code>.</p></div>
<p class="note">How to read an error: the largest gap between the formula and the exact answer anywhere on the referee&rsquo;s test grid. A tuned number is one chosen to fit rather than derived; each is listed. &ldquo;More accurate&rdquo; is never a claim to be new: a formula is called new only after it is traced back to the original derivations.</p>
<script>
const q=document.getElementById('q'),rows=[...document.querySelectorAll('.row')],btns=[...document.querySelectorAll('.seg button')],pf=document.getElementById('pf');let f='',p=new URLSearchParams(location.search).get('proven')==='1';
function show(){{let n=0;rows.forEach(r=>{{const ok=(!f||r.dataset.fields.split('|').includes(f))&&(!p||r.dataset.proven==='1')&&r.dataset.text.includes(q.value.toLowerCase().trim());r.classList.toggle('hide',!ok);n+=ok}});document.getElementById('none').classList.toggle('hide',n>0);pf.setAttribute('aria-pressed',p)}}
pf.addEventListener('click',()=>{{p=!p;const u=new URL(location.href);if(p)u.searchParams.set('proven','1');else u.searchParams.delete('proven');history.replaceState(null,'',u);show()}});
q.addEventListener('input',show);btns.forEach(b=>b.addEventListener('click',()=>{{btns.forEach(x=>x.setAttribute('aria-pressed',x===b));f=b.dataset.f;show()}}));show();
</script>'''
    return _shell("Formula library - Stoodfast", body, css, "The most exact formula on record for each problem, for people and AI agents.",
                  '<link rel="alternate" type="application/json" href="catalog.json">')


def _law_row(x):
    tuned = ", ".join(x["tuned_numbers"]) or "none"
    return (f'<tr><td>{E(x["largest_error_text"] or "")}</td><td>{E(x["name"])}<br><span class="plain">{E(x["label"])}</span>'
            f'</td><td>{E(tuned)}</td><td>{link(x["record"], "record")}</td></tr>')


def _marked(pf: dict, tuned: list, title: str = "") -> str:
    """The typeset formula with its tuned numbers in orange, and its text form as the label screen readers speak."""
    m = sanitize_mathml((pf.get("mathml") or {}).get("target", ""), title)
    for t in tuned:
        p, _, q = str(t).partition("/")
        if q:
            m = m.replace(f"<mfrac><mn>{p}</mn><mn>{q}</mn></mfrac>",
                          f'<mfrac class="tn"><mn>{p}</mn><mn>{q}</mn></mfrac>')
        else:
            m = m.replace(f"<mn>{p}</mn>", f'<mn class="tn">{p}</mn>')
    t = (pf.get("text") or {}).get("target", "")
    label = E(f"{title} = {t}" if title and t else t)
    return m.replace("<math ", f'<math aria-label="{label}" ', 1)


def _friendly(k, a, b) -> str:
    if k == "S":                                         # a Seebeck coefficient, in volts per kelvin
        return f"|S| from {a * 1e6:.3g} to {b * 1e6:,.0f} µV/K"
    if k == "eta":
        return f"every reduced chemical potential from {a:g} to {b:g}"
    return f"{k} from {a:.4g} to {b:.4g}"


def _proof(v) -> str:
    c = v.get("proven_error_bound")
    if not c:
        return ""
    if c.get("proven") and c.get("bound"):
        over = c.get("covers") or c.get("range") or {}
        where = "; ".join(_friendly(k, a, b) for k, (a, b) in over.items())
        return (f'<p><b>Proven bound:</b> never more than {pct_up(c["bound"])} off anywhere for {E(where)}, '
                f'a mathematical guarantee from ball arithmetic over {c.get("pieces", 0):,} pieces of the range, not '
                f'a sample.</p>')
    if c.get("proven"):
        return '<p><b>Proven:</b> the formula is the exact definition itself.</p>'
    return f'<p class="note">Error bound not yet proven: {E(c.get("reason") or "")}. The largest error above is measured.</p>'


KIND_WORDS = {"derived": "derived from the definitions it rests on", "limits": "its limits proved",
              "solves-model": "proved to solve its model exactly (a fitted model: proved consistent, not proved true)",
              "identity": "an exact identity proved", "units-only": "its units proved consistent (the formula itself is not derived here)"}


def _lean_box(v) -> str:
    """What the Lean libraries prove about this formula: each theorem links to its line of the pinned commit."""
    lean = v.get("lean")
    if not lean or not lean.get("links"):
        return ""
    base = f'{lean["repository"]}/blob/{lean["commit"]}/'
    rows = ""
    for l in lean["links"]:
        names = ", ".join(f'<code>{E(t.rsplit(".", 1)[-1])}</code>' for t in (l.get("theorems") or [])[:4])
        rows += (f'<li><p><b>{E(cap(KIND_WORDS.get(l.get("kind"), l.get("kind") or "proved")))}.</b> {E(l.get("proved") or "")}</p>'
                 + (f'<p class="note">Assumed: {E(l["assumed"])}</p>' if l.get("assumed") else "")
                 + (f'<p class="note">Not proved here: {E(l["not_proved"])}</p>' if l.get("not_proved") else "")
                 + f'<p class="note">Theorems {names} in {link(base + str(l.get("lean_file") or ""), E(l.get("lean_file") or ""))}</p></li>')
    return (f'<div class="box"><h3>Proved in Lean</h3><p>Machine-checked in the '
            f'{link(lean["repository"], "Stoodfast Lean libraries")} (Lean 4 with Mathlib, every step checked by the Lean kernel, no unfinished '
            f'proofs), at commit <code>{E(lean["commit"][:10])}</code>. Exactly what is and is not proved:</p>'
            f'<ul class="l">{rows}</ul></div>')


def _copy(label: str, text: str, visible: str) -> str:
    """A copy button (the behaviour is added to every page by stoodfast.rebrand)."""
    return (f'<button class="copy" type="button" aria-label="{E(label)}" data-copy="{html.escape(text, True)}">'
            f'{E(visible)}</button>')


def _forms(pf: dict, title: str) -> list[tuple[str, str, str, str]]:
    """(key, label, mathml, text) for each typeset line of a pure form: the target first, then each input."""
    out = []
    for k, m in (pf.get("mathml") or {}).items():
        t = (pf.get("text") or {}).get(k, "")
        name = k.split(":", 1)[1] if k.startswith("input:") else title
        out.append((k, f"{name} = {t}" if t else name, m, t))
    return out


def _copies(pf: dict, title: str, what: str) -> str:
    """Copy the form as LaTeX, Python or plain text."""
    def joined(field, sep="\n"):
        parts = []
        for k, val in (pf.get(field) or {}).items():
            if not val:
                continue
            name = k.split(":", 1)[1] if k.startswith("input:") else None
            if field == "python":
                parts.append((f"# {name}\n" if name else f"# {title}\n") + val)
            else:
                parts.append(f"{name} = {val}" if name else val)
        return ("\n\n" if field == "python" else sep).join(parts)
    btns = [(f"Copy {what} as LaTeX", joined("latex"), "Copy LaTeX"),
            (f"Copy {what} as Python", joined("python"), "Copy Python"),
            (f"Copy {what} as text", joined("text"), "Copy text")]
    return '<div class="copies">' + "".join(_copy(a, b, c) for a, b, c in btns if b) + '</div>'


def _unit(u: str) -> str:
    """'kg*m**2/(s**3*A*K)' -> 'kg·m²/(s³·A·K)'; '1' -> 'dimensionless'."""
    import re
    if not u or u.strip() == "1":
        return "dimensionless"
    sup = str.maketrans("0123456789-/", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻ᐟ")
    u = re.sub(r"\*\*\(?(-?\d+(?:/\d+)?)\)?", lambda m: m.group(1).translate(sup), u)
    return u.replace("*", "·")


CONSTANT_NAMES = {"k_B": "Boltzmann constant", "e": "elementary charge", "h": "Planck constant",
                  "hbar": "reduced Planck constant", "c": "speed of light in vacuum", "N_A": "Avogadro constant",
                  "R": "molar gas constant", "pi": "&pi;", "mu0": "magnetic constant", "mu_0": "magnetic constant",
                  "epsilon0": "electric constant", "epsilon_0": "electric constant", "G": "Newtonian constant of gravitation",
                  "m_e": "electron mass", "sigma_SB": "Stefan&ndash;Boltzmann constant", "F": "Faraday constant",
                  "euler_gamma": "Euler&rsquo;s constant &gamma;", "zeta3": "&zeta;(3)"}


def _symbols(pf: dict) -> str:
    """A symbols-and-units table built from the pure form: its symbols, its named constants and its functions."""
    rows = ""
    for k, sym in (pf.get("symbols") or {}).items():
        r = sym.get("range")
        rng = f", from {r[0]:g} to {r[1]:g}" if isinstance(r, (list, tuple)) and len(r) == 2 and all(
            isinstance(x, (int, float)) for x in r) else ""
        rows += (f'<tr><td><code>{E(k)}</code></td><td>{E(sym.get("meaning") or "")}{E(rng)}</td>'
                 f'<td>{E(_unit(sym.get("unit") or ""))}</td></tr>')
    for k in pf.get("constants") or []:
        rows += f'<tr><td><code>{E(k)}</code></td><td>{CONSTANT_NAMES.get(k, "named constant")}</td><td></td></tr>'
    for k, d in (pf.get("functions") or {}).items():
        rows += f'<tr><td><code>{E(k)}</code></td><td colspan="2">{E(d)}</td></tr>'
    if not rows:
        return ""
    return (f'<h4 style="margin:1rem 0 0.25rem">Symbols and units</h4><div style="overflow-x:auto"><table class="r">'
            f'<tr><th>Symbol</th><th>Meaning</th><th>Unit (SI)</th></tr>{rows}</table></div>')


def _range_short(over: dict) -> str:
    """The range a proven bound covers, from the certificate (never invented): '|S| 1.89–1,206 µV/K'."""
    parts = []
    for k, ab in (over or {}).items():
        if not (isinstance(ab, (list, tuple)) and len(ab) == 2):
            continue
        a, b = ab
        if k == "S":
            parts.append(f"|S| {a * 1e6:.3g}–{b * 1e6:,.0f} µV/K")
        elif k == "eta":
            parts.append(f"η from {a:g} to {b:g}")
        else:
            parts.append(f"{k} from {a:.4g} to {b:.4g}")
    return "; ".join(parts)


def _proven_where(v) -> str:
    c = v.get("proven_error_bound") or {}
    where = _range_short(c.get("covers") or c.get("range") or {})
    return f"proven for {E(where)}" if where else "proven over the whole range"


def formula_page(lib, v, css):
    best, use = v["most_exact_formula"], v["formula_in_use"]
    chips = "".join(f'<span class="chip">{E(lib["fields"][f])}</span>' for f in v["fields"])
    if best:
        ir = v.get("in_range")
        if ir:
            more = (f'<p><b>At least {ir["times_more_accurate"]:,.0f} times</b> more accurate in the range the formula in use '
                    f'was made for ({E(ir["range"])}): its error there is {pct(ir["error"])} ({E(ir["source"])}); this '
                    f'formula&rsquo;s is {pct(best["largest_error"])} over the whole range. Over the whole range the '
                    f'formula in use is off by {E(use.get("largest_error_text") or "")}, outside what it was made for.</p>')
        elif v["times_more_accurate"] and v["times_more_accurate"] >= 1.5:
            same = use and use.get("data_hash") and use.get("data_hash") == best.get("data_hash")
            more = (f'<p><b>{v["times_more_accurate"]:,.0f} times</b> more accurate than the formula in use, both measured '
                    + (f'on the same 400-point grid (the same data file, sha256 {E(best["data_hash"][:12])}&hellip;).'
                       if same else 'by the referee on the same problem.') + '</p>')
        else:
            more = ""
        top = (f'<div class="box"><h3>Most exact formula on record</h3>'
               + ((f'<div class="nums"><div class="num"><b>&le; {E(pct_up(v["proven_error_bound"]["bound"]))}</b><span>{_proven_where(v)}</span></div>'
                   f'<div class="num"><b>{E(best["largest_error_text"])}</b><span>largest error, measured at 400 points</span></div>')
                  if best["largest_error"] is not None and (v.get("proven_error_bound") or {}).get("bound") else
                  f'<div class="nums"><div class="num"><b>{E(best["largest_error_text"])}</b><span>largest error, measured at 400 points</span></div>'
                  if best["largest_error"] is not None else
                  '<div class="nums"><div class="num"><b>&#x2713;</b><span>agrees with the measurements and the simulation, within their uncertainty</span></div>')
               + f'<div class="num"><b>{len(best["tuned_numbers"])}</b><span>tuned numbers{": " + E(", ".join(best["tuned_numbers"])) if best["tuned_numbers"] else ""}</span></div>'
               + (f'<div class="num old"><b>{E(use["largest_error_text"])}</b><span>the formula in use, same grid; '
                  f'{len(use.get("tuned_numbers") or [])} tuned numbers</span></div>' if use and use.get("largest_error_text") else "")
               + f'</div>{more}' + (f'<p class="note">{E(v["comparison_note"])}</p>' if v.get("comparison_note") else "") + f'{_proof(v)}'
               + (f'<p class="note">The formula in use, {E(use.get("name") or "")}, did not pass Nullius&rsquo;s checks: '
                  f'{E(use.get("reason") or "")}.</p>' if use and use.get("survived") is False and use.get("reason") else "")
               + f'<p class="law">{E(best["name"])}</p>'
               + (f'<p class="kind">{E(best["label"])}</p>' if best["label"] else "")
               + (f'<div class="eq">{_marked((v.get("pure") or {}).get("most_exact_formula") or {}, best["tuned_numbers"], v["title"])}</div>'
                  f'<p class="note">Tuned numbers are shown in orange and underlined in the formula.</p>'
                  + _copies((v.get("pure") or {}).get("most_exact_formula") or {}, v["title"], "the most exact formula")
                  if (v.get("pure") or {}).get("most_exact_formula") else "")
               + f'<details><summary>The formula as judged, as text</summary><pre>{E(best["expression"])}</pre></details><p class="meta">Judged {E(best["judged"])} by referee {E(best["referee"])} &middot; {link(best["record"], "the verdict, gate by gate (" + E(v["id"]) + "/" + E(best["id"]) + ")")} &middot; replay it: <code>nullius rejudge --ledger nullius-ledger --record {E(v["id"])}/{E(best["id"])}</code></p></div>')
    else:
        top = '<div class="box"><h3>Most exact formula on record</h3><p>None has passed the checks yet. It is an open question.</p></div>'
    ex = v["exact_definition"]
    pure_ = v.get("pure") or {}
    pd = pure_.get("exact_definition")
    shown, extra = "", ""
    if pd:
        rows_ = "".join(f'<div class="eq">{sanitize_mathml(m, v["id"]).replace("<math ", f"<math aria-label=" + chr(34) + E(lab) + chr(34) + " ", 1)}</div>'
                        for _, lab, m, _ in _forms(pd, v["title"]))
        tv = pd.get("test_values") or []
        tvr = "".join(f'<tr><td><code>{E(", ".join(f"{a}={b}" for a, b in {**(t.get("inputs") or {}), **t["at"]}.items()))}</code></td>'
                      f'<td><code>{E(t["value"])}</code></td></tr>' for t in tv[:5])
        shown = rows_ + _copies(pd, v["title"], "the exact definition") + _symbols(pd)
        extra = (f'<p class="note">Exact master, fingerprint <code>{E(pd["fingerprint"][:22])}&hellip;</code>. '
                 + ('Text, LaTeX, MathML and Python are all generated from it, and checked to read back to it exactly and '
                    'to agree with it to 40 digits.</p>' if all(c.get("passed") for c in pd.get("checks", [])) else
                    'Text, LaTeX, MathML and Python are generated from it. Not every generated form has passed its '
                    'read-back check yet: use the exact master and the reference code; the failed checks are listed in '
                    f'<a href="pure/{E(v["id"])}.json">its JSON</a>.</p>')
                 + (f'<details><summary>Test values (30 digits) to check any copy against</summary><table class="r">'
                    f'<tr><th>at (inputs in SI units, then the internal variable)</th><th>value</th></tr>{tvr}</table><p class="note">5 shown; all {len(tv)}: '
                    f'<a href="pure/{E(v["id"])}.json">pure/{E(v["id"])}.json</a></p></details>' if tv else ""))
    dfor = v.get("defined_for") or ""
    exact = (f'<div class="box"><h3>Exact definition</h3>'
             + (f'<p><b>What it assumes:</b> this is {E(dfor)}.</p>' if dfor and dfor != v["computes"] else "")
             + (shown or f'<p>{E(ex["text"])}</p>')
             + ('<p class="note">It has a closed form: the formula above is exact.</p>' if ex.get("closed_form_exists")
                else '<p class="note">It has no closed form: it is computed numerically, to any precision. The most exact formula below is the closest single equation on record.</p>')
             + (f'<details><summary>As plain text</summary><p>{E(ex["text"])}</p></details>' if shown else "")
             + extra
             + (f'<p>Compute it exactly: <code>{E(ex["python"])}</code> in the <a href="https://github.com/mark-hallam/nullius">nullius</a> package.</p>' if ex.get("python") else "")
             + f'<p>{link(ex.get("code"), "The reference code")}</p></div>')
    ranked = "".join(_law_row(x) for x in v["every_formula_by_accuracy"])
    table = (f'<div class="box"><h3>Every formula that passed, most exact first</h3><table class="r"><tr><th>Largest error</th>'
             f'<th>Formula</th><th>Tuned numbers</th><th></th></tr>{ranked}</table></div>') if ranked else ""
    lineage = "".join(f'<li><b>{E(cap(s["stage"]))}:</b> {E(s["what"])}. <span class="plain">{E(s["source"])}</span></li>'
                      for s in v["lineage"])
    lin = (f'<div class="box"><h3>Where it comes from</h3><ul class="l">{lineage}</ul>'
           f'<p class="note">{E(v["newness"])}</p></div>')
    links = ""
    for l_ in v["links"]:
        target = f'<a href="{E(l_["to"])}.html">{E(l_["to_title"])}</a>' if l_["kind"] == "formula" else E(l_["to_title"])
        verb = l_["type"] if l_["direction"] == "out" else REVERSE.get(l_["type"], l_["type"])
        links += f'<li><b>{E(cap(verb))}</b> {target}{(": " + E(l_["note"])) if l_["note"] else ""}</li>'
    con = f'<div class="box"><h3>Connected to</h3><ul class="l">{links}</ul><p><a href="map.html">The relationship map &#x203A;</a></p></div>' if links else ""
    chk = v.get("checked")
    if chk and chk.get("author"):
        vals = "".join(f'<li>{E(str(k.get("value")))} &mdash; {E(k.get("source", ""))}</li>' for k in v.get("published_values", []))
        inuse = ""
        if use and use.get("expression") and not use.get("largest_error_text"):
            inuse = (f'<p>Formula in use: {E(use.get("name") or "")}: <code>{E(use["expression"])}</code> '
                     f'<span class="plain">{E(use.get("source") or "")}</span> (not yet judged by the referee)</p>')
        con_ = (f'<div class="box"><h3>How this entry was checked</h3><p>Written by {E(chk["author"])}; checked by '
                'Nullius (units, the same value at 30 and 50 digits, every limit, every published value, anchored '
                f'to outside sources); reviewed by {E(chk.get("reviewer") or "")}, verdict: {E(chk.get("review") or "")}.'
                + (f' Standard reference: {E(chk["reference"].rstrip("."))}.' if chk.get("reference") else "")
                + '</p>' + (f'<p><b>Settled {E(chk["settled"].get("date", ""))}:</b> {E(chk["settled"].get("outcome", ""))} '
                            f'{E(chk["settled"].get("note", ""))} {link(chk["settled"].get("lean_file"), "The Lean proof")}.</p>'
                            if chk.get("settled") else "")
                + f'{inuse}' + (f'<p>Published values it reproduces:</p><ul class="l">{vals}</ul>' if vals else "")
                + '</div>')
    else:
        con_ = ""
    body = (f'<p class="crumbs"><a href="index.html">&#x2039; Formula library</a></p>{map_back(v["id"])}<h1>{E(v["title"])}</h1>'
            f'<p class="sub">{E(v["plain"] or cap(v["computes"]))}</p><div class="chips">{chips}</div>'
            f'{exact}{top}{_lean_box(v)}{table}{con_}{lin}{con}'
            f'<p class="note">For agents: <a href="{E(v["id"])}.json">{E(v["id"])}.json</a> &middot; <code>nullius lookup {E(v["id"])}</code></p>'
            '<script>document.querySelectorAll(".eq").forEach(e=>{if(e.scrollWidth>e.clientWidth+4){e.classList.add("wide");e.tabIndex=0;'
            'e.setAttribute("role","region");e.setAttribute("aria-label","Formula, wider than the screen: scroll sideways");'
            'const p=document.createElement("p");p.className="note";p.textContent="Wider than the screen: scroll the formula sideways →";'
            'e.after(p)}})</script>')
    return _shell(f'{v["title"]} - Stoodfast', body, css, v["computes"],
                  f'<link rel="alternate" type="application/json" href="{E(v["id"])}.json">')


def map_page(g, css):
    data = json.dumps(g).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    body = f'''<p class="crumbs"><a href="index.html">&#x2039; Formula library</a></p>
<h1>How formulas connect</h1>
<p class="sub">Blue: formulas. Grey: the shared mathematical pieces they are built on. Tap a formula to see its links; tap again to open it.</p>
<svg id="map" viewBox="-130 0 1220 760" role="img" aria-label="Relationship map of the formulas"></svg>
<p class="note">Machine-readable: <a href="graph.json">graph.json</a>.</p>
<script>
const G={data};const svg=document.getElementById('map'),NS='http://www.w3.org/2000/svg';
const order=Object.keys(G.fields).concat(['shared']);const by={{}};G.nodes.forEach(n=>(by[n.field]=by[n.field]||[]).push(n));
const used=order.filter(f=>by[f]);const pos={{}};const cx=480,cy=380;
// shared pieces on an inner ring, formulas on an outer ring grouped by field
const inner=by['shared']||[];inner.forEach((n,i)=>{{const a=2*Math.PI*i/inner.length-Math.PI/2;pos[n.id]=[cx+150*Math.cos(a),cy+130*Math.sin(a)]}});
const outer=used.filter(f=>f!=='shared').flatMap(f=>by[f]);outer.forEach((n,i)=>{{const a=2*Math.PI*i/outer.length-Math.PI/2;pos[n.id]=[cx+300*Math.cos(a),cy+320*Math.sin(a)]}});
const lines=G.links.filter(l=>pos[l.from]&&pos[l.to]).map(l=>{{const e=document.createElementNS(NS,'line');const[a,b]=[pos[l.from],pos[l.to]];
 e.setAttribute('x1',a[0]);e.setAttribute('y1',a[1]);e.setAttribute('x2',b[0]);e.setAttribute('y2',b[1]);const t=document.createElementNS(NS,'title');t.textContent=l.type+(l.note?': '+l.note:'');e.appendChild(t);svg.appendChild(e);return [l,e]}});
let sel=null;const groups={{}};
G.nodes.forEach(n=>{{const g=document.createElementNS(NS,'g');g.setAttribute('class',n.kind==='piece'?'p':'f');const[x,y]=pos[n.id];
 const c=document.createElementNS(NS,'circle');c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',n.kind==='piece'?7:9);g.appendChild(c);
 const t=document.createElementNS(NS,'text');t.setAttribute('x',x+(x>=cx?13:-13));t.setAttribute('y',y+4);t.setAttribute('text-anchor',x>=cx?'start':'end');t.textContent=n.title.length>38?n.title.slice(0,36)+'…':n.title;g.appendChild(t);
 const tt=document.createElementNS(NS,'title');tt.textContent=n.title+(n.error?' — largest error '+n.error:'')+(n.about?' — '+n.about:'');g.appendChild(tt);
 g.addEventListener('click',()=>{{if(sel===n.id&&n.kind==='formula'){{location.href=n.id+'.html';return}}sel=sel===n.id?null:n.id;draw()}});groups[n.id]=g;svg.appendChild(g)}});
function draw(){{const near=new Set(sel?[sel]:[]);lines.forEach(([l,e])=>{{const on=sel&&(l.from===sel||l.to===sel);e.classList.toggle('on',!!on);if(on){{near.add(l.from);near.add(l.to)}}}});
 Object.entries(groups).forEach(([id,g])=>g.classList.toggle('dim',!!sel&&!near.has(id)))}}
</script>'''
    return _shell("How formulas connect - Stoodfast", body, css, "Relationship map of the formulas in the Nullius library.",
                  '<link rel="alternate" type="application/json" href="graph.json">')


def error_summary(v) -> dict:
    """One formula's accuracy in a few fields: proven or measured, the value, and how a page shows it."""
    best, pb = v.get("most_exact_formula"), v.get("proven_error_bound") or {}
    if best and best.get("largest_error") is not None and pb.get("proven") and pb.get("bound"):
        return {"kind": "proven", "bound": pb["bound"], "text": f"<= {pct_up(pb['bound'])}",
                "measured_largest_error": best["largest_error"]}
    if best and best.get("largest_error") is not None:
        return {"kind": "measured", "largest_error": best["largest_error"], "text": best["largest_error_text"]}
    if best:
        return {"kind": "agrees with measurements", "text": "within the measurements' uncertainty"}
    if v["exact_definition"].get("closed_form_exists"):
        return {"kind": "exact closed form", "text": "exact"}
    return {"kind": "exact definition only", "text": "computed from its exact definition"}


def catalogue(lib, out) -> dict:
    """formulas/catalog.json: a light catalogue an agent can read whole; each entry links to its full JSON."""
    return {"about": "The Stoodfast formula catalogue: one short entry per formula. Each entry's json link has the full "
                     "entry (exact definition, most exact formula, tuned numbers, proven or measured error, pure form, "
                     "lineage); every full entry at once is formulas/all.json. Errors are relative fractions "
                     "(5.38e-5 = 0.0054%).",
            "full": f"{SITE}formulas/all.json", "fields": lib["fields"],
            "formulas": {fid: {"id": fid, "title": v["title"], "computes": v["computes"], "fields": v["fields"],
                               "error": error_summary(v), "json": v["json"]} for fid, v in sorted(out.items())}}


def guide(out):
    lines = ["# Nullius formula library", "",
             "> The most exact formula on record for each problem, judged by the Nullius referee, with the exact "
             "definition (computable to any precision), where every piece comes from, and how formulas connect.", "",
             "Use it like this: look up a formula; if you need the exact answer, compute the exact definition (Python "
             "path given); if you need one equation, use most_exact_formula and quote its largest_error and its "
             "tuned_numbers. Never present a formula here as new unless its 'newness' says the literature was checked.", "",
             DATA_NOTE, "",
             f"- Catalogue (light, one short entry per formula): {SITE}formulas/catalog.json",
             f"- Every formula in full (one large file): {SITE}formulas/index.json (the same file is also at formulas/all.json)",
             f"- Relationships: {SITE}formulas/graph.json",
             "- From a terminal: `pip install git+https://github.com/mark-hallam/nullius` then `nullius lookup <id>`", "",
             "## Formulas", ""]
    for fid, v in sorted(out.items()):
        b = v["most_exact_formula"]
        name = one_line(v["title"]).replace("]", "\\]")
        lines.append(f"- [{name}]({SITE}formulas/{fid}.json): {one_line(v['computes'])}" +
                     (f"; most exact on record: largest error {one_line(b['largest_error_text'])}, {len(b['tuned_numbers'])} tuned number(s)" if b else "; open question"))
    return "\n".join(lines) + "\n"


def build(out_dir: Path, meta, by_pack, css):
    lib, out = entries(meta, by_pack)
    d = out_dir / "formulas"
    d.mkdir(parents=True, exist_ok=True)
    pures = pure_forms()
    certs = {}
    for p in sorted((ROOT / "library" / "certified").glob("*.json")):
        try:
            c = load_json(p)
            certs[c["id"]] = c
        except (ValueError, KeyError):
            continue
    (d / "pure").mkdir(exist_ok=True)
    for fid, v in out.items():
        pf = pures.get(fid)
        if not pf:
            v["pure"] = None
            continue
        (d / "pure" / f"{fid}.json").write_text(json.dumps(pf, indent=1, ensure_ascii=False) + "\n")
        best = v["most_exact_formula"]
        match = None
        if best:
            rec = best["record"].rsplit("/", 1)[-1]
            match = next((x for x in pf["formulas_on_record"] if x["record"]["id"] == best["id"]
                          and x["record"]["name"] == best["name"]), None)
        cert = certs.get(fid)
        if cert and best and cert.get("formula", {}).get("id") == best["id"]:
            v["proven_error_bound"] = {k: cert.get(k) for k in ("proven", "bound", "range", "covers", "fixed", "method",
                                                                 "certified", "reason", "pieces")}
        v["pure"] = {"exact_definition": _pure_summary(pf["exact_definition"]),
                     "most_exact_formula": _pure_summary(match),
                     "all_checks_passed": pf.get("all_checks_passed"),
                     "file": f"{SITE}formulas/pure/{fid}.json"}
    g = graph(lib, out)
    (d / "all.json").write_text(json.dumps({"about": lib["_about"], "fields": lib["fields"], "formulas": out},
                                           indent=1, ensure_ascii=False) + "\n")
    (d / "catalog.json").write_text(json.dumps(catalogue(lib, out), indent=1, ensure_ascii=False) + "\n")
    (d / "index.json").write_text((d / "all.json").read_text())   # the full library stays at index.json: older engines read it
    (d / "graph.json").write_text(json.dumps(g, indent=1, ensure_ascii=False) + "\n")
    (d / "llms.txt").write_text(guide(out))
    (d / "index.html").write_text(index_page(lib, out, css))
    (d / "map.html").write_text(atlas_page(g, css, _shell, REVERSE, out))
    for fid, v in out.items():
        (d / f"{fid}.json").write_text(json.dumps(v, indent=1, ensure_ascii=False) + "\n")
        (d / f"{fid}.html").write_text(formula_page(lib, v, css))
    return len(out), len(g["links"])
