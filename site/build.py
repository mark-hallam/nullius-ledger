#!/usr/bin/env python3
"""Build the findings page from the ledger. Standard library only.

    python site/build.py [out_dir]          (default: _site)

Everything on the page comes from the records in ledger/, each of which was re-judged by the pinned referee
before it was accepted. site/problems.json adds only words: a plain description of each problem, which records
are the formula in use today, and which laws have had a literature search.

A law is placed at the highest level it reaches:
  1  passed      it survived the three gates
  2  better      it survived, and its largest error is below that of the formula in use (both from the ledger)
  3  checked     level 2 (or level 1 where the ledger holds no formula in use), and listed in problems.json as
                 literature-checked
Outputs: index.html, findings.json (the same content for programs and AI agents), llms.txt.
"""
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from safety import (E, FINGERPRINT, LICENCE, RECORD_ID, DATA_NOTE, check_id, clean, link, load_json,  # noqa: E402
                    one_line, plain_stats, readable, safe_url)
from figures import pct  # noqa: E402 - one way of writing an error, shared by every page

NEW_FORMULA_RULE = "at least twice as accurate as the formula in use, with no more tuned numbers than it"
LEVEL_NAME = {3: "Literature-checked", 2: "Beats the formula in use", 1: "Passed the checks", 0: "Rejected"}


def largest_error(rec):
    """Largest relative error on the referee's test grid, if the problem measures one; else None."""
    for g in rec["gates"]:
        if g["gate"] == "simulation":
            for c in g.get("checks", []):
                if c["name"].startswith("largest error"):
                    v = c["predicted"]
                    return v - 1 if isinstance(v, (int, float)) and math.isfinite(v) else math.inf
    return None


def _when(t) -> datetime:
    """A record's time, parsed, so records written with different UTC offsets sort in the order they happened."""
    try:
        d = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"refused: record time {t!r} is not an ISO 8601 time") from None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def load():
    meta = load_json(ROOT / "site" / "problems.json")
    by_fp = {}
    for f in sorted((ROOT / "ledger").glob("*/*.jsonl")):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                r = clean(json.loads(line))
            except ValueError as e:
                raise SystemExit(f"refused: {f.relative_to(ROOT)} line {n} is not valid JSON ({e})") from None
            r["_file"] = f.relative_to(ROOT).as_posix()
            where = r["_file"]                       # pack, id and fingerprint name the record's page
            check_id(r.get("pack"), "problem (pack) id", where)
            check_id(r.get("id"), "record id", where, RECORD_ID)
            check_id(r.get("fingerprint"), "fingerprint", where, FINGERPRINT)
            e = by_fp.setdefault((r["pack"], r["fingerprint"]), {"records": []})
            e["records"].append(r)
    laws = []
    for (pack, fp), e in by_fp.items():
        if fp in meta.get("replaced", {}):       # an earlier wording of a law, now on record in exact form
            continue
        recs = sorted(e["records"], key=lambda r: _when(r["time"]))
        r, o = recs[-1], recs[0]          # the latest judgement of this law; its first submission names and credits it
        laws.append({"pack": pack, "fingerprint": fp, "id": o["id"], "name": o["name"], "expression": r["expression"],
                     "tuned_names": reviewed(meta, pack, o["id"], list(r.get("params") or {}) + tuned_numbers(r["expression"])), "survived": bool(r["survived"]), "reason": r.get("reason", ""), "error": largest_error(r),
                     "contributors": sorted({x["contributor"] for x in recs}),
                     "proposer": o.get("proposer", ""), "first": o["time"], "last": r["time"],
                     "replications": len(recs) - 1, "file": r["_file"], "referee": r["versions"].get("nullius", "") + (f' (commit {r["versions"]["nullius_commit"]})' if r["versions"].get("nullius_commit") else ""),
                     "certificate": (r.get("certificate") or {}).get("sha256", ""), "_record": r})
    for law in laws:
        law["tuned"] = len(law["tuned_names"])
    check_unique_ids(meta, laws)
    return meta, laws


def check_unique_ids(meta, laws):
    """site/problems.json names laws by id (in_use, literature.laws, tuned_review), and certificates and record pages
    hang off them: refuse to build if two laws on record in one problem share an id, or if problems.json names an
    id that no law on record has, since either would let a reference land on the wrong formula."""
    seen = {}
    for x in laws:
        k = (x["pack"], x["id"])
        if k in seen:
            raise SystemExit(f"refused: two laws on record in {x['pack']} share the id {x['id']!r} (fingerprints "
                             f"{seen[k][:12]} and {x['fingerprint'][:12]}); give the new one its own id, or list the "
                             "earlier one under 'replaced' in site/problems.json")
        seen[k] = x["fingerprint"]
    named = []
    for pack, p in meta.get("problems", {}).items():
        named += [(pack, i, "in_use") for i in p.get("in_use", [])]
        named += [(pack, i, "literature.laws") for i in p.get("literature", {}).get("laws", [])]
    for pack, ids in meta.get("tuned_review", {}).items():
        if isinstance(ids, dict):
            named += [(pack, i, "tuned_review") for i in ids]
    missing = [f"{pack}/{i} ({where})" for pack, i, where in named if (pack, i) not in seen]
    if missing:
        raise SystemExit("refused: site/problems.json names laws that are not on record: " + ", ".join(missing))


def reviewed(meta, pack, law_id, names):
    """The automatic count corrected by the hand review in problems.json (tuned_review)."""
    r = meta.get("tuned_review", {}).get(pack, {}).get(law_id, {})
    out = [n for n in names if n not in r.get("not_tuned", [])]
    return out + [n for n in r.get("also_tuned", []) if n not in out]


def classify(meta, laws):
    by_pack = defaultdict(list)
    for law in laws:
        by_pack[law["pack"]].append(law)
    for pack, items in by_pack.items():
        p = meta["problems"].get(pack, {})
        base = [x for x in items if x["id"] in p.get("in_use", []) and x["error"] is not None]
        # the baseline is ONE formula in use, the most accurate (as the referee picks it): its error and its tuned
        # numbers are compared together, never the best error of one beside the fewest tuned numbers of another
        ref = min(base, key=lambda x: (x["error"], x["tuned"]), default=None)
        base_err = ref["error"] if ref else None
        base_tuned = ref["tuned"] if ref else None
        checked = set(p.get("literature", {}).get("laws", []))
        for x in items:
            x["baseline"] = base_err
            x["kind"] = ""                       # the referee's label for a law that beats the formula in use
            if x["survived"] and base_tuned is not None and x["error"] is not None and x["error"] < base_err:
                if x["tuned"] > base_tuned:
                    extra = x["tuned"] - base_tuned
                    x["kind"] = (f"Better fit: {extra} more tuned number{'' if extra == 1 else 's'} than the formula in "
                                 "use. More accurate, but tuning is not a discovery.")
                elif x["error"] * 2 <= base_err:
                    x["kind"] = f"New formula: {NEW_FORMULA_RULE}."
                else:
                    x["kind"] = "More accurate than the formula in use, but by less than a factor of two."
            if not x["survived"]:
                x["level"] = 0
            elif base_err is not None and x["error"] is not None and x["error"] < base_err:
                x["level"] = 3 if x["id"] in checked else 2
            elif base_err is None and x["id"] in checked:
                x["level"] = 3
            else:
                x["level"] = 1
    return by_pack


# Tuned numbers, counted the way the referee counts them (nullius/tuning.py): declared fitted constants, every decimal
# written into the formula that is not a whole number or a recognised exact constant, and every fractional power with
# a denominator divisible by 5.
import itertools
import re
_NUM = re.compile(r"(?<![A-Za-z_\d.])((?:\d+\.\d*|\.\d+)(?:[eE][-+]?\d+)?|\d+[eE][-+]?\d+)")
_BASE = (math.pi, math.exp(0.5772156649015329), 1.2020569031595942, 1.0369277551433699)
_TABLE = [_BASE[0] ** a * _BASE[1] ** b * _BASE[2] ** c * _BASE[3] ** d * p_ / q
          for a, b, c, d in itertools.product(range(-2, 3), range(-2, 3), range(-1, 2), range(-1, 2))
          for p_ in range(1, 13) for q in range(1, 13) if math.gcd(p_, q) == 1]


_SI = (1.380649e-23, 1.602176634e-19, 6.62607015e-34, 1.380649e-23 / 1.602176634e-19, 6.02214076e23, 299792458.0)


def _exact(lit):
    mant = lit.lower().split("e")[0].replace(".", "").lstrip("0")
    if len(mant.rstrip("0")) < 7:
        return False
    x = float(lit)
    if not math.isfinite(x) or x == 0:          # 1e400 overflows: not an exact constant, and no logarithm to take
        return False
    tol = 0.6 * 10.0 ** (math.floor(math.log10(abs(x))) - (len(mant) - 1))
    si = any(abs(v - x) <= 0.6 * 10.0 ** (math.floor(math.log10(v)) - (len(mant) - 1)) for v in _SI)
    return si or any(abs(v - x) <= tol for v in _TABLE)


_FRAC_POWER = re.compile(r"\*\*\s*\(\s*(\d+)\s*/\s*(\d+)\s*\)")


def tuned_numbers(expression):
    """Numbers written into the formula that count as tuned: every decimal that is not a whole number and not a
    recognised exact constant, and every fractional power with a denominator divisible by 5 (87/10)."""
    seen = []
    for m in _NUM.finditer(expression):
        lit = m.group(1)
        if not float(lit).is_integer() and lit not in seen and not _exact(lit):
            seen.append(lit)
    for m in _FRAC_POWER.finditer(expression):
        p_, q = int(m.group(1)), int(m.group(2))
        if q and q % 5 == 0 and p_ % q and f"{p_}/{q}" not in seen:     # x**(1/0) is not a power to count
            seen.append(f"{p_}/{q}")
    return seen


def card(law, p, site, default_who: tuple[str, str] | None = None):
    err, base = law["error"], law["baseline"]
    rows = ""
    if err is not None:
        rows += f'<div class="num"><b>{pct(err)}</b><span>largest error of this formula, measured at 400 points</span></div>'
    which = f': {E(", ".join(law["tuned_names"]))}' if law["tuned_names"] else ""
    rows += (f'<div class="num"><b>{law["tuned"]}</b><span>tuned number{"" if law["tuned"] == 1 else "s"} '
             f'(fitted to data, not from theory){which}</span></div>')
    if base is not None and law["level"] >= 2:
        rows += f'<div class="num old"><b>{pct(base)}</b><span>{E(p.get("in_use_name", "the formula in use"))}</span></div>'
    elif p.get("in_use_name") and law["level"] == 3:
        rows += f'<div class="num old"><b>&nbsp;</b><span>in use: {E(p["in_use_name"])}</span></div>'
    note = p.get("literature", {}).get("note", "") if law["level"] == 3 else ""
    who = ", ".join(law["contributors"])
    links = [link(p["writeup"], "Write-up and proof")] if p.get("writeup") else []
    links.append(link(f'{site["ledger"]}/blob/main/{law["file"]}', "Ledger record"))
    meta_bits = []
    if not default_who or (who, law["proposer"]) != default_who:
        meta_bits.append(f'Submitted by {E(who)} &middot; proposed by {E(law["proposer"])}')
    meta_bits.append(E(law["last"][:10]))
    meta_bits.append(f'referee {E(law["referee"])}')
    if law["replications"]:
        meta_bits.append(f'{law["replications"]} replication(s)')
    return f'''<article class="card" data-level="{law["level"]}" data-pack="{E(law["pack"])}">
<div class="tag l{law["level"]}">{LEVEL_NAME[law["level"]]}</div>
<h3><a href="../formulas/{E(law["pack"])}.html" style="color:inherit">{E(p.get("title", law["pack"]))} &rsaquo;</a></h3>
<p class="plain">{E(p.get("plain", ""))}</p>
<div class="nums">{rows}</div>
<p class="law">{E(law["name"])}</p>
{f'<p class="kind">Why it was rejected: {E(plain_stats(law["reason"]))}</p>' if law["level"] == 0 and law.get("reason") else ''}
{f'<p class="kind">{E(law["kind"])}</p>' if law.get("kind") else ''}
{f'<p class="note">{E(note)}</p>' if note else ''}
<details><summary>The formula, as judged</summary><pre>{E(law["expression"])}</pre></details>
<p class="meta">{" &middot; ".join(meta_bits)}</p>
<p class="links">{" ".join(links)}</p>
</article>'''


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--line:#e5e5ea;--card:#f5f5f7;--acc:#0071e3;--ok:#248a3d;--warn:#b25000}
@media (prefers-color-scheme:dark){:root{--bg:#000;--fg:#f5f5f7;--mut:#a1a1a6;--line:#2c2c2e;--card:#1c1c1e;--acc:#2997ff;--ok:#30d158;--warn:#ff9f0a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:1.0625rem/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif}
main{max-width:53.75rem;margin:0 auto;padding:min(3rem,8vw) min(1.375rem,4vw) 5.625rem}h1{font-size:clamp(1.75rem,6vw,2.5rem);line-height:1.1;letter-spacing:-.02em;margin:0 0 0.625rem;overflow-wrap:anywhere}
h2{font-size:1.5rem;letter-spacing:-.01em;margin:3.25rem 0 0.75rem;overflow-wrap:anywhere}h3{font-size:1.25rem;margin:0.375rem 0 0.25rem;letter-spacing:-.01em;overflow-wrap:anywhere}p,li,td,th,summary{margin:0 0 0.75rem;overflow-wrap:anywhere}li,td,th,summary{margin:0}
.sub{color:var(--mut);font-size:1.25rem;margin-bottom:1.75rem;max-width:40em}a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
.stats{display:flex;gap:0.875rem;flex-wrap:wrap;margin:0 0 1.875rem}.stats div{flex:1 1 9.375rem;background:var(--card);border-radius:16px;padding:1rem 1.125rem}
.stats a{flex:1 1 9.375rem;color:inherit;text-decoration:none}.stats a div{height:100%}.stats a:hover div{background:var(--line)}
.stats b{display:block;font-size:1.875rem;letter-spacing:-.02em}.stats span{color:var(--mut);font-size:0.875rem}
.seg{display:inline-flex;background:var(--card);border-radius:10px;padding:0.1875rem;margin:0.375rem 0 1.25rem;flex-wrap:wrap}
.seg button{font:inherit;font-size:0.875rem;border:0;background:transparent;color:var(--fg);padding:0.4375rem 0.875rem;min-height:2.75rem;border-radius:8px;cursor:pointer}
.seg.one{flex-wrap:nowrap;max-width:100%}.seg.one button{white-space:nowrap;padding:0.4375rem 0.75rem}@media (max-width:40em){.seg.one{display:grid;grid-template-columns:1fr 1fr;width:100%;gap:0.1875rem}.seg.one button{white-space:normal;text-align:center;padding:0.4375rem 0.5rem;min-width:0}}
.seg button[aria-pressed=true]{background:var(--bg);box-shadow:0 1px 3px rgba(0,0,0,.18);font-weight:600}
.card{background:var(--card);border-radius:18px;padding:1.375rem 1.5rem;margin:0 0 1rem}.plain{color:var(--mut)}
.tag{display:inline-block;font-size:0.75rem;font-weight:600;letter-spacing:.02em;padding:0.1875rem 0.5625rem;border-radius:999px;border:1px solid var(--line);color:var(--mut)}
.tag.l3{color:var(--ok);border-color:var(--ok)}.tag.l2{color:var(--acc);border-color:var(--acc)}.tag.l0{color:var(--warn);border-color:var(--warn)}
.nums{display:flex;gap:1.25rem 1.625rem;flex-wrap:wrap;margin:0.875rem 0 0.75rem}.num{min-width:0;max-width:100%}.num b{display:block;font-size:1.75rem;letter-spacing:-.02em;color:var(--acc);overflow-wrap:anywhere}
.num span{color:var(--mut);font-size:0.875rem}.num.old b{color:var(--mut)}.law{font-weight:600;margin-bottom:0.375rem}.kind{font-size:0.9375rem;margin:0 0 0.5rem}.note{font-size:0.9375rem;color:var(--mut)}
details{margin:0.5rem 0 0.625rem}summary{cursor:pointer;color:var(--acc);font-size:0.9375rem}
pre{font:0.8125rem/1.55 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap;word-break:break-word;background:var(--bg);border:1px solid var(--line);border-radius:12px;padding:0.75rem 0.875rem;margin:0.625rem 0 0}
.meta{font-size:0.8125rem;color:var(--mut);margin:0 0 0.375rem}.links{font-size:0.9375rem;margin:0}.links a{margin-right:1.125rem}
table{width:100%;border-collapse:collapse;font-size:0.9375rem}th,td{text-align:left;padding:0.5625rem 0.5rem;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--mut);font-weight:500}
@media (max-width:40em){table.probs-tbl thead{display:none}table.probs-tbl,table.probs-tbl tbody,table.probs-tbl tr,table.probs-tbl td{display:block;width:100%}table.probs-tbl tr{background:var(--card);border-radius:14px;padding:0.75rem 0.875rem;margin:0 0 0.625rem;border:0}table.probs-tbl td{border:0;padding:0.1875rem 0}table.probs-tbl td[data-label]:before{content:attr(data-label) ": ";font-weight:600;color:var(--mut);font-size:0.8125rem}table.probs-tbl td.prob-name:before{display:none}}
ol,ul{padding-left:1.375rem}li{margin:0.375rem 0}.foot{color:var(--mut);font-size:0.875rem;margin-top:3.125rem}.hide{display:none}
code{font:0.875rem ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--card);padding:1px 0.3125rem;border-radius:5px;overflow-wrap:anywhere}
"""

JS = """
const btns=[...document.querySelectorAll('.seg button')],cards=[...document.querySelectorAll('.card')],empty=document.getElementById('empty'),packSel=document.getElementById('pack-filter'),det=document.getElementById('judged-section');
let curMin=3,curMax=3;
function show(min,max){curMin=min;curMax=max;const pk=packSel?packSel.value:'';let n=0;cards.forEach(c=>{const l=+c.dataset.level,on=l>=min&&l<=max&&(!pk||c.dataset.pack===pk);c.classList.toggle('hide',!on);n+=on});empty.classList.toggle('hide',n>0)}
btns.forEach(b=>b.addEventListener('click',()=>{btns.forEach(x=>x.setAttribute('aria-pressed',x===b));show(+b.dataset.min,+b.dataset.max)}));
if(packSel)packSel.addEventListener('change',()=>show(curMin,curMax));
document.querySelectorAll('.stats a[data-jump]').forEach(a=>a.addEventListener('click',()=>{if(det)det.open=true;const[lo,hi]=a.dataset.jump.split(',').map(Number);show(lo,hi);btns.forEach(x=>x.setAttribute('aria-pressed',+x.dataset.min>=lo&&+x.dataset.max<=hi))}));
document.querySelectorAll('a[href="#judged-section"]').forEach(a=>a.addEventListener('click',()=>{if(det)det.open=true}));
if(location.hash==='#judged'||location.hash==='#judged-section'){if(det)det.open=true}
show(3,3);
"""


def page(meta, laws, by_pack):
    site, probs = meta["site"], meta["problems"]
    order = sorted(laws, key=lambda x: (-x["level"], x["error"] if x["error"] is not None else 9, x["pack"], x["id"]))
    count = {k: sum(1 for x in laws if x["level"] == k) for k in LEVEL_NAME}
    people = sorted({c for x in laws for c in x["contributors"]})
    records = sum(1 + x["replications"] for x in laws)
    solved = len({x["pack"] for x in laws if x["level"] == 3})
    crowd = f'<div><b>{len(people)}</b><span>contributors</span></div>' if len(people) >= 3 else ""
    who_counts = defaultdict(int)
    for x in order:
        who_counts[(", ".join(x["contributors"]), x["proposer"])] += 1
    default_who = max(who_counts, key=who_counts.get) if who_counts else None
    if default_who and who_counts[default_who] < 3:
        default_who = None
    shared_note = (f'<p class="note" style="margin:0 0 0.75rem">Unless noted on a card, candidates below were submitted by '
                   f'{E(default_who[0])} (proposed by {E(default_who[1])}).</p>') if default_who else ""
    cards = "\n".join(card(x, probs.get(x["pack"], {}), site, default_who=default_who) for x in order)
    pack_opts = '<option value="">All problems</option>' + "".join(
        f'<option value="{E(pk)}">{E(probs.get(pk, {}).get("title", pk))} ({len(by_pack[pk])})</option>'
        for pk in sorted(by_pack, key=lambda k: probs.get(k, {}).get("title", k)))
    rows = ""
    for pack in sorted(by_pack, key=lambda k: (bool(probs.get(k, {}).get("test")), probs.get(k, {}).get("title", k))):
        items, p = by_pack[pack], probs.get(pack, {})
        best = min((x["error"] for x in items if x["survived"] and x["error"] is not None), default=None)
        rows += (f'<tr><td class="prob-name"><b>{E(p.get("title", pack))}</b><br><span class="plain">{E(p.get("plain", ""))}</span></td>'
                 f'<td data-label="Formulas judged">{len(items)}</td><td data-label="Passed">{sum(x["survived"] for x in items)}</td><td data-label="Best error">{pct(best) if best is not None else "&ndash;"}</td></tr>')
    updated = datetime.now(timezone.utc).strftime("%d %B %Y, %H:%M UTC").lstrip("0")
    add_cmds = (f'pip install "nullius[all] @ git+{site["repo"]}@v0.20.0"\n'
                f'git clone {site["ledger"]}\n'
                f'nullius loop bcs-gap --rounds 3                      # your own AI proposes, the referee judges\n'
                f'nullius submit runs/bcs-gap/<run> --ledger nullius-ledger --contributor <you> --open-pr')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(site["title"])}</title><meta name="description" content="{E(site["tagline"])}">
<link rel="alternate" type="application/json" href="findings.json" title="Findings, machine-readable">
<style>{CSS}</style></head><body><main>
<h1>{E(site["title"])}</h1>
<p class="sub">Every candidate formula Nullius, Stoodfast&rsquo;s open referee, has judged: what passed, what did not and why, straight from the public ledger. Each formula&rsquo;s own page has its exact form and proof.</p>
<details style="margin:0 0 1.5rem"><summary class="disclose-sum">What the labels mean</summary><p class="note" style="margin-top:0.5rem">A formula <b>passed the checks</b> if its units are proved and it holds on data and exact theory; it <b>beats the formula in use</b> if it is also more accurate than what people use today; it is <b>literature-checked</b> once a search did not find it in print. Separately, a result is a <b>new formula</b> if it is {NEW_FORMULA_RULE}, and a <b>better fit</b> if it is more accurate only by using more tuned numbers.</p></details>

<div class="stats"><a href="#judged-section" data-jump="3,3"><div><b>{count[3]}</b><span>literature-checked formulas, for {solved} problems</span></div></a><a href="#judged-section" data-jump="1,3"><div><b>{count[3] + count[2] + count[1]}</b><span>formulas that passed the checks</span></div></a><a href="#judged-section" data-jump="0,0"><div><b>{count[0]}</b><span>formulas rejected, with the reason kept</span></div></a><a href="#problems"><div><b>{len(by_pack)}</b><span>problems open to anyone</span></div></a>{crowd}</div>
<h2>Latest findings</h2>
<div class="inuse-filters" style="margin-bottom:0.5rem">
<div class="seg one" id="judged" role="group" aria-label="Which formulas to show" style="margin:0">
<button data-min="3" data-max="3" aria-pressed="true">Literature-checked ({count[3]})</button>
<button data-min="2" data-max="2" aria-pressed="false">Beats in use ({count[2]})</button>
<button data-min="1" data-max="1" aria-pressed="false">Passed ({count[1]})</button>
<button data-min="0" data-max="0" aria-pressed="false">Rejected ({count[0]})</button>
</div>
<select id="pack-filter" aria-label="Filter judged candidates by problem">{pack_opts}</select>
</div>
{shared_note}
{cards}
<p id="empty" class="note hide">Nothing at this level yet.</p>
<h2>What the levels mean</h2>
<ol>
<li><b>Passed the checks.</b> The units are proved consistent, the formula holds on numbers it was not tuned on, and it matches exact theory at the extremes. Automatic.</li>
<li><b>Beats the formula in use.</b> It passed, and its largest error is smaller than that of the formula people use today, judged by the same referee on the same test grid. Before it is accepted, it is also judged again with the fitting and scoring data swapped, on three more random splits, and re-checked in 50-digit arithmetic. Automatic.</li>
<li><b>Tuned numbers.</b> Every card says how many numbers in the formula were tuned to fit the data rather than derived from theory (fitted constants, every decimal written into the formula, and every power written as a fraction such as 87/10, the usual way a switch steepness is written; a tuned whole number is named in the formula&rsquo;s notes). Numbers that come from theory are written exactly, with fractions, &pi;, square roots, Euler&rsquo;s constant and the zeta values &zeta;(3) to &zeta;(11), so you can see at a glance which numbers are theory and which were tuned. Each tuned number is a limitation: it is only trusted over the range it was tuned on. Adding tuned numbers always improves a fit, so it is never a breakthrough on its own: the referee calls a result a <i>new formula</i> only if it is {NEW_FORMULA_RULE}, and a <i>better fit</i> if it is more accurate only by using more tuned numbers.</li>
<li><b>Literature-checked.</b> A search of the published literature did not find the formula, and the note on the card says what was not read. This is "not found in the sources checked". It is never a claim to be first.</li>
</ol>
<p>Errors are the largest gap between the formula and the exact answer over the referee's whole test grid, which is wider than the range some published formulas were made for.</p>
<h2 id="problems">Every problem</h2>
<table class="probs-tbl"><thead><tr><th>Problem</th><th>Formulas judged</th><th>Passed</th><th>Best error</th></tr></thead><tbody>{rows}</tbody></table>
<h2>Add yours</h2>
<p>Run the referee on your own computer and your own AI account. Everything you judge, pass or fail, can be added here under your name. Each record is re-judged automatically before it is accepted.</p>
<div class="code"><div class="codebar"><span>Terminal</span><button class="copy" type="button" aria-label="Copy submit commands" data-copy="{E(add_cmds)}">Copy</button></div><pre><code>{E(add_cmds)}</code></pre></div>
<p>{link(site["article"], "The story, in plain words")} &nbsp; {link(site["repo"], "The referee")} &nbsp; {link(site["ledger"], "The ledger")} &nbsp; <a href="findings.json">This page as data</a></p>
<p class="foot">{records} records in the ledger. Built from them on {updated}. For AI agents: <a href="llms.txt">llms.txt</a> and <a href="findings.json">findings.json</a> carry the same content.</p>
</main><script>{JS}</script></body></html>'''


def feed(meta, laws):
    probs = meta["problems"]
    out = []
    for x in sorted(laws, key=lambda x: (-x["level"], x["pack"], x["id"])):
        p = probs.get(x["pack"], {})
        out.append({"level": x["level"], "level_name": LEVEL_NAME[x["level"]], "problem": x["pack"], "title": p.get("title", x["pack"]),
                    "plain": p.get("plain", ""), "law_id": x["id"], "law": x["name"], "expression": x["expression"],
                    "largest_error": None if x["error"] is None or not math.isfinite(x["error"]) else x["error"],
                    "largest_error_text": pct(x["error"]) if x["error"] is not None else "",
                    "error_status": "measured",
                    "error_unit": "relative fraction (multiply by 100 for percent)",
                    "formula_in_use_error": None if x["baseline"] is None or not math.isfinite(x["baseline"]) else x["baseline"],
                    "formula_in_use_error_text": pct(x["baseline"]) if x["baseline"] is not None else "",
                    "formula_in_use": p.get("in_use_name"), "tuned_numbers": x["tuned"], "tuned": x["tuned_names"],
                    "reason": readable(x.get("reason", "")), "label": x.get("kind", ""), "literature_note": p.get("literature", {}).get("note") if x["level"] == 3 else None,
                    "contributors": x["contributors"], "proposer": x["proposer"], "judged": x["last"], "replications": x["replications"],
                    "fingerprint": x["fingerprint"], "record": f'{meta["site"]["ledger"]}/blob/main/{x["file"]}', "writeup": safe_url(p.get("writeup"))})
    return {"about": "Every law in the Nullius ledger with its level. Level 3 means 'not found in the sources checked', never 'first'. "
                     + DATA_NOTE,
            **LICENCE, "levels": LEVEL_NAME, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "laws": out}


def llms(meta, data):
    lines = [f'# {one_line(meta["site"]["title"])}', "", f'> {one_line(meta["site"]["tagline"])} Level 3 means "not found in the sources checked", never "first".', "",
             DATA_NOTE, "", "## Literature-checked findings", ""]
    for x in data["laws"]:
        if x["level"] == 3:
            err = "" if x["largest_error"] is None else f' Largest error {pct(x["largest_error"])}.'
            base = "" if x["formula_in_use_error"] is None else f' Formula in use ({x["formula_in_use"]}): {pct(x["formula_in_use_error"])}.'
            name = one_line(f'{x["title"]}: {x["law"]}').replace("]", "\\]")
            lines.append(f'- [{name}]({safe_url(x["writeup"]) or safe_url(x["record"]) or ""}): {one_line(x["plain"])}{(" " + one_line(err)) if err else ""}{(" " + one_line(base)) if base else ""}'
                         f' Formula: `{one_line(x["expression"]).replace("`", "")}`')
    lines += ["", "## Everything, as data", "", "- [findings.json](findings.json): every law judged, with level, error, contributor and record link",
              f'- [The referee]({meta["site"]["repo"]})', f'- [The ledger]({meta["site"]["ledger"]})']
    return "\n".join(lines) + "\n"


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
    out.mkdir(parents=True, exist_ok=True)
    meta, laws = load()
    by_pack = classify(meta, laws)
    data = feed(meta, laws)
    (out / "findings").mkdir(exist_ok=True)
    (out / "findings" / "index.html").write_text(page(meta, laws, by_pack).replace('href="formulas/"', 'href="../formulas/"')
                                                 .replace('href="formulas/', 'href="../formulas/'))
    (out / "findings.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    (out / "findings" / "findings.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    (out / "findings" / "llms.txt").write_text(llms(meta, data))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from library import build as build_library
    n, k = build_library(out, meta, by_pack, CSS)
    print(f"formula library: {n} formulas, {k} links -> {out / 'formulas'}")
    (out / "404.html").write_text('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark"><title>Not found - '
        'Stoodfast</title><body style="font:1.0625rem -apple-system,system-ui,sans-serif;max-width:35rem;margin:18vh auto;'
        'padding:0 1.5rem"><h1 style="font-size:2.125rem">That page is not here.</h1><p>The address may have changed.</p>'
        '<p><a href="https://stoodfast.com/formulas/">Open the formula library</a> &middot; '
        '<a href="https://stoodfast.com/">Stoodfast home</a></p></body></html>')
    from stoodfast import build as build_stoodfast, record_page, stale_certificates
    for c in stale_certificates(laws):
        print(f"warning: certificate {c} proves an earlier wording of its formula; no page shows it as proven "
              "until the formula is certified again (nullius certify)", file=sys.stderr)
    for x in laws:                                         # a readable page for every verdict
        d = out / "records" / x["pack"]
        d.mkdir(parents=True, exist_ok=True)
        (d / f'{x["id"]}-{x["fingerprint"][:8]}.html').write_text(
            record_page(x, meta["problems"].get(x["pack"], {}).get("title", x["pack"])))
    print(f"stoodfast pages: {build_stoodfast(out)} greatest findings on the home page")
    from contribute import build as build_contribute
    print(f"contribute page: open jobs {build_contribute(out)}")
    from findable import finish                              # last: it reads every page and file written above
    f = finish(out, meta, laws)
    print(f"findable: {f['pages']} pages with canonical links and JSON-LD in {len(f['sitemaps']) - 1} sitemaps, "
          f"{len(f['files'])} lookup shards, {f['aliases']} names, {f['keywords']} words, {f['symbols']} symbols, "
          f"{f['claims']} audited claims, {f['manifest_files']} files in manifest.json")
    print(f"{len(laws)} laws from {sum(1 + x['replications'] for x in laws)} records ->", out,
          {LEVEL_NAME[k]: sum(1 for x in laws if x["level"] == k) for k in LEVEL_NAME})
    # The contract: every data file must match its schema in openapi.json, which the connector and the packages
    # read these files by. A change of shape that the contract does not describe stops the build here.
    import subprocess
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_contract.py"), str(out),
                        "--openapi", str(ROOT / "site" / "static" / "openapi.json"), "--sample", "0"],
                       capture_output=True, text=True)
    print("contract:", (r.stdout.strip().splitlines() or ["(no output)"])[-1])
    if r.returncode != 0:
        raise SystemExit("the built files do not match openapi.json:\n" + r.stdout[-3000:] + r.stderr[-1000:])


if __name__ == "__main__":
    main()
