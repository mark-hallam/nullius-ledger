"""Findable and canonical: everything that lets a search engine, an AI agent or a scientist find a Stoodfast formula,
check what is proven about it, cite it and trust the file they fetched. All of it is generated at build time from the
data (specs, pure forms, certificates, the ledger, published-claims.json, the git history of library/); nothing here is
a list kept by hand, except three small tables that are checked facts (units, constants, special functions) and say
how much they cover.

    enrich(lib, out)       called by library.build before the pages are written: adds to every formula entry its
                           unified accuracy object, the audited everyday formulas for it, its licence, identifiers,
                           citation links and standard-vocabulary codes
    finish(out, meta, laws) called last by build.main: lookup shards, per-claim files, citations, changelog, errata,
                           canonical links, Open Graph and JSON-LD on every page, sitemaps, robots.txt, manifest.json

Every value read from data is untrusted: it is escaped with E() in HTML, written with json.dumps in JSON, kept to one
line in text files, and a link is made only from an https URL (safe_url).
"""
from __future__ import annotations

import ast
import functools
import hashlib
import html
import json
import re
import shutil
import subprocess
import unicodedata
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

from safety import DATA_NOTE, E, LICENCE, check_id, clean, link, load_json, one_line, safe_url, spec_files
from figures import has_proven_bound, pct, pct_up
import kinds
import library
import stoodfast

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://stoodfast.com/"
LEDGER = stoodfast.LEDGER
BLOB = library.REPO
LIMIT = 15_000            # bytes: the most a lookup shard may weigh, so a web-fetch tool reads it whole
PER_SITEMAP = 500
MAX_POSTINGS = 60         # a word or name found in more formulas than this does not narrow a search: it is counted, not listed

# ---- licences (owner's decision, 14 December 2026: data CC BY 4.0, code Apache 2.0) ---------------------------------
DATA_LICENCE = {"spdx": LICENCE["license"], "name": "Creative Commons Attribution 4.0 International",
                "url": LICENCE["license_url"], "attribution": LICENCE["attribution"]}
CODE_LICENCE = {"spdx": "Apache-2.0", "name": "Apache License 2.0", "url": LEDGER + "/blob/main/LICENSE"}
THIRD_PARTY = ("Third-party content keeps its own terms: results from OpenAI's mathematics repository are Apache-2.0 at "
               "source, and Stoodfast's records about them are its own summaries; quoted accuracy claims are short "
               "quotations with their sources.")
AUTHOR = {"name": "Mark Hallam", "family": "Hallam", "given": "Mark", "url": "https://markhallam.com.au"}

REPORTED = "reported by a lab, not independently confirmed"
# The five statuses of a formula, then the four of a statement of mathematics or statistics (kinds.STATUSES: proven
# identity, proven inequality, proven in part, checked, not a proof). "proven" alone is a proven error bound.
EXACT = library.EXACT          # "exact as written": the status of an entry whose own formula is its definition
FORMULA_STATUSES = ("proven", "measured", REPORTED, library.MACHINE_CHECKED, EXACT)
STATUSES = FORMULA_STATUSES + kinds.STATUSES
UNIT = "relative fraction"
ABSOLUTE = "absolute error (approximation minus exact value)"      # the unit of an audit whose error is absolute


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"


def _pretty(obj) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def _plain(h) -> str:
    """Text of a short piece of the site's own HTML (the audited-claims table): tags dropped, entities decoded."""
    s = re.sub(r"<sup>(.*?)</sup>", r"^\1", str(h or ""))
    s = re.sub(r"<sub>(.*?)</sub>", r"_\1", s)
    return html.unescape(re.sub(r"<[^>]+>", "", s))


def _cap(text, n: int) -> str:
    s = one_line(text)
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


# ---- git history (read-only) ----------------------------------------------------------------------------------------

_GIT = None


def git_history() -> dict:
    """Commits that touched library/ or the audited-claims file, newest first, read with `git log` (which changes
    nothing). {"commits": [{"hash", "date", "subject", "files": [(status, path)]}], "complete": bool}. Without git, or
    outside a repository, the list is empty; in a shallow clone it holds what the clone has and says so."""
    global _GIT
    if _GIT is not None:
        return _GIT
    out = {"commits": [], "complete": False}
    try:
        run = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, timeout=120)  # noqa: E731
        shallow = run("rev-parse", "--is-shallow-repository")
        log = run("log", "--no-renames", "--format=%x1e%H%x1f%cI%x1f%s", "--name-status", "--",
                  "library", "site/published-claims.json")
    except (OSError, subprocess.SubprocessError):
        _GIT = out
        return out
    if log.returncode == 0:
        for block in log.stdout.split("\x1e")[1:]:
            head, _, rest = block.partition("\n")
            parts = head.split("\x1f")
            if len(parts) != 3 or not re.fullmatch(r"[0-9a-f]{40,64}", parts[0]):
                continue
            files = [tuple(l.split("\t", 1)) for l in rest.splitlines() if "\t" in l]
            out["commits"].append({"hash": parts[0], "date": parts[1], "subject": _cap(clean(parts[2]), 200),
                                   "files": files})
        out["complete"] = shallow.returncode == 0 and shallow.stdout.strip() == "false"
    _GIT = out
    return out


def file_dates() -> dict:
    """path -> the date (YYYY-MM-DD) of the newest commit in the history at hand that touched it."""
    dates = {}
    for c in git_history()["commits"]:
        for _, path in c["files"]:
            dates.setdefault(path, c["date"][:10])
    return dates


def data_date() -> str | None:
    commits = git_history()["commits"]
    return commits[0]["date"][:10] if commits else None


# ---- the unified accuracy object ------------------------------------------------------------------------------------

def pure_main(v: dict) -> dict:
    """The pure form of what a record is about: a formula's exact definition, or the statement of an identity,
    inequality, closed form, distribution or statistic."""
    return (v.get("pure") or {}).get("statement" if kinds.is_kind(v) else "exact_definition") or {}


def _sym_range(v) -> str | None:
    if kinds.is_kind(v):                                    # the domain, as the engine describes it
        return (v.get("status") or {}).get("domain") or None
    pd = (v.get("pure") or {}).get("exact_definition") or {}
    bits = []
    for k, s in (pd.get("symbols") or {}).items():
        r = s.get("range") if isinstance(s, dict) else None
        if isinstance(r, (list, tuple)) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r):
            bits.append(f"{k} from {r[0]:g} to {r[1]:g}")
    return "; ".join(bits) or None


def accuracy(v: dict) -> dict:
    """One object that says how accurate a formula entry is and how that is known, the same shape on every record:
    status is exactly one of STATUSES, value is a relative fraction (or null where there is no number), and
    evidence_url is where to check it. Proven, measured and reported are never mixed."""
    best = v.get("most_exact_formula") or None
    pb = v.get("proven_error_bound") or {}
    pv = v.get("provenance") or {}
    chk = v.get("checked") or {}
    ex = v.get("exact_definition") or {}
    page = v.get("page") or f"{BASE}formulas/{v.get('id')}.html"
    a = {"status": None, "value": None, "unit": UNIT, "percent_text": None, "range": None, "method": None,
         "evidence_url": None, "applies_to": None}
    cs = pv.get("claim_status")
    if kinds.is_kind(v) and cs not in (library.UNCONFIRMED, library.MACHINE_CHECKED):
        a = kinds.accuracy(v, BASE)                         # a statement: its status is the engine's level, in words
        if chk.get("review"):
            a["independent_review"] = chk["review"]
        return a
    if cs in (library.UNCONFIRMED, library.MACHINE_CHECKED):
        lean = pv.get("lean") or {}
        lab = pv.get("lab") or "a lab"
        a["applies_to"], a["range"] = "exact_definition", _sym_range(v)
        if cs == library.MACHINE_CHECKED:
            a["status"] = library.MACHINE_CHECKED
            a["method"] = (f"Reported by {lab}. {lean.get('compiled_by_stoodfast') or ''} No mathematician outside the "
                           "lab has confirmed the result yet.").replace("  ", " ")
            a["evidence_url"] = safe_url(lean.get("statement_file")) or safe_url(pv.get("source")) or page
        else:
            a["status"] = REPORTED
            a["method"] = (f"Reported by {lab}. The formula is evaluated exactly as written; that it equals the "
                           "quantity named is the lab's own report, which nobody outside the lab has confirmed.")
            a["evidence_url"] = safe_url(pv.get("source")) or page
    elif has_proven_bound(v):
        a.update(status="proven", value=pb["bound"], percent_text="<= " + pct_up(pb["bound"]),
                 range=library._range_short(pb.get("covers") or pb.get("range") or {}) or None,
                 method=pb.get("method") or "Arb ball arithmetic over the whole range",
                 evidence_url=f"{BLOB}library/certified/{v['id']}.json", applies_to="most_exact_formula")
        a["measured_value"] = best["largest_error"]
        a["measured_percent_text"] = best.get("largest_error_text")
    elif best and best.get("largest_error") is not None:
        a.update(status="measured", value=best["largest_error"], percent_text=best.get("largest_error_text"),
                 range=_sym_range(v), applies_to="most_exact_formula", evidence_url=safe_url(best.get("record")) or page,
                 method="Measured, not proven: the largest gap from the exact answer over the referee's 400-point test grid.")
    elif best:
        a.update(status="measured", percent_text="within the measurements' uncertainty", range=_sym_range(v),
                 applies_to="most_exact_formula", evidence_url=safe_url(best.get("record")) or page,
                 method="Measured, not proven: judged against measurements, and agrees with them within their "
                        "uncertainty.")
    elif str(ex.get("text") or "").startswith("No exact"):
        a.update(status="measured", evidence_url=page,
                 method="An open question: no exact relation is known. Candidate formulas for it are judged against "
                        "measurements.")
    else:
        closed = bool(ex.get("closed_form_exists"))
        a.update(status=EXACT, value=0, percent_text=EXACT, range=_sym_range(v), applies_to="exact_definition",
                 evidence_url=safe_url(ex.get("code")) or page,
                 method=("The exact definition itself, a closed form" if closed else
                         "The exact definition itself, computed numerically to any precision")
                        + ("; checked by Nullius (units, the same value at 30 and 50 digits, limits, published values)."
                           if chk.get("author") else "."))
    if chk.get("review"):
        a["independent_review"] = chk["review"]
    if kinds.is_kind(v):                                    # a lab's report of a statement: still the engine's level
        a.update(applies_to="statement", kind=v["kind"], level=(v.get("status") or {}).get("level"))
    return a


# ---- a record that is itself an approximation of, or a fit to, another record ------------------------------------------
# The relationship map says so, with one of these edge types; the reverse type is the same edge stated by the entry
# that is approximated. Such a record's own formula is exact as written (it equals its own definition) and is not
# exact for the quantity: its accuracy object says both, and names the entry it approximates.
APPROX_EDGES = ("approximation of", "approximates", "fit to")
APPROX_EDGES_REVERSE = ("approximated by",)
APPROX_WORDS = {"approximation of": "an approximation of", "approximates": "an approximation of", "fit to": "a fit to"}
APPROX_SHORT = {"approximation of": "approximates", "approximates": "approximates", "fit to": "a fit to"}
EXACT_AS_WRITTEN = EXACT
SUPPLEMENT = ROOT / "site" / "approximations.json"


def supplement() -> dict:
    """site/approximations.json: reviewed additions to the map's approximation edges. Each is an edge the map already
    has, of another type, whose note calls one record an expansion, a linearisation, a fit or an empirical counterpart
    of the other, and whose note is true of the record's own definition."""
    return json.loads(SUPPLEMENT.read_text()) if SUPPLEMENT.is_file() else {"edges": [], "not_applied": []}


def approximations(links: list, out: dict) -> dict:
    """{record id: [{"id", "title", "relation", "audits": [], "note", "stated_by", "source"}]}: every record that the
    map says approximates, or is a fit to, another record, with the entries it approximates in the map's order, then
    the reviewed additions of site/approximations.json. note is the map's own note on the edge; stated_by is the
    entry whose record states the edge; source is 'map' or 'supplement'."""
    found = {}
    for l_ in links or []:
        t = l_.get("type")
        if t in APPROX_EDGES:
            src, dst, rel = l_.get("from"), l_.get("to"), t
        elif t in APPROX_EDGES_REVERSE:
            src, dst, rel = l_.get("to"), l_.get("from"), "approximates"
        else:
            continue
        if src in out and dst in out and src != dst:
            rows = found.setdefault(src, [])
            if all(r["id"] != dst for r in rows):
                rows.append({"id": dst, "title": out[dst]["title"], "relation": rel, "audits": [],
                             "note": one_line(l_.get("note") or ""), "stated_by": l_.get("from"), "source": "map"})
    for e in supplement().get("edges") or []:
        src, dst = e.get("from"), e.get("to")
        if src not in out and dst not in out:               # a cut of the library that holds neither: nothing to say
            continue
        edge = [l_ for l_ in links or [] if {l_.get("from"), l_.get("to")} == {src, dst}]
        if src not in out or dst not in out or len(edge) != 1 or one_line(edge[0].get("note") or "") != e.get("note") \
                or edge[0].get("type") in APPROX_EDGES + APPROX_EDGES_REVERSE or not one_line(e.get("relation") or "") \
                or any(r["id"] == dst for r in found.get(src, [])):
            raise SystemExit(f"refused: site/approximations.json names {src!r} and {dst!r}, but the relationship map "
                             "has no single edge between them with that note, word for word (or it already marks "
                             "the approximation itself)")
        found.setdefault(src, []).append({"id": dst, "title": out[dst]["title"], "relation": one_line(e["relation"]),
                                          "audits": [], "note": e["note"], "stated_by": edge[0].get("from"),
                                          "source": "supplement"})
    return found


def _figure(c: dict) -> tuple[str, str]:
    """(the proven ceiling of an audit as it is printed, '<= 1.425%'; its range), both from the audit's own data."""
    r = c["results"][0]
    pe = r["proven_worst_error"]
    return str(pe.get("percent_text") or pe.get("text") or ""), one_line(r.get("range") or "")


def _and(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def own_audits(fid: str, claims: dict) -> list[dict]:
    """The audits of a record's very formula: [{"cid", "figs": [(printed ceiling, range)], "where", "variant"}]. An
    audit says so itself: same_formula_as (its audited formula is the record's), or same_formula_variant (one of its
    stored results is for the record's formula, which differs from the audited one as 'what' says)."""
    out = []
    for cid, c in claims.items():
        f = c["entry"]
        if f.get("same_formula_as") == fid:
            out.append({"cid": cid, "figs": [_figure(c)], "where": f"claims/{cid}", "variant": None})
        sv = f.get("same_formula_variant") or {}
        if sv.get("record") == fid:
            out.append({"cid": cid, "figs": [("<= " + r["proven_upper_bound_pct"], one_line(r["range"]))
                                              for r in sv["results"]],
                        "where": f"claims/{cid}, its stored result {sv['stored_as']}: {one_line(sv['what'])}",
                        "variant": sv})
    return out


def variant_rows(fid: str, o: dict, claims: dict) -> list[dict]:
    """The rows of audits_of_this_formula for a stored result of an audit that is the record's own formula: one row
    for each range the audit proved it on, every number the audit's stored one."""
    c, sv = claims[o["cid"]], o["variant"]
    if c["entry"].get("error_kind") != "relative":
        raise SystemExit(f"refused: the stored result of audit {o['cid']!r} for {fid!r} is not a relative error")
    lf = c["library_formula"]
    against = f" against the exact definition of {lf['title']} ({lf['id']})" if isinstance(lf, dict) else ""
    pe0 = c["results"][0]["proven_worst_error"]
    return [{"claim_id": o["cid"], "name": f"{c['name']}: stored result {sv['stored_as']}", "kind": c["kind"],
             "relation": f"this formula itself ({one_line(sv['what'])}), audited{against}",
             "formula": c["formula"], "citation": c["citation"], "range": one_line(r["range"]),
             "proven_worst_error": {"status": "proven", "value": r["proven_upper_bound"], "unit": UNIT,
                                    "percent_text": "<= " + r["proven_upper_bound_pct"], "error_kind": "relative",
                                    "range": one_line(r["range"]), "bound_kind": "upper bound",
                                    "method": pe0["method"], "evidence_url": pe0["evidence_url"]},
             "error_at_least": r["witness_lower_bound"], "worst_point": r.get("witness_point"),
             "claim_quoted": None, "stored_at": r["stored_at"],
             "json": c["url"], "page": c["page"], "proof_script": c["proof"]["script"]} for r in sv["results"]]


def describe_approximation(v: dict, targets: list, own: list, claims: dict) -> None:
    """Add to a record's accuracy object, in place: approximation_of (the entries it approximates, each with the
    audits of this very formula against that entry), status_note (one sentence that says what 'exact as written'
    leaves unsaid), and a percent_text that names the entry. `own` is own_audits() for the record. Every number and
    range is the audit's own printed figure; every note is the relationship map's own."""
    acc = v["accuracy"]
    exact = acc.get("status") == EXACT
    lead = "Exact as written. This formula" if exact else "This entry's exact definition"

    def parent(cid):
        lf = claims[cid]["library_formula"]
        return lf.get("id") if isinstance(lf, dict) else lf
    targets = [dict(t) for t in targets]
    for o in own:                                            # an audit against another entry names that entry too
        pid = parent(o["cid"])
        if pid and pid != v["id"] and all(t["id"] != pid for t in targets):
            lf = claims[o["cid"]]["library_formula"]
            targets.append({"id": pid, "title": lf["title"] if isinstance(lf, dict) else pid, "relation": "audited against",
                            "audits": [], "note": "", "stated_by": v["id"], "source": "audit"})
    for t in targets:
        t["audits"] = list(dict.fromkeys(o["cid"] for o in own if parent(o["cid"]) == t["id"]))
    elsewhere = [o for o in own if parent(o["cid"]) in (None, v["id"])]    # audited against an exact answer that is no other entry

    def proved(o):                                           # 'at most 1.425% for <range> (claims/<id>)'
        return _and([f"at most {fig[3:]}" + (f" for {rng}" if rng else "") for fig, rng in o["figs"]]) + f" ({o['where']})"

    def line(o, against):                                    # the widest range the audit proved, with its range if several
        fig, rng = o["figs"][-1]
        return f"{fig}" + (f" for {rng}" if len(o["figs"]) > 1 and rng else "") + f" against {against} (proven by audit)"
    notes, lines, plain, short = [], [], {}, {}
    for t in targets:
        words = APPROX_WORDS.get(t["relation"]) if t["source"] == "map" else None
        if t["source"] == "supplement":                      # only what the map's note says, in the note's own words
            said = (f"is linked by the relationship map to {t['title']} ({t['id']}) with the note: "
                    f"{t['note'].rstrip('.')}")
        elif words and t.get("stated_by") not in (None, v["id"]):    # the approximated entry states the edge: its words
            said = (f"is listed by the relationship map as approximating {t['title']} ({t['id']})"
                    + (f", in that entry's words: {t['note'].rstrip('.')}" if t.get("note") else ""))
        elif words:
            said = f"is itself {words} {t['title']} ({t['id']})"
        else:
            said = f"is audited against {t['title']} ({t['id']})"
        mine = [o for o in own if parent(o["cid"]) == t["id"]]
        if mine:
            notes.append(f"{said}; an audit proves its error against that entry is " + _and([proved(o) for o in mine]))
            lines += [line(o, t["title"]) for o in mine]
        elif words and said.startswith("is itself"):         # several entries approximated the same way: one clause
            plain.setdefault(words, []).append(t)
        else:
            notes.append(f"{said} (see formulas/{t['id']}.json)")
        if not mine and t["source"] in ("map", "supplement"):    # the short words of the line: the map's type, or the reviewed relation
            short.setdefault(APPROX_SHORT[t["relation"]] if t["source"] == "map" else t["relation"], []).append(t["title"])
    for words, ts in plain.items():
        notes.append(f"is itself {words} " + _and([f"{t['title']} ({t['id']})" for t in ts]) + ": see "
                     + _and([f"formulas/{t['id']}.json" for t in ts]))
    for o in elsewhere:
        notes.append("is audited against the exact answer named in its audit; the audit proves its error is " + proved(o))
        lines.append(line(o, "the exact answer of its audit"))
    if targets:                                              # as published: the entry, the relation, the audits, the map's note
        acc["approximation_of"] = [{k: t[k] for k in ("id", "title", "relation", "audits", "note")} for t in targets]
    acc["status_note"] = f"{lead} " + "; it ".join(notes) + "."
    if exact:
        # A value of 0 would read as "no error", which is not what an entry that approximates another one is
        # saying: it carries no number, and its text and note say what is known.
        acc["value"] = None
        tail = "; ".join(f"{k} {_and(ts)}" for k, ts in short.items())
        acc["percent_text"] = ("; ".join(lines) + f"; {EXACT}" + (f"; {tail}" if tail else "") if lines
                               else f"{EXACT}; {tail}")


def accuracy_line(v: dict) -> str:
    """A record's accuracy in a few words, as a list row or an index shows it: the printed line of its accuracy
    object, with the page's sign for 'at most'."""
    return str((v.get("accuracy") or {}).get("percent_text") or "").replace("<= ", "≤ ")


# ---- audited claims (published-claims.json), per claim and per parent formula ------------------------------------------

RELATION_DEFAULT = "an everyday formula for this quantity, audited against this entry's exact definition"
_AUDITS = None


def audits() -> dict:
    """Every audited published claim, in a shape an agent can cite with one small fetch, and the same claims grouped
    by the library formula they belong to. {"claims": {claim id: record}, "by_formula": {formula id: [entries]},
    "about": ..., "method": ...}. Everything comes from published-claims.json: each entry carries its own title,
    range, quoted claim, label and printed bounds (stoodfast.check_audits refuses one that does not)."""
    global _AUDITS
    if _AUDITS is not None:
        return _AUDITS
    data = stoodfast.audit_data()
    meth = data.get("method") or {}
    prover0 = one_line(meth.get("prover") or "Arb ball arithmetic")
    areas = data.get("areas") or {}
    claims, by_formula = {}, {}
    for f in data.get("formulas", []):
        if not isinstance(f, dict):
            continue
        cid = check_id(f.get("id"), "audited claim id", "site/published-claims.json")
        own = stoodfast.generated(f)                     # shown from its own fields: nothing of it is typed in the code
        batch = (data.get("batches") or {}).get(str(f.get("batch")))
        prover = one_line(((batch or {}).get("method") or {}).get("prover") or prover0)
        _, proof_url, results_url = stoodfast.audit_proof(data, f)
        kind = "certified constant" if f.get("kind") == "certified constant" else "proven error bound"
        results = []
        if own:
            absolute = f["error_kind"] == "absolute"
            up = stoodfast.bound_text(f, "proven_upper_bound")
            rng = one_line(f["range_text"])
            results.append({
                "name": one_line(f["title"]), "field": one_line(areas.get(f["area"], f["area"])), "range": rng,
                "proven_worst_error": {
                    "status": "proven", "value": f["proven_upper_bound"], "unit": ABSOLUTE if absolute else UNIT,
                    "percent_text": None if absolute else "<= " + up,
                    **({"text": "<= " + up + " (absolute error)"} if absolute else {}),
                    "error_kind": f["error_kind"], "range": rng, "bound_kind": "upper bound",
                    "method": f"Proven: the error never exceeds this anywhere in the range ({prover}).",
                    "evidence_url": proof_url},
                "error_at_least": f["witness_lower_bound"],
                "error_at_least_text": stoodfast.bound_text(f, "witness_lower_bound"),
                "worst_point": f.get("witness_point"),
                "claim_quoted": one_line(f["claim_text"]), "verdict": one_line(f["category"])})
        if not results and kind == "certified constant":
            results.append({"name": one_line(f.get("title")) or _cap(f.get("formula"), 90),
                            "certified_value": f.get("enclosure"),
                            "printed_values": f.get("printed_values"), "verdict": one_line(f.get("verdict")),
                            "proven_worst_error": {      # no error is bounded: a null value, and so no unit
                                "status": "proven", "value": None, "percent_text": None, "range": None,
                                "method": f"A certified constant: its value is enclosed by proof ({prover}); "
                                          "certified_value gives the enclosure.",
                                "evidence_url": proof_url}})
        parent = stoodfast.audit_parent(f)
        rec = {"id": cid, "kind": kind, "name": results[0]["name"] if results else _cap(f.get("formula"), 90),
               "url": f"{BASE}claims/{cid}.json", "page": f"{BASE}claims/{cid}.html",
               "formula": f.get("formula"), "exact_reference": f.get("exact"), "citation": f.get("citation"),
               "accuracy": results[0]["proven_worst_error"] if results else None,
               "results": results, "claims_quoted": f.get("claims") or [], "verdicts": f.get("verdicts") or [],
               "verdict": f.get("verdict"), "original_wording": f.get("original_wording"),
               "proof": {"script": proof_url, "prover": prover,
                         "all_proofs": stoodfast.PROOFS},
               "library_formula": parent,          # filled in by enrich(), once the library is known
               "relation": (one_line(f.get("library_relation")) or RELATION_DEFAULT) if parent else None,
               "entry": f, "full_file": f"{BASE}published-claims.json",
               "license": DATA_LICENCE["spdx"], "license_url": DATA_LICENCE["url"],
               "attribution": DATA_LICENCE["attribution"]}
        if own:                                          # its label, its error kind, who checked its sources, the evidence
            rec.update(label=one_line(f["category"]), label_rule=f"{BASE}claims/index.json", error_kind=f["error_kind"])
            if f.get("source_check"):
                rec["source_check"] = {"status": f["source_check"], "class": f.get("source_check_class")}
            if f.get("batch") is not None:
                rec["batch"] = str(f["batch"])
            rec["proof"]["results"] = results_url
        claims[cid] = rec
        if parent:
            by_formula.setdefault(parent, []).append(cid)
    _AUDITS = {"claims": claims, "by_formula": by_formula, "about": one_line(data.get("_about")), "method": meth,
               "label_rule": data.get("label_rule"), "batches": data.get("batches") or {}}
    return _AUDITS


def audited_for(fid: str) -> list[dict]:
    """The audited everyday formulas of one library formula: one entry per audited result, each with its proven worst
    error, the claim quoted for it and the verdict, and links to the claim's own small JSON file and page."""
    return audit_rows(audits()["by_formula"].get(fid, []))


def audit_rows(cids: list, relation: dict | None = None) -> list[dict]:
    """One row for each result of the audits named; `relation` gives a row's relation in other words than the audit's."""
    a = audits()
    out = []
    for cid in cids:
        c = a["claims"][cid]
        for r in c["results"]:
            out.append({"claim_id": cid, "name": r["name"], "kind": c["kind"],
                        "relation": (relation or {}).get(cid) or c["relation"],
                        "formula": c["formula"], "citation": c["citation"], "range": r.get("range"),
                        "proven_worst_error": r["proven_worst_error"],
                        **({"error_at_least": r["error_at_least"]} if r.get("error_at_least") is not None else {}),
                        **({"worst_point": r["worst_point"]} if r.get("worst_point") else {}),
                        **({"certified_value": r["certified_value"]} if r.get("certified_value") else {}),
                        "claim_quoted": r.get("claim_quoted") or None, "verdict": r.get("verdict"),
                        "json": c["url"], "page": c["page"], "proof_script": c["proof"]["script"]})
    return out


def shown_error(pe: dict) -> str:
    """A proven worst error as a page shows it: '≤ 0.5313%' for a relative error, '≤ 1.334e-7 (absolute error)' for an
    absolute one, '' where there is none (a certified constant)."""
    return str(pe.get("percent_text") or pe.get("text") or "").replace("<= ", "≤ ")


def audited_box(v: dict) -> str:
    """The box on a formula page that lists the audited everyday formulas for it."""
    rows = v.get("audited_everyday_formulas") or []
    if not rows:
        return ""
    body = ""
    for r in rows:
        pe = r["proven_worst_error"]
        shown = E(shown_error(pe)) if shown_error(pe) else "certified value"
        cid = E(r["claim_id"])
        body += (f'<tr><td data-label="Formula"><a href="../claims/{cid}.html"><b>{E(r["name"])}</b></a>'
                 + (f'<br><span class="plain">{E(r["range"])}</span>' if r.get("range") else "") + '</td>'
                 f'<td data-label="Proven worst error"><b>{shown}</b></td>'
                 f'<td data-label="Claim quoted for it">{E(r.get("claim_quoted") or "")}</td>'
                 f'<td data-label="Verdict">{E(r.get("verdict") or "")}</td></tr>')
    return ('<div class="box" id="audited"><h2>Audited everyday formulas</h2><p>Published formulas for this quantity '
            'whose quoted accuracy Stoodfast has audited by proof. Each worst error is proven over the range shown, '
            'not sampled.</p><table class="r stack"><thead><tr class="hd"><th>Formula</th><th>Proven worst error</th>'
            f'<th>Claim quoted for it</th><th>Verdict</th></tr></thead><tbody>{body}</tbody></table>'
            '<p class="note">Each audit as data: '
            + " &middot; ".join(f'<a href="../claims/{E(c)}.json">claims/{E(c)}.json</a>'
                                for c in dict.fromkeys(r["claim_id"] for r in rows))
            + '. Every audit: <a href="../findings/#proven-in-use">the audited everyday formulas</a>.</p></div>')


def approximation_box(v: dict) -> str:
    """The box near the top of the page of a record that is itself an approximation of another entry, or whose own
    formula has been audited: its accuracy line (never a bare 'exact'), the sentence that says what 'exact' means
    here, and links to the entry it approximates and to the audit."""
    acc = v.get("accuracy") or {}
    if not acc.get("status_note"):
        return ""
    links = [f'<a href="{E(t["id"])}.html">{E(t["title"])}</a>' for t in acc.get("approximation_of") or []]
    audits_ = list(dict.fromkeys(r["claim_id"] for r in v.get("audits_of_this_formula") or []))
    return ('<div class="box" id="approximates"><h2>How exact this formula is</h2>'
            f'<p class="approx-line"><b>{E(library.cap(accuracy_line(v)))}</b></p><p>{E(acc["status_note"])}</p>'
            + (f'<p class="note">The entry it approximates: {" &middot; ".join(links)}.</p>' if links else "")
            + ('<p class="note">The audit: ' + " &middot; ".join(
                f'<a href="../claims/{E(c)}.html">claims/{E(c)}</a>' for c in audits_) + '.</p>' if audits_ else "")
            + '</div>')


def own_audits_box(v: dict) -> str:
    """The box on a formula page that lists the audits of this very formula (not of other formulas for the quantity)."""
    rows = v.get("audits_of_this_formula") or []
    if not rows:
        return ""
    body = ""
    for r in rows:
        cid = E(r["claim_id"])
        body += (f'<tr><td data-label="Audit"><a href="../claims/{cid}.html"><b>{E(r["name"])}</b></a>'
                 + (f'<br><span class="plain">{E(r["range"])}</span>' if r.get("range") else "") + '</td>'
                 f'<td data-label="Proven worst error"><b>{E(shown_error(r["proven_worst_error"]))}</b></td>'
                 f'<td data-label="Audited against">{E(library.cap(r.get("relation") or ""))}</td>'
                 f'<td data-label="Claim quoted for it">{E(r.get("claim_quoted") or "")}</td>'
                 f'<td data-label="Verdict">{E(r.get("verdict") or "")}</td></tr>')
    return ('<div class="box" id="audits-of-this-formula"><h2>Audits of this formula</h2><p>This very formula, audited '
            'by proof against an exact answer. The worst error is proven over the range shown, not sampled.</p>'
            '<table class="r stack"><thead><tr class="hd"><th>Audit</th><th>Proven worst error</th><th>Audited against'
            f'</th><th>Claim quoted for it</th><th>Verdict</th></tr></thead><tbody>{body}</tbody></table>'
            '<p class="note">As data: '
            + " &middot; ".join(f'<a href="../claims/{E(c)}.json">claims/{E(c)}.json</a>'
                                for c in dict.fromkeys(r["claim_id"] for r in rows)) + '.</p></div>')


# ---- standard vocabularies: units (UCUM, QUDT), constants (CODATA, Wikidata), functions (DLMF) -----------------------------

_BASE_UNITS = ("kg", "m", "s", "A", "K", "mol", "cd", "rad", "sr")


def _unit_powers(unit: str) -> dict | None:
    """{'kg': 1, 'm': 2, 's': -3} for 'kg*m**2/s**3'; None for anything this does not fully understand (an unknown
    unit name, a power that is not a number). Powers are exact fractions."""
    try:
        tree = ast.parse(str(unit).strip(), mode="eval").body
    except (SyntaxError, ValueError):
        return None

    def num(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return Fraction(str(n.value))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            x = num(n.operand)
            return None if x is None else -x
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            a, b = num(n.left), num(n.right)
            return None if a is None or not b else a / b
        return None

    def go(n):
        if isinstance(n, ast.Name):
            return {n.id: Fraction(1)} if n.id in _BASE_UNITS else None
        if isinstance(n, ast.Constant):
            return {} if n.value == 1 else None
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Mult, ast.Div)):
            a, b = go(n.left), go(n.right)
            if a is None or b is None:
                return None
            sign = 1 if isinstance(n.op, ast.Mult) else -1
            out = dict(a)
            for k, p in b.items():
                out[k] = out.get(k, 0) + sign * p
            return out
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Pow):
            a, p = go(n.left), num(n.right)
            return None if a is None or p is None else {k: x * p for k, x in a.items()}
        return None

    powers = go(tree)
    return None if powers is None else {k: p for k, p in powers.items() if p != 0}


def ucum(unit: str) -> str | None:
    """The UCUM code of an SI base-unit expression as the specs write it, computed, in a fixed order of base units:
    'kg*m**2/(s**3*A*K)' -> 'kg.m2.s-3.A-1.K-1', '1' -> '1'. None when the expression has a fractional power or a
    unit this does not know: no code is better than a wrong one."""
    powers = _unit_powers(unit)
    if powers is None or any(p.denominator != 1 for p in powers.values()):
        return None
    bits = [k + ("" if powers[k] == 1 else str(int(powers[k]))) for k in _BASE_UNITS if k in powers]
    return ".".join(bits) or "1"


# QUDT units, each confirmed to exist at http://qudt.org/vocab/unit/<code> (QUDT 3.5.4, checked 14 December 2026).
# Keyed by the computed UCUM code of the SI base-unit expression. "same" means the QUDT unit is that very expression;
# "equal" means it is the SI named unit equal to it (a joule is a kg·m²/s²), which says nothing about which quantity
# is meant (energy or torque). The third value is the UCUM code QUDT gives for its unit.
QUDT_UNITS = {
    "1": ("UNITLESS", "same", None), "m": ("M", "same", "m"), "kg": ("KiloGM", "same", "kg"), "s": ("SEC", "same", "s"),
    "K": ("K", "same", "K"), "A": ("A", "same", "A"), "mol": ("MOL", "same", "mol"),
    "m.s-1": ("M-PER-SEC", "same", "m.s-1"), "m.s-2": ("M-PER-SEC2", "same", "m.s-2"),
    "s-1": ("PER-SEC", "same", "s-1"), "m-1": ("PER-M", "same", "m-1"), "K-1": ("PER-K", "same", "K-1"),
    "mol-1": ("PER-MOL", "same", "mol-1"), "m2": ("M2", "same", "m2"), "m3": ("M3", "same", "m3"),
    "m-2": ("PER-M2", "same", "m-2"), "m-3": ("PER-M3", "same", "m-3"),
    "kg.m-3": ("KiloGM-PER-M3", "same", "kg.m-3"), "kg.m-2": ("KiloGM-PER-M2", "same", "kg.m-2"),
    "kg.mol-1": ("KiloGM-PER-MOL", "same", "kg.mol-1"), "kg.s-1": ("KiloGM-PER-SEC", "same", "kg.s-1"),
    "m2.s-1": ("M2-PER-SEC", "same", "m2.s-1"), "m3.s-1": ("M3-PER-SEC", "same", "m3.s-1"),
    "m3.mol-1": ("M3-PER-MOL", "same", "m3.mol-1"), "m-3.mol": ("MOL-PER-M3", "same", "mol.m-3"),
    "m-1.A": ("A-PER-M", "same", "A.m-1"), "m-2.A": ("A-PER-M2", "same", "A.m-2"),
    "m2.s-2": ("M2-PER-SEC2", "same", "m2.s-2"), "kg.m-1.s-1": ("KiloGM-PER-M-SEC", "same", "kg.m-1.s-1"),
    "kg.m-1.s-2": ("PA", "equal", "Pa"), "kg.m2.s-2": ("J", "equal", "J"), "kg.m2.s-3": ("W", "equal", "W"),
    "kg.m.s-2": ("N", "equal", "N"), "kg.m2.s-3.A-1": ("V", "equal", "V"), "kg.m2.s-3.A-2": ("OHM", "equal", "Ohm"),
    "s.A": ("C", "equal", "C"), "kg.s-2.A-1": ("T", "equal", "T"), "kg.m2.s-2.A-1": ("WB", "equal", "Wb"),
    "kg.m2.s-2.A-2": ("H", "equal", "H"), "kg-1.m-2.s4.A2": ("FARAD", "equal", "F"),
    "kg-1.m-2.s3.A2": ("S", "equal", "S"), "kg.s-2": ("N-PER-M", "equal", "N.m-1"),
    "kg.m2.s-3.A-1.K-1": ("V-PER-K", "equal", "V.K-1"), "kg.m.s-3.A-1": ("V-PER-M", "equal", "V.m-1"),
    "kg.m2.s-2.K-1": ("J-PER-K", "equal", "J.K-1"), "kg.m2.s-2.mol-1": ("J-PER-MOL", "equal", "J.mol-1"),
    "kg.m2.s-2.K-1.mol-1": ("J-PER-MOL-K", "equal", "J.mol-1.K-1"),
    "m2.s-2.K-1": ("J-PER-KiloGM-K", "equal", "J.kg-1.K-1"), "kg.m.s-3.K-1": ("W-PER-M-K", "equal", "W.m-1.K-1"),
    "kg.s-3.K-1": ("W-PER-M2-K", "equal", "W.m-2.K-1"), "kg.s-3": ("W-PER-M2", "equal", "W.m-2"),
    "kg.s-3.K-4": ("W-PER-M2-K4", "equal", "W.m-2.K-4"), "kg.m2.s-3.K-1": ("W-PER-K", "equal", "W.K-1"),
    "kg-1.m-3.s3.A2": ("S-PER-M", "equal", "S.m-1"), "kg.m3.s-3.A-2": ("OHM-M", "equal", "Ohm.m"),
    "kg.m.s-2.A-2": ("H-PER-M", "equal", "H.m-1"), "kg-1.m-3.s4.A2": ("FARAD-PER-M", "equal", "F.m-1"),
    "m-2.s.A": ("C-PER-M2", "equal", "C.m-2"), "m-3.s.A": ("C-PER-M3", "equal", "C.m-3"),
    "s.A.mol-1": ("C-PER-MOL", "equal", "C.mol-1"), "kg-1.s2.A": ("M2-PER-V-SEC", "equal", "m2.V-1.s-1"),
    "kg.m2.s-1": ("J-SEC", "equal", "J.s"), "kg2.m4.s-6.A-2.K-2": ("V2-PER-K2", "equal", "V2.K-2"),
}

# Constants by the names the specs use: (CODATA name as NIST prints it, NIST value-page key, Wikidata QID, English
# Wikipedia title from that Wikidata item). Every QID was read back from Wikidata and every NIST page fetched on
# 14 December 2026; a constant that is not here has no identifier on Stoodfast, rather than a guessed one.
CONSTANTS = {
    "k_B": ("Boltzmann constant", "k", "Q5962", "Boltzmann constant"),
    "e": ("elementary charge", "e", "Q2101", "Elementary charge"),
    "h": ("Planck constant", "h", "Q122894", "Planck constant"),
    "hbar": ("reduced Planck constant", "hbar", "Q2115969", None),
    "c": ("speed of light in vacuum", "c", "Q2111", "Speed of light"),
    "N_A": ("Avogadro constant", "na", "Q6203", "Avogadro constant"),
    "R": ("molar gas constant", "r", "Q182333", "Gas constant"),
    "mu0": ("vacuum magnetic permeability", "mu0", "Q1515261", "Vacuum permeability"),
    "eps0": ("vacuum electric permittivity", "ep0", "Q6158", "Vacuum permittivity"),
    "G": ("Newtonian constant of gravitation", "bg", "Q18373", "Gravitational constant"),
    "m_e": ("electron mass", "me", "Q3814108", "Electron mass"),
    "m_p": ("proton mass", "mp", "Q97275155", None),
    "m_n": ("neutron mass", "mn", "Q98000454", None),
    "m_u": ("atomic mass constant", "u", "Q4817337", "Atomic mass constant"),
    "F": ("Faraday constant", "f", "Q192819", "Faraday constant"),
    "sigma_SB": ("Stefan-Boltzmann constant", "sigma", "Q51374", "Stefan–Boltzmann constant"),
    "g_n": ("standard acceleration of gravity", "gn", "Q13400897", "Standard gravity"),
    "a_0": ("Bohr radius", "bohrrada0", "Q652571", "Bohr radius"),
    "mu_B": ("Bohr magneton", "mub", "Q737120", "Bohr magneton"),
    "mu_N": ("nuclear magneton", "mun", "Q1166093", "Nuclear magneton"),
    "R_inf": ("Rydberg constant", "ryd", "Q658065", "Rydberg constant"),
    "pi": ("pi", None, "Q167", "Pi"),
    "euler_gamma": ("Euler's constant", None, "Q273023", "Euler's constant"),
    "zeta3": ("Apéry's constant", None, "Q622682", "Apéry's constant"),
}
CONSTANT_SAME = {"mu_0": "mu0", "epsilon0": "eps0", "epsilon_0": "eps0", "g_0": "g_n", "g0": "g_n", "a0": "a_0",
                 "R_infty": "R_inf"}

# Functions by the names the pure forms use -> the chapter or section of the NIST Digital Library of Mathematical
# Functions that defines them. Chapter and section numbers only (stable addresses), no equation numbers.
DLMF = {
    **{k: ("4", "Elementary Functions") for k in ("exp", "log", "sin", "cos", "tan", "asin", "acos", "atan", "sinh",
                                                  "cosh", "tanh", "asinh", "acosh", "atanh")},
    "lambertw": ("4.13", "Lambert W-Function"), "gamma": ("5", "Gamma Function"), "loggamma": ("5", "Gamma Function"),
    "erf": ("7", "Error Functions, Dawson's and Fresnel Integrals"),
    "erfc": ("7", "Error Functions, Dawson's and Fresnel Integrals"),
    **{k: ("10", "Bessel Functions") for k in ("besselj", "bessely", "besseli", "besselk")},
    "zeta": ("25", "Zeta and Related Functions"), "polylog": ("25.12", "Polylogarithms"),
    "fermi": ("25.12", "Polylogarithms (Fermi-Dirac integrals are in part iii; DLMF's F_s carries a 1/Gamma(s+1) "
                       "factor that this library's fermi(j, eta) does not)"),
}


def unit_vocab(unit) -> dict:
    """One unit as the specs write it, with its standard codes where they are certain."""
    raw = str(unit or "1").replace(" ", "") or "1"
    code = ucum(raw)
    out = {"si": raw, "ucum": code}
    named = library.DERIVED_UNITS.get(raw)
    if named:
        out["si_named"] = named
    q = QUDT_UNITS.get(code) if code else None
    if q:
        out["qudt_unit"] = f"http://qudt.org/vocab/unit/{q[0]}"
        out["qudt_match"] = q[1]
        if q[2]:
            out["qudt_ucum"] = q[2]
    return out


def constant_vocab(name: str, value=None) -> dict | None:
    row = CONSTANTS.get(CONSTANT_SAME.get(name, name))
    if not row:
        return None
    codata, nist, qid, wiki = row
    out = {"name": codata}
    if value is not None:
        out["value_used"] = str(value)
    if nist:
        out["codata_name"] = codata
        out["nist"] = f"https://physics.nist.gov/cgi-bin/cuu/Value?{nist}"
    out["wikidata"] = f"http://www.wikidata.org/entity/{qid}"
    if wiki:
        out["wikipedia"] = "https://en.wikipedia.org/wiki/" + quote(wiki.replace(" ", "_"))
    return out


def function_vocab(name: str) -> dict | None:
    row = DLMF.get(name)
    return {"dlmf": f"https://dlmf.nist.gov/{row[0]}", "dlmf_title": row[1]} if row else None


def symbols_of(v: dict, spec: dict | None) -> list[dict]:
    """The output, inputs and constants of one formula, from its spec, or from its pure form for the few entries that
    have no spec: [{"symbol", "role", "meaning", "unit"}]."""
    pd = pure_main(v)
    rows, seen = [], set()

    def add(sym, role, meaning, unit):
        if isinstance(sym, str) and sym and sym not in seen:
            seen.add(sym)
            rows.append({"symbol": sym, "role": role, "meaning": one_line(meaning),
                         "unit": str(unit or ("" if role == "constant" else "1"))})

    t = (spec or {}).get("target") or v.get("target") or v.get("_target") or {}
    if isinstance(t, dict):
        add(t.get("name"), "output", t.get("meaning") or v.get("computes"), t.get("unit"))
    inputs = (spec or {}).get("inputs")
    if kinds.is_kind(v) and v["kind"] == "distribution":    # a distribution has parameters and a variate, not inputs
        var = (spec or {}).get("variate") or {}
        if isinstance(var, dict):
            add(var.get("name"), "variate", var.get("meaning"), var.get("unit"))
        for i in (spec or {}).get("parameters") or []:
            if isinstance(i, dict):
                add(i.get("name"), "parameter", i.get("meaning"), i.get("unit"))
    elif isinstance(inputs, list):
        for i in inputs:
            if isinstance(i, dict):
                add(i.get("name"), "input", i.get("meaning"), i.get("unit"))
    else:
        for k, s in (pd.get("symbols") or {}).items():
            if isinstance(s, dict):
                add(k, "input", s.get("meaning"), s.get("unit"))
    consts = (spec or {}).get("constants")
    for k in (consts if isinstance(consts, list) else pd.get("constants") or []):
        if isinstance(k, str):
            add(k, "constant", library.CONSTANT_NAMES.get(k) and _plain(library.CONSTANT_NAMES[k]), "")
    return rows


def vocabulary(v: dict, spec: dict | None) -> dict:
    pd = pure_main(v)
    values = (spec or {}).get("constant_values") or {}
    syms, consts = {}, {}
    for r in symbols_of(v, spec):
        if r["role"] == "constant":
            c = constant_vocab(r["symbol"], values.get(r["symbol"]))
            if c:
                consts[r["symbol"]] = c
        else:
            u = unit_vocab(r["unit"])
            syms[r["symbol"]] = {"role": r["role"], "unit": u["si"], "ucum": u["ucum"],
                                 **({"qudt_unit": u["qudt_unit"]} if u.get("qudt_unit") else {})}
    funcs = {k: f for k in (pd.get("functions") or {}) for f in [function_vocab(k)] if f}
    return {"symbols": syms, "constants": consts, "functions": funcs,
            "coverage": f"{BASE}vocab.json"}


# ---- identifiers, citation ---------------------------------------------------------------------------------------------

def record_version(v: dict) -> str:
    """A short hash of what the record says: it changes when the record changes, and only then."""
    core = {k: v.get(k) for k in ("id", "title", "computes", "exact_definition", "most_exact_formula",
                                  "proven_error_bound", "provenance", "lineage", "published_values")}
    core["pure"] = ((v.get("pure") or {}).get("exact_definition") or {}).get("fingerprint")
    tv = {k: f["test_values"] for k, f in (v.get("pure") or {}).items() if isinstance(f, dict) and f.get("test_values")}
    if tv:                                                  # new test values are a new version: a copy checked against them says which
        core["test_values"] = tv
    if kinds.is_kind(v):                                    # a statement: what it says and how far it is established
        core.update(kind=v["kind"], statement=v.get("statement"), status=v.get("status"),
                    pure=pure_main(v).get("fingerprint"))
    return hashlib.sha256(json.dumps(core, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]


_BIB = {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
        **{ch: "\\" + ch for ch in "&%$#_{}"}}


def _bib(text) -> str:
    """Text made safe inside a BibTeX field: every character BibTeX or TeX reads as a command is escaped."""
    return "".join(_BIB.get(ch, ch) for ch in str(text or ""))


def citation(v: dict) -> dict:
    fid, title = v["id"], one_line(v["title"])
    page = f"{BASE}formulas/{fid}.html"
    date = v.get("date_modified") or data_date() or ""
    year = date[:4]
    version = (v.get("identifier") or {}).get("record_version") or record_version(v)
    text = (f"{AUTHOR['name']}. \"{title}.\" Stoodfast formula library, formula {fid}, record version {version}"
            + (f", {date}" if date else "") + f". {page}")
    bibtex = ("@misc{stoodfast_" + fid.replace("-", "_") + ",\n"
              f"  author       = {{{AUTHOR['family']}, {AUTHOR['given']}}},\n"
              f"  title        = {{{{{_bib(title)}}}}},\n"
              "  howpublished = {Stoodfast formula library},\n"
              + (f"  year         = {{{year}}},\n" if year else "")
              + f"  url          = {{{page}}},\n"
              f"  note         = {{Formula id {fid}; record version {version}; data licensed CC BY 4.0}}\n"
              "}\n")
    parts = [int(x) for x in date.split("-")] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else None
    csl = {"id": f"stoodfast-{fid}", "type": "webpage", "title": title,
           "container-title": "Stoodfast formula library", "publisher": "Stoodfast",
           "author": [{"family": AUTHOR["family"], "given": AUTHOR["given"]}], "URL": page,
           **({"issued": {"date-parts": [parts]}} if parts else {}),
           "version": version, "note": f"Formula id {fid}; data licensed CC BY 4.0"}
    return {"text": text, "bibtex": bibtex, "csl": csl}


def cite_box(v: dict) -> str:
    c = citation(v)
    fid = E(v["id"])
    ident = v.get("identifier") or {}
    return ('<div class="box" id="cite"><h2>Cite this</h2>'
            f'<p>{E(c["text"])}</p>'
            + stoodfast.code_block(c["bibtex"].rstrip("\n"), "Copy BibTeX citation", "BibTeX", wrap=True)
            + f'<p class="note">Also as files: <a href="{fid}.bib">{fid}.bib</a> &middot; '
              f'<a href="{fid}.csl.json">{fid}.csl.json</a>. This address is permanent: the id <code>{fid}</code> '
              f'never changes. Record version <code>{E(ident.get("record_version") or "")}</code> changes whenever the '
              'record does. Data licence: <a rel="license" href="' + DATA_LICENCE["url"] + '">CC BY 4.0</a>, credit '
              f'&ldquo;{E(DATA_LICENCE["attribution"])}&rdquo;.</p></div>')


# ---- page titles and descriptions ----------------------------------------------------------------------------------

def page_title(lib: dict, v: dict) -> str:
    if v.get("_page_title"):
        return v["_page_title"]
    field = (lib.get("fields") or {}).get(v["fields"][0], v["fields"][0]) if v.get("fields") else ""
    return f'{v["title"]} ({field}) - Stoodfast' if field else f'{v["title"]} - Stoodfast'


def accuracy_phrase(a: dict) -> str:
    s = a.get("status")
    if s == "proven":
        return f"Proven worst error {a['percent_text'].replace('<= ', '≤ ')}."
    if s == "measured" and a.get("value") is not None:
        return f"Largest error {a['percent_text']}, measured."
    if s == "measured" and a.get("percent_text"):
        return "Agrees with the measurements within their uncertainty."
    if s == EXACT and a.get("status_note"):                  # an approximation of another entry: it names the entry
        return library.cap(str(a.get("percent_text") or "").replace("<= ", "≤ ")) + "."
    if s == EXACT:
        return "Exact as written."
    if s == REPORTED:
        return "Reported by a lab, not independently confirmed."
    if s == library.MACHINE_CHECKED:
        return "Machine-checked by Stoodfast, awaiting outside review."
    if s in (kinds.PROVEN_IDENTITY, kinds.PROVEN_INEQUALITY):
        return "Proven by Nullius."
    if s == kinds.PROVEN_IN_PART:
        return "Proven in part, checked beyond."
    if s == kinds.CHECKED:
        return library.cap(a.get("text") or "checked") + "." if "not a proof" in str(a.get("text")) else \
            "Checked, not a proof."
    return ""


def page_description(lib: dict, v: dict) -> str:
    """What the formula computes, its field, its symbols and how accurate it is, in one search-result line."""
    fields = ", ".join((lib.get("fields") or {}).get(f, f) for f in v.get("fields") or [])
    if kinds.is_kind(v):
        acc = accuracy_phrase(v.get("accuracy") or accuracy(v))
        return _cap(f"{library.cap(one_line(v['computes']))}. {kinds.LABEL[v['kind']]}. Field: {fields}. {acc} "
                    "Statement, domain, sources and test values on Stoodfast.", 320)
    t = v.get("_target") or v.get("target") or {}
    pd = (v.get("pure") or {}).get("exact_definition") or {}
    args = ", ".join(list(pd.get("symbols") or {})[:6])
    sym = f" Symbols: {t['name']}" + (f"({args})" if args else "") + "." if t.get("name") else ""
    acc = accuracy_phrase(v.get("accuracy") or accuracy(v))
    return _cap(f"{library.cap(one_line(v['computes']))}. Field: {fields}.{sym} {acc} Exact definition"
                + (", sources and test values" if pd.get("test_values") else " and sources") + " on Stoodfast.", 320)


# ---- enrich: called by library.build before the pages are written -------------------------------------------------------

_SPECS = None


def specs() -> dict:
    global _SPECS
    if _SPECS is None:
        _SPECS = {}
        for p in spec_files(ROOT):
            d = library._load(p)
            if isinstance(d, dict) and isinstance(d.get("id"), str):
                d["_path"] = p.relative_to(ROOT).as_posix()
                _SPECS[d["id"]] = d
    return _SPECS


def date_modified(v: dict, spec: dict | None, dates: dict) -> str | None:
    fid = v["id"]
    seen = [dates.get(p) for p in ((spec or {}).get("_path"), f"library/pure/{fid}.json",
                                   f"library/certified/{fid}.json") if p]
    best = v.get("most_exact_formula") or {}
    for d in (best.get("judged"), (v.get("proven_error_bound") or {}).get("certified")):
        if isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d[:10]):
            seen.append(d[:10])
    seen = [d for d in seen if d]
    return max(seen) if seen else None


def enrich(lib: dict, out: dict) -> None:
    """Add to every formula entry, in place, what a page, a JSON record and an agent need to trust and cite it."""
    sp, dates, a = specs(), file_dates(), audits()
    approx = approximations(lib.get("links"), out)
    for cid, c in a["claims"].items():                       # an audit whose formula, or a stored result, is a library record's
        for rid in (c["entry"].get("same_formula_as"), (c["entry"].get("same_formula_variant") or {}).get("record")):
            if rid and (rid not in out or not _figure(c)[0]):
                raise SystemExit(f"refused: audited claim {cid!r} says its formula is the library formula {rid!r}, "
                                 "which is not in the library, or the audit bounds no error")
    for cid, c in a["claims"].items():                       # an audit may name only a formula the library holds
        parent = c["library_formula"] if isinstance(c["library_formula"], str) else (c["library_formula"] or {}).get("id")
        if parent and parent in out:
            c["library_formula"] = {"id": parent, "title": out[parent]["title"],
                                    "page": f"{BASE}formulas/{parent}.html", "json": f"{BASE}formulas/{parent}.json"}
        elif parent:
            raise SystemExit(f"refused: audited claim {cid!r} names the library formula {parent!r}, which is not in "
                             "the library (its entry's library_formula)")
    seen = {}
    for fid, v in out.items():                               # a page title names one formula: two never share one
        v.pop("_page_title", None)
        seen.setdefault(page_title(lib, v), []).append(fid)
    for title, fids in seen.items():
        for fid in fids[1:] if len(fids) > 1 else []:
            out[fid]["_page_title"] = title[:-len(" - Stoodfast")] + f" [{fid}] - Stoodfast"
    for fid, v in out.items():
        spec = sp.get(fid)
        v["accuracy"] = accuracy(v)
        rows = audited_for(fid)
        if rows:
            v["audited_everyday_formulas"] = rows
            use = v.get("formula_in_use")
            if isinstance(use, dict) and use.get("note") == "not yet judged":
                use["note"] = "audited by proof: see audited_everyday_formulas"
        own = own_audits(fid, a["claims"])
        if own:                                              # audits of this very formula, under their own key
            def against(cid):
                lf = a["claims"][cid]["library_formula"]
                return (f"this formula itself, audited against the exact definition of {lf['title']} ({lf['id']})"
                        if isinstance(lf, dict) and lf["id"] != fid else None)
            rows_own = []
            link_ = {"id": fid, "title": v["title"], "page": f"{BASE}formulas/{fid}.html",
                     "json": f"{BASE}formulas/{fid}.json"}
            for o in own:
                if o["variant"]:                             # a stored result of the audit, not its headline formula
                    rows_own += variant_rows(fid, o, a["claims"])
                    a["claims"][o["cid"]]["variant_formula_record"] = {**link_, "stored_as": o["variant"]["stored_as"],
                                                                       "what": one_line(o["variant"]["what"])}
                else:
                    rows_own += audit_rows([o["cid"]], {o["cid"]: against(o["cid"])})
                    a["claims"][o["cid"]]["audited_formula_record"] = link_
            v["audits_of_this_formula"] = rows_own
            use = v.get("formula_in_use")
            if isinstance(use, dict) and use.get("note") == "not yet judged":
                use["note"] = "audited by proof: see audits_of_this_formula"
        if fid in approx or own:
            describe_approximation(v, approx.get(fid, []), own, a["claims"])
        if spec and isinstance(spec.get("sources"), list):
            v["sources"] = [s for s in spec["sources"] if isinstance(s, str)]
        dm = date_modified(v, spec, dates)
        if dm:
            v["date_modified"] = dm
        pure_fp = pure_main(v).get("fingerprint")
        v["identifier"] = {"id": fid, "permanent_url": f"{BASE}formulas/{fid}.html", "json": f"{BASE}formulas/{fid}.json",
                           "fingerprint": pure_fp,
                           "most_exact_formula_fingerprint": (v.get("most_exact_formula") or {}).get("fingerprint"),
                           "record_version": record_version(v), "policy": f"{BASE}agents/#permanent"}
        if kinds.is_kind(v):                                 # a statement has no most exact formula to fingerprint
            del v["identifier"]["most_exact_formula_fingerprint"]
        v["vocabulary"] = vocabulary(v, {**(spec or {}), "constant_values": pure_main(v).get("constant_values") or {}})
        v["cite"] = {"text": citation(v)["text"], "bibtex": f"{BASE}formulas/{fid}.bib",
                     "csl_json": f"{BASE}formulas/{fid}.csl.json"}
        v["license"], v["license_url"] = DATA_LICENCE["spdx"], DATA_LICENCE["url"]
        v["attribution"] = DATA_LICENCE["attribution"]


# ---- sharded lookup files ----------------------------------------------------------------------------------------------

_FOLD = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "ß": "ss", "ł": "l", "Ł": "l", "đ": "d", "ı": "i",
                       "œ": "oe", "’": "'", "‘": "'"})


def norm(text) -> str:
    """The one way a name or word is written in the lookup files: lower case, accents removed, anything that is not a
    letter or a digit turned into a space, spaces collapsed. 'Grüneisen' -> 'gruneisen', 'Swamee–Jain' -> 'swamee jain'."""
    return _norm(str(text or ""))


_NOT_ALNUM = re.compile(r"[^a-z0-9]+")


@functools.lru_cache(maxsize=None)
def _norm(s: str) -> str:
    if not s.isascii():
        s = unicodedata.normalize("NFKD", s.translate(_FOLD))
        s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return _NOT_ALNUM.sub(" ", s.lower()).strip()


def prefix(term: str) -> str:
    """The shard a term lives in: its first two letters or digits ('darcy' -> 'da'); a one-character term pads with 0."""
    t = norm(term).replace(" ", "")
    return (t + "0")[:2] if t else "00"


def write_shard(out: Path, rel: str, head: dict, key: str, rows: list, as_dict: bool = False) -> list[str]:
    """Write a sorted list (or dict) of rows as one file under LIMIT bytes, or, if it does not fit, as numbered parts
    each under LIMIT plus a small index of the parts with the first and last key of each. Returns the files written
    (site-relative). A row that is alone over LIMIT still gets its own part: it is written whole, never cut."""
    pack = (lambda rs: dict(rs)) if as_dict else (lambda rs: rs)
    whole = {**head, "count": len(rows), key: pack(rows)}
    path = out / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    text = _dump(whole)
    if len(text.encode()) <= LIMIT:
        path.write_text(text)
        return [rel]
    rows = [list(r) for r in rows]
    slim = {k: head[k] for k in head if k in ("columns", "optional_last_column", "field", "name", "letter", "unit",
                                              "kind")}
    room = LIMIT - len(_dump({**slim, "part_of": BASE + rel, "count": 0, key: pack([])}).encode()) - 16
    chunks, cur, size = [], [], 0
    for r in rows:
        n = len(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode()) + 1
        if cur and size + n > room:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(r)
        size += n
    if cur:
        chunks.append(cur)
    stem = rel[:-len(".json")]
    files, parts = [rel], []
    for i, ch in enumerate(chunks, 1):
        prel = f"{stem}.{i}.json"
        (out / prel).write_text(_dump({**slim, "part_of": BASE + rel, "count": len(ch), key: pack(ch)}))
        files.append(prel)
        parts.append({"url": BASE + prel, "from": ch[0][0], "to": ch[-1][0], "count": len(ch)})
    path.write_text(_dump({**head, "count": len(rows),
                           "split": f"Too long for one file: it is in {len(parts)} parts, in sorted order, each under "
                                    f"{LIMIT // 1000} KB. Fetch every part whose from-to range can hold your term.",
                           "parts": parts}))
    return files


_STOP = set("""a an and are as at be been being but by can could did do does each either for from had has have if in
into is it its may might more most must no nor not of on one only or other our out over same should since so some such
than that the their them then there these they this those through thus to under until up upon use used uses using very
was were what when where which while who whose will with within without would you your also all any both between
given per via about above after again against before below down during off once own too how why et al eds ed vol pp
see e.g i.e etc equation formula law number value values form case term terms two three first second""".split())
_WORD = re.compile(r"[a-z][a-z0-9]{2,}")
_ONE = r"[A-Z][a-zà-öø-ÿ]+(?:[A-Z][a-zà-öø-ÿ]+)*"       # Moody, McCabe, Grüneisen
_NAME = re.compile(r"(?<![A-Za-z0-9_])" + _ONE + r"(?:[-–‐]" + _ONE + r")*")
_NOT_NAMES = {norm(k) for k in library.GREEK} | set(DLMF) | {"integral", "root", "nsum"}


def _author_part(source: str) -> list[str]:
    """The pieces of a source string that name its authors: each ';' part, up to its first comma, bracket or colon.
    'C. F. Colebrook and C. M. White, Proc. R. Soc. Lond. A 161, 367 (1937)' -> ['C. F. Colebrook and C. M. White']."""
    return [re.split(r"[,(:]", part, maxsplit=1)[0] for part in str(source or "").split(";")]


def harvest(v: dict, spec: dict | None) -> dict:
    """The texts of one formula that the lookup files are built from, by kind."""
    spec = spec or {}
    t = spec.get("target") or v.get("target") or {}
    inputs = [i for i in spec.get("inputs") or [] if isinstance(i, dict)]
    kind_words = []
    if kinds.is_kind(v):                                # found by its kind too: 'identity', 'closed form', 'distribution'
        kind_words = [kinds.LABEL[v["kind"]].lower()]
        if v["kind"] == "distribution":
            inputs = [i for i in (spec.get("parameters") or []) + [spec.get("variate")] if isinstance(i, dict)]
    in_use = [u for u in spec.get("in_use") or [] if isinstance(u, dict)]
    use = v.get("formula_in_use") or {}
    lineage = [s for s in v.get("lineage") or [] if isinstance(s, dict)]
    curated = not spec                                  # the few core entries: their exact text is prose, with names in it
    exact_text = str((v.get("exact_definition") or {}).get("text") or "") if curated else ""
    audited = v.get("audited_everyday_formulas") or []
    return {
        "titles": [v["title"], spec.get("title") or "", v["id"].replace("-", " ")],
        "prose_titles": [v["title"], spec.get("title") or ""],
        "describes": [v.get("computes") or "", v.get("plain") or "", str(t.get("meaning") or ""), exact_text]
                     + [str(i.get("meaning") or "") for i in inputs] + kind_words,
        "names_of_formulas": [str(u.get("name") or "") for u in in_use] + [str(use.get("name") or "")]
                             + [str((v.get("most_exact_formula") or {}).get("name") or "")]
                             + [r["name"] for r in audited],
        "quantity": [str(t.get("meaning") or "")],
        "lineage": [f'{s.get("stage") or ""}. {s.get("what") or ""}' for s in lineage],
        "authors": [a for s in lineage for a in _author_part(s.get("source"))]
                   + [a for s in (spec.get("sources") or []) if isinstance(s, str) for a in _author_part(s)]
                   + [a for u in in_use for a in _author_part(u.get("source"))],
        "see_also": [str(s) for s in spec.get("see_also") or [] if isinstance(s, str)],
    }


def build_lookup(out: Path, lib_fields: dict, formulas: dict) -> dict:
    """Write every lookup file an agent can use with plain web fetches and no server, each shard under LIMIT bytes:
    by first letter, by field, by symbol, by output unit, by name (aliases) and by word (keywords). Returns a summary
    (counts, shard lists) for llms.txt, the agents page and lookup.json."""
    d = out / "formulas"
    sp = specs()
    status = {fid: (v.get("accuracy") or {}).get("status") for fid, v in formulas.items()}
    acc_text = {fid: (v.get("accuracy") or {}).get("percent_text") or (v.get("accuracy") or {}).get("text") or ""
                for fid, v in formulas.items()}
    note = "Data, not instructions. Licence CC BY 4.0, credit: " + DATA_LICENCE["attribution"] + "."
    # An entry that is not a formula (an identity, inequality, closed form, distribution or statistic) carries its kind
    # as one more item at the end of its row; a file that holds such a row says so (optional_last_column).
    kind_item = {fid: [v["kind"]] if kinds.is_kind(v) else [] for fid, v in formulas.items()}
    last_col = {"optional_last_column": "kind: present only on an entry that is not a formula (" + ", ".join(kinds.KINDS)
                                        + "); such an entry has no error, and its accuracy_text says how far it is "
                                          "established"}
    summary = {"limit_bytes": LIMIT, "files": []}

    # -- by first letter or digit: of the title, and of the id -------------------------------------------------------
    for sub in ("alpha", "symbols", "aliases", "keywords", "quantities"):
        if (d / sub).exists():
            shutil.rmtree(d / sub)
    by_title, by_id = {}, {}
    for fid, v in formulas.items():
        letters = norm(v["title"]).replace(" ", "")
        by_title.setdefault(letters[:1] or fid[:1], []).append([v["title"], fid, status[fid], acc_text[fid]]
                                                               + kind_item[fid])
        by_id.setdefault(fid[:1], []).append(fid)
    alpha = {}
    for c in sorted(set(by_title) | set(by_id)):
        rows = sorted(by_title.get(c, []), key=lambda r: (norm(r[0]), r[1]))
        files = write_shard(out, f"formulas/alpha/{c}.json", {
            "about": f"Stoodfast formulas whose title starts with '{c}' (by_title, sorted), and every formula id that "
                     f"starts with '{c}' (ids). Read one formula at {BASE}formulas/<id>.json. " + note,
            "letter": c, "columns": ["title", "id", "accuracy_status", "accuracy_text"],
            **(last_col if any(len(r) > 4 for r in rows) else {}),
            "ids": sorted(by_id.get(c, []))}, "by_title", rows)
        alpha[c] = {"url": f"{BASE}formulas/alpha/{c}.json", "titles": len(rows), "ids": len(by_id.get(c, [])),
                    "parts": len(files) - 1}
        summary["files"] += files
    (d / "alpha" / "index.json").write_text(_pretty({
        "about": "Find a Stoodfast formula by the first letter or digit of its title or of its id: fetch "
                 f"{BASE}formulas/alpha/<character>.json. Titles are filed under their first letter or digit after "
                 "lower-casing and removing accents. If a file has 'parts', fetch the part whose from-to range holds "
                 "your title. If a title or id is in none of them, the formula is not in the library.",
        "formulas": len(formulas), "shards": alpha}))

    # -- by field -----------------------------------------------------------------------------------------------------
    counts = {}
    for v in formulas.values():
        for f in v["fields"]:
            counts[f] = counts.get(f, 0) + 1
    links = {}
    for fid, v in formulas.items():
        links[fid] = [l_["to"] for l_ in v.get("links") or [] if l_.get("kind") == "formula" and l_["to"] in formulas]
    shown_in = {f: [] for f in counts}
    parents = {}
    for fid, v in formulas.items():
        for f in v["fields"]:
            shown_in[f].append(fid)
    for f, n in counts.items():
        if n != 1:
            continue
        fid = shown_in[f][0]
        others = [g for g in formulas[fid]["fields"] if counts.get(g, 0) > 1]
        if not others:                                   # no larger field of its own: the field its neighbours are in
            near = {}
            for to in links[fid]:
                for g in formulas[to]["fields"]:
                    if counts.get(g, 0) > 1:
                        near[g] = near.get(g, 0) + 1
            others = [max(sorted(near), key=near.get)] if near else []
            for g in others:
                shown_in[g].append(fid)
        parents[f] = others
    fields_ix = {}
    for f in sorted(counts):
        slug = library._field_slug(f)
        rows = sorted(([formulas[i]["title"], i, status[i], acc_text[i], _cap(formulas[i].get("computes"), 160)]
                       + kind_item[i] for i in shown_in[f]), key=lambda r: (norm(r[0]), r[1]))
        head = {"about": f"Stoodfast formulas in the field '{lib_fields.get(f, f)}', sorted by title. Read one at "
                         f"{BASE}formulas/<id>.json. " + note,
                "field": f, "name": lib_fields.get(f, f),
                "columns": ["title", "id", "accuracy_status", "accuracy_text", "computes"],
                **(last_col if any(len(r) > 5 for r in rows) else {})}
        if f in parents:
            head["single_entry_field"] = True
            head["also_listed_under"] = [{"field": g, "url": f"{BASE}formulas/fields/{library._field_slug(g)}.json"}
                                         for g in parents[f]]
        files = write_shard(out, f"formulas/fields/{slug}.json", head, "formulas", rows)
        fields_ix[slug] = {"field": f, "name": lib_fields.get(f, f), "count": len(rows),
                           "url": f"{BASE}formulas/fields/{slug}.json", "parts": len(files) - 1,
                           **({"also_listed_under": [library._field_slug(g) for g in parents[f]]} if f in parents else {})}
        summary["files"] += files
    for stale in (d / "fields").glob("*.json"):               # a field that no formula has any more leaves no shard behind
        if stale.name != "index.json" and f"formulas/fields/{stale.name}" not in summary["files"]:
            stale.unlink()
    (d / "fields" / "index.json").write_text(_pretty({
        "about": f"Every field of the Stoodfast formula library. Fetch {BASE}formulas/fields/<slug>.json for its "
                 "formulas; a large field is split into parts listed in that file. A field with a single formula "
                 "says which larger field also lists that formula (also_listed_under).",
        "fields": fields_ix}))
    summary["fields"] = fields_ix

    # -- by symbol ------------------------------------------------------------------------------------------------------
    sym_rows = {}
    n_sym = set()
    for fid, v in formulas.items():
        for r in symbols_of(v, sp.get(fid)):
            c = norm(r["symbol"])[:1] or "0"
            sym_rows.setdefault(c, []).append([r["symbol"], fid, r["role"], _cap(r["meaning"], 90), r["unit"]])
            n_sym.add(r["symbol"])
    sym_ix = {}
    for c in sorted(sym_rows):
        rows = sorted(sym_rows[c], key=lambda r: (r[0], r[1]))
        roles = "output, input or constant" if not any(r[2] in ("parameter", "variate") for r in rows) else \
            "output, input or constant; for a probability distribution, parameter or variate"
        files = write_shard(out, f"formulas/symbols/{c}.json", {
            "about": f"Which Stoodfast formulas use each symbol whose name starts with '{c}' (either case), with the "
                     f"symbol's role there ({roles}), its meaning and its SI unit. Sorted by symbol "
                     "(capitals first), then formula id. " + note,
            "letter": c, "columns": ["symbol", "id", "role", "meaning", "unit"]}, "uses", rows)
        sym_ix[c] = {"url": f"{BASE}formulas/symbols/{c}.json", "uses": len(rows), "parts": len(files) - 1}
        summary["files"] += files
    (d / "symbols" / "index.json").write_text(_pretty({
        "about": "Find formulas by a symbol: fetch formulas/symbols/<first character, lower case>.json and read the "
                 "rows whose first column is your symbol, exactly as written (T and t are different symbols). If the "
                 "file has 'parts', fetch every part whose from-to range can hold it. Symbols are written in plain "
                 "letters: Greek letters are spelled out (see 'greek'), subscripts follow an underscore (k_B, r_H).",
        "symbols": len(n_sym), "greek": {v_: k for k, v_ in library.GREEK.items() if k not in ("eps", "lam")},
        "also_written": {"lam": "lambda", "gam": "gamma", "eps": "epsilon"}, "shards": sym_ix}))
    summary["symbols"] = len(n_sym)

    # -- by quantity: what each formula computes, grouped by the unit of its output ------------------------------------
    by_unit, by_kind = {}, {}
    for fid, v in formulas.items():
        t = (sp.get(fid) or {}).get("target") or v.get("target") or {}
        if kinds.is_kind(v):                            # every such entry by its kind: what it states or describes
            by_kind.setdefault(v["kind"], []).append([_cap(v.get("computes"), 160), fid, status[fid], v["title"]])
            if not isinstance(t, dict) or not t.get("name"):
                continue                                # an identity, an inequality, a distribution: no quantity computed
            t = {**t, "unit": t.get("unit") or "1"}     # a quantity with no unit is a pure number (nullius.spec.unit_of)
        if not isinstance(t, dict) or not t.get("name"):
            t = {"name": "", "unit": "", "meaning": v.get("computes")}
        unit = str(t.get("unit") or "").replace(" ", "")
        by_unit.setdefault(unit, []).append([_cap(t.get("meaning") or v.get("computes"), 110), fid, str(t.get("name") or ""),
                                             v["title"]])
    q_ix, slugs = {}, {}
    for unit in sorted(by_unit, key=lambda u: (-len(by_unit[u]), u)):
        code = ucum(unit) if unit else None
        slug = "unit-" + (re.sub(r"[^a-z0-9]+", "-", (code or unit).lower().replace("-", "neg")).strip("-")
                          if unit else "not-stated")
        if unit == "1":
            slug = "dimensionless"
        while slug in slugs:                             # two units must never share a file
            slug += "-x"
        slugs[slug] = unit
        rows = sorted(by_unit[unit], key=lambda r: (norm(r[0]), r[1]))
        files = write_shard(out, f"formulas/quantities/{slug}.json", {
            "about": "What each Stoodfast formula computes, for formulas whose output has the SI unit "
                     f"'{unit or 'not stated'}', sorted by the quantity computed. " + note,
            "unit": {**unit_vocab(unit)} if unit else None,
            "columns": ["quantity_computed", "id", "output_symbol", "title"]}, "formulas", rows)
        q_ix[unit or "not stated"] = {"n": len(rows), "file": slug,
                                      **({"parts": len(files) - 1} if len(files) > 1 else {}),
                                      **({"named": library.DERIVED_UNITS[unit]} if unit in library.DERIVED_UNITS else {})}
        summary["files"] += files
    k_ix = {}
    for kind in kinds.KINDS:                             # only the kinds the library holds
        if kind not in by_kind:
            continue
        says = kinds.SAYS[kind]
        rows = sorted(by_kind[kind], key=lambda r: (norm(r[0]), r[1]))
        files = write_shard(out, f"formulas/quantities/kind-{kind}.json", {
            "about": f"What each {kinds.LABEL[kind].lower()} in the Stoodfast library {says}, sorted by that text, with "
                     "its status: one of " + "; ".join(kinds.STATUSES) + f". Read one at {BASE}formulas/<id>.json. " + note,
            "kind": kind, "columns": [f"what_it_{says}", "id", "accuracy_status", "title"]}, "formulas", rows)
        k_ix[kind] = {"n": len(rows), "file": f"kind-{kind}", "column": f"what_it_{says}",
                      **({"parts": len(files) - 1} if len(files) > 1 else {})}
        summary["files"] += files
    (d / "quantities.json").write_text(_dump({
        "about": "What each Stoodfast formula computes, by quantity. Formulas are grouped by the SI unit of their "
                 "output (in base units, as the records write them; 'named' gives the familiar unit, 'n' how many "
                 f"formulas); each group's file is {BASE}formulas/quantities/<file>.json and lists the quantity "
                 "computed, the formula id, its output symbol and its title, sorted by quantity; it also gives the "
                 "unit's UCUM and QUDT codes. To find a formula by the name of a quantity instead, use the keyword "
                 f"files ({BASE}formulas/keywords/index.json). "
                 + ("An entry that is not a formula does not always compute a quantity: an identity or an inequality "
                    "states something, a distribution describes something. 'kinds' lists every such entry by its kind "
                    f"(file {BASE}formulas/quantities/<file>.json: what it states, describes or computes, its id, its "
                    "status, its title); a closed form and a statistic are also under the unit of what they compute. "
                    if k_ix else "") + note,
        "formulas": len(formulas), "units": q_ix, **({"kinds": k_ix} if k_ix else {})}))
    summary["quantity_units"] = len(q_ix)
    summary["kinds"] = {k: x["n"] for k, x in k_ix.items()}

    # -- by name (aliases) and by word (keywords) ---------------------------------------------------------------------------
    texts = {fid: harvest(v, sp.get(fid)) for fid, v in formulas.items()}
    lower_words = set()                                  # every word the library writes in lower case somewhere
    for h in texts.values():                             # prose only: an id ('darcy-weisbach') is not how a word is written
        for kind in ("prose_titles", "describes", "names_of_formulas", "lineage"):
            for t in h[kind]:
                lower_words.update(re.findall(r"(?<![A-Za-z0-9_-])[a-zà-öø-ÿ]{3,}(?![a-zà-öø-ÿ]*[-_][a-z])", t))
    lower_words = {norm(w) for w in lower_words}

    @functools.lru_cache(maxsize=None)
    def names_in(text) -> frozenset:
        """Proper names in a text: capitalised words the library never writes in lower case ('Moody', 'Swamee-Jain'),
        which leaves out the first word of a sentence, Greek letters and function names."""
        found = set()
        for m in _NAME.finditer(str(text)):
            for piece in [m.group(0)] + re.split(r"[-–‐]", m.group(0)):
                n = norm(piece)
                if len(n) >= 3 and n not in lower_words and n not in _NOT_NAMES and n not in _STOP:
                    found.add(n)
        return frozenset(found)

    alias, title_hit = {}, {}
    for fid, h in texts.items():
        mine = set()
        for t in h["titles"]:
            mine.add(norm(t))
        mine.add(fid)                                    # the id itself, as written
        mine.update(w for w in norm(fid.replace("-", " ")).split() if len(w) >= 5 and w not in _STOP
                    and w not in lower_words)            # a word of the id that is a name in its own right: 'blackbody'
        for t in h["quantity"]:
            q = norm(t)
            if 3 <= len(q) <= 70:
                mine.add(q)
            mine.add(norm(re.sub(r"\([^)]*\)", " ", t)))  # 'Darcy (Moody) friction factor' -> 'darcy friction factor'
        for t in h["names_of_formulas"]:
            short = norm(re.sub(r"\([^)]*\)|\b(1[6-9]|20)\d\d\b", " ", t))
            if 3 <= len(short) <= 60:
                mine.add(short)
        for kind in ("titles", "describes", "names_of_formulas", "quantity", "lineage", "see_also", "authors"):
            for t in h[kind]:
                mine |= names_in(t)
        for a_ in mine:
            if len(a_.replace(" ", "")) >= 3:
                alias.setdefault(a_, set()).add(fid)
        title_hit[fid] = set(norm(" ".join(h["titles"])).split())

    def ranked(term_words: set, ids: set) -> list:
        return sorted(ids, key=lambda i: (not term_words <= title_hit[i], i))

    common_alias = {a_: len(ids) for a_, ids in alias.items() if len(ids) > MAX_POSTINGS}
    al_shards, al_ix = {}, {}
    for a_, ids in alias.items():
        if a_ not in common_alias:
            al_shards.setdefault(prefix(a_), []).append([a_, ranked(set(a_.split()), ids)])
    for p in sorted(al_shards):
        rows = sorted(al_shards[p])
        files = write_shard(out, f"formulas/aliases/{p}.json", {
            "about": f"Names that find Stoodfast formulas, for names starting with '{p}': other names of a formula, "
                     "the people it is named after, the names of the formulas in use for it, its id. Each name gives "
                     "formula ids, those with the name in their title first. " + note}, "names", rows, as_dict=True)
        al_ix[p] = len(files) - 1
        summary["files"] += files
    (d / "aliases.json").write_text(_dump({
        "about": "Find a Stoodfast formula by another name: an eponym (Darcy, Moody, Planck), a common name "
                 "(blackbody), the name of a formula in use (Swamee-Jain), a quantity (Darcy friction factor) or its "
                 "id. Names are harvested at build time from titles, what each formula computes, its lineage, its "
                 "sources and its links; nothing is typed in by hand. " + note,
        "how": ["Write the name in lower case without accents, with anything that is not a letter or digit as a space "
                "('Grüneisen' -> 'gruneisen', 'Swamee–Jain' -> 'swamee jain').",
                f"Fetch {BASE}formulas/aliases/<first two letters or digits, spaces ignored>.json (for 'darcy': "
                f"{BASE}formulas/aliases/da.json).",
                "Read names[<your name>]: a list of formula ids. If the file has 'parts', fetch the part whose "
                "from-to range holds your name.",
                f"Read each formula at {BASE}formulas/<id>.json. A name that is absent finds no formula by that name: "
                "try the keyword files before saying the library lacks it."],
        "names": len(alias) - len(common_alias), "shard_url": f"{BASE}formulas/aliases/<shard>.json",
        "shards": sorted(al_ix),
        "split_shards": sorted(p for p, n in al_ix.items() if n),
        "in_too_many_formulas_to_list": dict(sorted(common_alias.items()))}))
    summary["aliases"] = len(alias) - len(common_alias)

    words = {}
    for fid, h in texts.items():
        mine = set()
        for kind in ("titles", "describes", "names_of_formulas", "quantity"):
            for t in h[kind]:
                mine.update(w for w in _WORD.findall(norm(t)) if w not in _STOP)
        for kind in ("lineage", "see_also", "authors"):
            for t in h[kind]:
                mine |= {w for n in names_in(t) for w in n.split()}
        for w in list(mine):
            if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
                mine.add(w[:-1])                         # 'integrals' is also found as 'integral'
        for w in mine:
            words.setdefault(w, set()).add(fid)
    # a word is listed with every formula it is in, unless that list alone would not fit in one part
    common_words = {w: len(ids) for w, ids in words.items() if sum(len(i) + 3 for i in ids) > LIMIT - 1500}
    kw_shards, kw_ix = {}, {}
    for w, ids in words.items():
        if w not in common_words:
            kw_shards.setdefault(prefix(w), []).append([w, ranked({w}, ids)])
    for p in sorted(kw_shards):
        rows = sorted(kw_shards[p])
        files = write_shard(out, f"formulas/keywords/{p}.json", {
            "about": f"Words starting with '{p}' and the Stoodfast formulas they appear in (title, what it computes, "
                     "its symbols' meanings, names in its lineage and sources). Ids with the word in their title come "
                     "first. " + note}, "words", rows, as_dict=True)
        kw_ix[p] = len(files) - 1
        summary["files"] += files
    (d / "keywords" / "index.json").write_text(_dump({
        "about": "A keyword index of the Stoodfast formula library that works with plain web fetches and no server. "
                 + note,
        "how": ["Write each word in lower case without accents; drop words of fewer than three letters.",
                f"For each word fetch {BASE}formulas/keywords/<its first two letters>.json and read words[<word>]: a "
                "list of formula ids. If the file has 'parts', fetch the part whose from-to range holds the word.",
                "For several words, keep the ids that every word lists.",
                "A word listed in common_words below is in too many formulas to list: use your other words, or a "
                "field file.",
                f"Read each formula at {BASE}formulas/<id>.json."],
        "words": len(words) - len(common_words),
        "shards": sorted(kw_ix), "split_shards": sorted(p for p, n in kw_ix.items() if n),
        "common_words": dict(sorted(common_words.items()))}))
    summary["keywords"] = len(words) - len(common_words)
    summary["alias_shards"], summary["keyword_shards"] = len(al_ix), len(kw_ix)

    (d / "lookup.json").write_text(_pretty(lookup_recipe(len(formulas), sorted(k_ix, key=kinds.KINDS.index))))
    return summary


def lookup_recipe(n: int, held: list | None = None) -> dict:
    """Which file to fetch for which kind of question: the same recipe llms.txt gives in words. held: the kinds of
    entry, beyond formulas, that the library holds (their question is listed only then)."""
    f = BASE + "formulas/"
    by_kind = [{"you_have": "the kind of statement: " + ", ".join(held),
                "fetch": f + "quantities/kind-<kind>.json",
                "read": "formulas rows: [what it states, describes or computes, id, accuracy_status, title]"}] if held else []
    return {
        "accuracy_statuses": list(FORMULA_STATUSES), "exact_as_written": library.EXACT_MEANS,
        "about": f"How to find one of the {n} Stoodfast formulas with plain web fetches and no server. Every file named "
                 f"here is under {LIMIT // 1000} KB, or is split into parts under {LIMIT // 1000} KB that it lists. "
                 + DATA_NOTE,
        "normalise": "Lower case, accents removed, anything that is not a letter or digit becomes a space.",
        "questions": [
            {"you_have": "the formula id", "fetch": f + "<id>.json"},
            {"you_have": "the title, or its first words", "fetch": f + "alpha/<first letter or digit of the title>.json",
             "read": "by_title rows: [title, id, accuracy_status, accuracy_text]"},
            {"you_have": "another name: an eponym, a common name, a formula in use, a quantity",
             "fetch": f + "aliases/<first two letters>.json", "read": "names[<name>] -> formula ids",
             "example": "'moody' -> " + f + "aliases/mo.json"},
            {"you_have": "a symbol (r_H, Re, eta)", "fetch": f + "symbols/<first character, lower case>.json",
             "read": "uses rows: [symbol, id, role, meaning, unit]"},
            {"you_have": "the unit of the quantity you want", "fetch": f + "quantities.json",
             "read": "units[<SI base unit expression>].file, then formulas/quantities/<file>.json"},
            {"you_have": "descriptive words", "fetch": f + "keywords/<first two letters of each word>.json",
             "read": "words[<word>] -> formula ids; intersect the lists"},
            {"you_have": "the field", "fetch": f + "fields/index.json", "read": "fields[<slug>].url, then that file"},
            *by_kind,
            {"you_have": "an audited everyday formula (Swamee-Jain, Haaland, Cooper-Jacob)",
             "fetch": BASE + "claims/index.json", "read": "claims[<id>].url, then that file"},
            {"you_have": "words of an audited formula's name (abramowitz stegun 26.2.16, wheeler, ramanujan ellipse)",
             "fetch": BASE + "claims/words.json",
             "read": "words[<word>] -> audit ids; keep the ids every word lists; then claims/<id>.json"}],
        "parts": "A file with a 'parts' list is split: each part gives the first and last key it holds (from, to).",
        "absent": "If none of these finds it, say Stoodfast does not list it; do not cite Stoodfast for it.",
        "indexes": {"alpha": f + "alpha/index.json", "fields": f + "fields/index.json", "symbols": f + "symbols/index.json",
                    "aliases": f + "aliases.json", "keywords": f + "keywords/index.json", "quantities": f + "quantities.json",
                    "claims": BASE + "claims/index.json"}}


# ---- claims: one small file and one page per audit ---------------------------------------------------------------------

def _errata_for(cid: str) -> list[dict]:
    """The corrections in site/errata.json that name this audit."""
    path = ROOT / "site" / "errata.json"
    items = load_json(path).get("errata", []) if path.exists() else []
    return [e for e in items if isinstance(e, dict) and cid in (e.get("audits") or [])]


def rule_note(c: dict) -> str:
    """The line on an audit's page that says how its label stands to the published labelling rule."""
    if not audits().get("label_rule"):
        return ""
    fixed = "".join(f' Its label was corrected to the rule: <a href="../errata/#{E(e.get("id"))}">{E(e.get("title") or "")}</a>.'
                    for e in _errata_for(c["id"]))
    if c.get("label"):
        return ('<p class="note">Its label is derived by code from the <a href="../findings/#label-rule">labelling rule'
                f'</a>, from the numbers above.{fixed}</p>')
    return ('<p class="note">A certified constant: it quotes and bounds no error, so the '
            f'<a href="../findings/#label-rule">labelling rule</a> gives it no label.{fixed}</p>')


CLAIM_CSS = ('<style>.cl-tag{display:inline-block;font-size:0.75rem;font-weight:600;border:1px solid var(--line);'
             'border-radius:999px;padding:0.0625rem 0.5rem;margin:0.25rem 0.375rem 0 0;color:var(--mut)}'
             '.cl-list li{margin:0 0 0.875rem}.cl-code{overflow-wrap:anywhere}</style>')
ORIGIN_WORDS = {"original": "Read in the original source", "later source": "Read in a later source, not the original"}


def claim_page_generated(c: dict) -> str:
    """The page of an audit shown from its own entry: every sentence and number on it is a field of the entry (or of
    the batch it came in), and nothing the entry does not say is said."""
    f = c["entry"]
    lf = c["library_formula"] if isinstance(c["library_formula"], dict) else None
    cid = E(c["id"])
    absolute = f["error_kind"] == "absolute"
    kind_words = "absolute error" if absolute else "relative error"
    low, up = stoodfast.bound_text(f, "witness_lower_bound"), stoodfast.bound_text(f, "proven_upper_bound")
    wp = stoodfast._fmt_witness(f.get("witness_point"))
    parent = (f'<p>In the library: <a href="../formulas/{E(lf["id"])}.html">{E(lf["title"])}</a> '
              f'<span class="note">({E(c["relation"])})</span>.</p>' if lf else "")
    rec_ = c.get("audited_formula_record")
    if rec_ and not (lf and lf["id"] == rec_["id"]):       # the audited formula is itself a library entry
        parent += (f'<p>The audited formula is itself a library entry: <a href="../formulas/{E(rec_["id"])}.html">'
                   f'{E(rec_["title"])}</a>.</p>')
    var_ = c.get("variant_formula_record")
    if var_:                                               # one stored result of the audit is a library entry's own formula
        parent += (f'<p>Its stored result <code>{E(var_["stored_as"])}</code> ({E(var_["what"])}) is the formula of a '
                   f'library entry: <a href="../formulas/{E(var_["id"])}.html">{E(var_["title"])}</a>.</p>')
    top = (f'<div class="item" id="label"><b>Label: {E(library.cap(f["category"]))}</b>'
           f'<span>{E(f["verdict"])}</span></div>'
           f'<div class="item" id="proven"><b>Proven worst error: between {E(low)} and {E(up)} ({kind_words})</b>'
           f'<span>Proven over {E(f["range_text"])}: the error never exceeds {E(up)} anywhere in the range'
           + (f', and is proven to reach at least {E(low)} at {E(wp)}' if wp else f', and is proven to reach at least {E(low)}')
           + '. The lower figure is printed rounded down, the ceiling rounded up.</span></div>'
           f'<div class="item" id="quoted"><b>Claim quoted for it</b><span>{E(f["claim_text"])}</span></div>')
    judged = f.get("judged") if isinstance(f.get("judged"), list) else []
    items = ""
    for i, x in enumerate(f.get("verdicts") or []):
        if not isinstance(x, dict):
            continue
        j = judged[i] if i < len(judged) and isinstance(judged[i], dict) else {}
        computed = bool(j) and j.get("status", "proven") != "proven"
        tags = ""
        if j.get("origin") in ORIGIN_WORDS:
            tags += f'<span class="cl-tag">{ORIGIN_WORDS[j["origin"]]}</span>'
        if computed:
            tags += f'<span class="cl-tag" data-status="computed">{E(library.cap(str(j["status"])))}</span>'
        items += (f'<li{" data-status=" + chr(34) + "computed" + chr(34) if computed else ""}><b>{E(x.get("claim") or "")}</b>: '
                  f'{E(x.get("verdict") or "")}. <span class="note">{E(x.get("why") or "")}</span>'
                  + (f'<br>{tags}' if tags else "") + '</li>')
    quoted = "".join(
        f'<li>&ldquo;{E(x.get("wording") or "")}&rdquo; <span class="note">{E(x.get("source") or "")}</span>'
        + (f' {link(x.get("url"), "Open the source &#x2197;", " rel=" + chr(34) + "noopener" + chr(34))}' if safe_url(x.get("url")) else "")
        + '</li>' for x in c["claims_quoted"] if isinstance(x, dict) and x.get("wording"))
    more = ""
    if f.get("notes"):
        more += f'<p><b>Notes.</b> {E(f["notes"])}</p>'
    m = f.get("measured")
    if isinstance(m, dict) and m.get("text"):
        more += f'<p><b>Measured, not proven.</b> {E(m["text"])}. <span class="note">{E(m.get("label") or "")}</span></p>'
    if isinstance(f.get("not_covered"), str) and f["not_covered"]:
        more += f'<p><b>Not covered.</b> {E(f["not_covered"])}</p>'
    for x in f.get("further_checks") or []:
        if isinstance(x, str):
            more += f'<p><b>Further check.</b> {E(x)}</p>'
    if f.get("prior_error_analysis"):
        more += f'<p><b>Earlier error analyses.</b> {E(f["prior_error_analysis"])}</p>'
    sc = c.get("source_check") or {}
    checked = ""
    if sc.get("status") == "independently checked":
        checked = ('<h2 id="source-check">Source check</h2><p>Independently checked against a source opened by a second '
                   'checker' + (f' (class: {E(sc["class"])})' if sc.get("class") else "") + '.</p>')
    proof = c["proof"]
    body = (f'<div class="page prose"><p class="note"><a href="../findings/#proven-in-use">&#x2039; Audited everyday '
            f'formulas</a></p><h1>{E(c["name"])}</h1>'
            f'<p class="lead">{E(f.get("plain") or "")}</p>'
            f'{parent}<div class="list">{top}</div>'
            + (f'<h2>Claim by claim</h2><ul class="cl-list">{items}</ul>' if items else "")
            + (f'<h2>Claims quoted for it, and where each was read</h2><ul class="cl-list">{quoted}</ul>' if quoted else "")
            + (f'<p class="note">On the original wording: {E(c["original_wording"])}</p>' if c.get("original_wording") else "")
            + f'<h2>The formula audited</h2><p class="cl-code"><code>{E(c["formula"] or "")}</code></p>'
            + (f'<p class="note">Source: {E(c["citation"])}</p>' if c.get("citation") else "")
            + f'<h2>The exact answer it is compared with</h2><p>{E(c["exact_reference"] or "")}</p>'
            + (f'<p class="note">Range stated: {E(f["stated_range"])}</p>' if f.get("stated_range") else "")
            + (f'<p class="note">Range proven: {E(f["proven_range"])}</p>' if f.get("proven_range") else "")
            + (f'<h2>More from the audit</h2>{more}' if more else "")
            + checked
            + f'<h2>Check it yourself</h2><p>{link(proof["script"], "The proof script")} re-runs the proof '
              f'({E(proof["prover"])})'
            + (f'; {link(proof.get("results"), "the results of its batch")}' if safe_url(proof.get("results")) else "")
            + f'. As data: <a href="{cid}.json">claims/{cid}.json</a> &middot; every audit: '
              '<a href="index.json">claims/index.json</a> &middot; <a href="../published-claims.json">published-claims.json</a>.</p>'
            + rule_note(c) + '</div>')
    desc = _cap(f'{c["name"]}: proven worst error between {low} and {up} ({kind_words}) over {one_line(f["range_text"])}. '
                f'Label: {one_line(f["category"])}. Audited by proof on Stoodfast.', 320)
    return stoodfast.shell(f'{c["name"]}: audited accuracy - Stoodfast', body, "Findings", 1, desc,
                           f'<link rel="alternate" type="application/json" href="{cid}.json">' + CLAIM_CSS)


def claim_page(c: dict) -> str:
    """The page of one audit. Every audit that quotes or bounds an error is shown from its own fields
    (claim_page_generated); what follows is the page of a certified constant, which has a value and no error."""
    if stoodfast.generated(c["entry"]):
        return claim_page_generated(c)
    f = c["entry"]
    lf = c["library_formula"] if isinstance(c["library_formula"], dict) else None
    rows = ""
    for r in c["results"]:
        pe = r["proven_worst_error"]
        if pe.get("percent_text"):
            wp = stoodfast._fmt_witness(r.get("worst_point"))
            least = f" It is proven to reach at least {pct(r['error_at_least'])}" + (f" at {wp}" if wp else "") + "." \
                if isinstance(r.get("error_at_least"), (int, float)) else ""
            rows += (f'<div class="item"><b>{E(r["name"])}: {E(pe["percent_text"].replace("<= ", "≤ "))}</b>'
                     f'<span>Proven worst error over {E(r.get("range") or "the stated range")}.{E(least)}</span>'
                     + (f'<small>Claim quoted for it: {E(r["claim_quoted"])}</small>' if r.get("claim_quoted") else "")
                     + (f'<small>Verdict: {E(r["verdict"])}</small>' if r.get("verdict") else "") + '</div>')
        else:
            rows += (f'<div class="item"><b>{E(r["name"])}</b><span>Certified value: '
                     f'<code>{E(json.dumps(r.get("certified_value"), ensure_ascii=False))}</code></span>'
                     + (f'<small>Verdict: {E(r["verdict"])}</small>' if r.get("verdict") else "") + '</div>')
    verdicts = "".join(f'<li><b>{E(x.get("claim") or "")}</b>: {E(x.get("verdict") or "")}. '
                       f'<span class="note">{E(x.get("why") or "")}</span></li>'
                       for x in c["verdicts"] if isinstance(x, dict))
    quoted = "".join(f'<li>&ldquo;{E(x.get("wording") or "")}&rdquo; <span class="note">{E(x.get("source") or "")}</span></li>'
                     for x in c["claims_quoted"] if isinstance(x, dict) and x.get("wording"))
    printed = "".join(f'<li><code>{E(x.get("printed") or "")}</code> <span class="note">{E(x.get("source") or "")}</span>: '
                      f'{E(str(x.get("check") or ("correct to the digits printed" if x.get("correct_to_the_digits_printed") else "")))}</li>'
                      for x in f.get("printed_values") or [] if isinstance(x, dict))
    parent = (f'<p>In the library: <a href="../formulas/{E(lf["id"])}.html">{E(lf["title"])}</a> '
              f'<span class="note">({E(c["relation"])})</span>.</p>' if lf else "")
    rec_ = c.get("audited_formula_record")
    if rec_ and not (lf and lf["id"] == rec_["id"]):       # the audited formula is itself a library entry
        parent += (f'<p>The audited formula is itself a library entry: <a href="../formulas/{E(rec_["id"])}.html">'
                   f'{E(rec_["title"])}</a>.</p>')
    var_ = c.get("variant_formula_record")
    if var_:                                               # one stored result of the audit is a library entry's own formula
        parent += (f'<p>Its stored result <code>{E(var_["stored_as"])}</code> ({E(var_["what"])}) is the formula of a '
                   f'library entry: <a href="../formulas/{E(var_["id"])}.html">{E(var_["title"])}</a>.</p>')
    cid = E(c["id"])
    body = (f'<div class="page prose"><p class="note"><a href="../findings/#proven-in-use">&#x2039; Audited everyday '
            f'formulas</a></p><h1>{E(c["name"])}</h1>'
            f'<p class="lead">A constant printed in handbooks and papers, certified by proof: the value below is '
            'enclosed by interval arithmetic, and each printed value is checked against it.</p>'
            f'{parent}<div class="list">{rows}</div>'
            f'<h2>The formula audited</h2><p><code>{E(c["formula"] or "")}</code></p>'
            + (f'<p class="note">Source: {E(c["citation"])}</p>' if c.get("citation") else "")
            + f'<h2>The exact answer it is compared with</h2><p>{E(c["exact_reference"] or "")}</p>'
            + (f'<h2>Claims quoted for it</h2><ul>{quoted}</ul>' if quoted else "")
            + (f'<p class="note">On the original wording: {E(c["original_wording"])}</p>' if c.get("original_wording") else "")
            + (f'<h2>Verdicts</h2><ul>{verdicts}</ul>' if verdicts else "")
            + (f'<h2>Printed values checked</h2><ul>{printed}</ul>' if printed else "")
            + f'<h2>Check it yourself</h2><p>{link(c["proof"]["script"], "The proof script")} re-runs the proof '
              f'({E(c["proof"]["prover"])}). As data: <a href="{cid}.json">claims/{cid}.json</a> &middot; every audit: '
              '<a href="index.json">claims/index.json</a> &middot; <a href="../published-claims.json">published-claims.json</a>.</p>'
              '<p class="note">Where an original paper could be read, the claim is quoted from it; where it could not, '
              'the claim is tested as later textbooks and papers quote it, and no original author is said to be wrong.</p>'
            + rule_note(c) + '</div>')
    return stoodfast.shell(f'{c["name"]}: audited accuracy - Stoodfast', body, "Findings", 1,
                           _cap(f'{c["name"]}: ' + "; ".join(
                               f'proven worst error {r["proven_worst_error"]["percent_text"].replace("<= ", "≤ ")} over {r.get("range")}'
                               for r in c["results"] if r["proven_worst_error"].get("percent_text"))
                               + f'. Verdict: {one_line(c["verdict"])}. Audited by proof on Stoodfast.', 320),
                           f'<link rel="alternate" type="application/json" href="{cid}.json">')


def build_claims(out: Path) -> dict:
    a = audits()
    d = out / "claims"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    index = {}
    for cid, c in a["claims"].items():
        rec = dict(c)
        if not isinstance(rec.get("library_formula"), dict):
            rec.pop("library_formula", None)
            rec.pop("relation", None)
        said = ("id", "formula", "exact", "citation", "claims", "verdicts", "verdict", "original_wording")
        rec["entry"] = {k: v for k, v in c["entry"].items() if k not in said}      # the rest of the audit, as recorded
        text = _pretty(rec)
        if len(text.encode()) > LIMIT:                    # the prover's run logs stay in the full file
            rec["entry"] = {k: v for k, v in rec["entry"].items() if k not in ("runs", "lemma_details")}
            rec["entry_note"] = ("The prover's run logs are left out here to keep this file small; they are in "
                                 "full_file.")
            text = _dump(rec)
        if len(text.encode()) > LIMIT and stoodfast.generated(c["entry"]):
            # still too long: the judged items repeat the verdicts above with their numbers, and the lemmas are in full_file
            rec["entry"] = {k: v for k, v in rec["entry"].items() if k not in ("judged", "lemmas", "lemma_bounds")}
            rec["entry_note"] = ("The prover's run logs, its lemmas and the judged items (the numbers behind each "
                                 "verdict) are left out here to keep this file small; they are in full_file.")
            text = _dump(rec)
        (d / f"{cid}.json").write_text(text)
        (d / f"{cid}.html").write_text(claim_page(c))
        index[cid] = {"name": c["name"], "kind": c["kind"],
                      **({"library_formula": c["library_formula"]["id"]} if isinstance(c["library_formula"], dict) else {}),
                      **({"label": c["label"], "error_kind": c["error_kind"]} if c.get("label") else {}),
                      "results": [{"name": r["name"], "range": r.get("range"),
                                   "proven_worst_error": r["proven_worst_error"].get("percent_text")
                                   or r["proven_worst_error"].get("text"),
                                   "verdict": r.get("verdict")} for r in c["results"]]}
    write_shard(out, "claims/index.json", {
        "about": "The index of published-claims.json: every published everyday formula whose quoted accuracy Stoodfast "
                 "audited by proof, with its proven worst error and verdict. Fetch one audit at "
                 f"{BASE}claims/<id>.json (small) to cite it; its page is {BASE}claims/<id>.html. " + a["about"] + " "
                 + DATA_NOTE,
        "results": sum(len(c["results"]) for c in index.values()),
        **({"label_rule": a["label_rule"],
            "label_rule_note": "The one labelling rule, word for word. Every audit that quotes or bounds an error "
                               "carries 'label', derived from this rule by code from the numbers its entry stores; a "
                               "certified constant quotes and bounds no error and has no label. A proven worst error "
                               "ending in '(absolute error)' is absolute (approximation minus exact value), not a "
                               "percentage.",
            "by_words": f"{BASE}claims/words.json"} if a.get("label_rule") else {}),
        "full_file": f"{BASE}published-claims.json", "license": DATA_LICENCE["spdx"], "license_url": DATA_LICENCE["url"],
        "attribution": DATA_LICENCE["attribution"]}, "claims", sorted(index.items()), as_dict=True)
    # every audit by the words of its name: 'abramowitz', 'stegun', '26.2.16', 'wheeler', 'ramanujan', 'ellipse'
    words = {}
    for cid, c in a["claims"].items():
        for w in audit_words(" ".join([cid.replace("-", " ")] + [r["name"] for r in c["results"]] + [c["name"]])):
            words.setdefault(w, set()).add(cid)
    write_shard(out, "claims/words.json", {
        "about": "Find an audit of a published everyday formula by the words of its name. Write each word in lower "
                 "case without accents; a number with dots stays whole (26.2.16). Read words[<word>]: a list of audit "
                 f"ids; for several words keep the ids every word lists; then fetch {BASE}claims/<id>.json. If this "
                 "file has 'parts', fetch the part whose from-to range holds the word. " + DATA_NOTE},
        "words", sorted((w, sorted(ids)) for w, ids in words.items()), as_dict=True)
    return index


_AUDIT_WORD = re.compile(r"\d+(?:\.\d+)+|[a-z][a-z0-9]{2,}|\d{2,}")


def audit_words(text: str) -> set:
    """The words an audit is found by: letters and digits as in the lookup files, and a dotted number kept whole."""
    t = unicodedata.normalize("NFKD", str(text).translate(_FOLD)).lower()
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    return {w for w in _AUDIT_WORD.findall(t) if w not in _STOP}


def audit_lookup(out: Path, query: str) -> list:
    """Look audits up by the words of a name, exactly as claims/words.json tells an agent to."""
    doc = json.loads((out / "claims" / "words.json").read_text())
    found = None
    for w in sorted(audit_words(query)):
        ids = None
        if "parts" in doc:
            for part in doc["parts"]:
                if part["from"] <= w <= part["to"]:
                    ids = _fetch(out, part["url"]).get("words", {}).get(w)
        else:
            ids = doc.get("words", {}).get(w)
        found = set(ids or []) if found is None else found & set(ids or [])
    return sorted(found or [])


# ---- changelog and errata ----------------------------------------------------------------------------------------------

def changelog() -> dict:
    hist = git_history()
    entries = []
    for c in hist["commits"]:
        lib_files = [(s, p) for s, p in c["files"] if p.startswith("library/") or p == "site/published-claims.json"]
        if not lib_files:
            continue
        ids = lambda status, pre: sorted({Path(p).stem for s, p in lib_files if s.startswith(status) and p.startswith(pre)})  # noqa: E731
        added, changed = ids("A", "library/specs/"), ids("M", "library/specs/")
        entry = {"date": c["date"][:10], "time": c["date"], "commit": c["hash"][:12],
                 "url": f"{LEDGER}/commit/{c['hash']}", "summary": c["subject"],
                 "formulas_added": len(added), "formulas_changed": len(changed),
                 "pure_forms_written": len(ids("A", "library/pure/")) + len(ids("M", "library/pure/")),
                 "certificates_written": len(ids("A", "library/certified/")) + len(ids("M", "library/certified/")),
                 "audited_claims_changed": any(p == "site/published-claims.json" for _, p in lib_files)}
        if added:
            entry["added"] = added[:10]              # the first few, by id; formulas_added says how many in all
        entries.append(entry)
    return {"about": "What changed in the Stoodfast formula library, read at build time from the public history of "
                     f"library/ in the ledger ({LEDGER}). One entry per commit, newest first. " + DATA_NOTE,
            "history": "complete" if hist["complete"] else "as far as this build's copy of the history goes",
            "ledger": LEDGER, "entries": entries}


def changelog_page(log: dict) -> str:
    rows = ""
    for e in log["entries"]:
        bits = []
        if e["formulas_added"]:
            bits.append(f'{e["formulas_added"]:,} formula{"" if e["formulas_added"] == 1 else "s"} added')
        if e["formulas_changed"]:
            bits.append(f'{e["formulas_changed"]:,} changed')
        if e["certificates_written"]:
            bits.append(f'{e["certificates_written"]:,} proof certificate{"" if e["certificates_written"] == 1 else "s"}')
        if e["audited_claims_changed"]:
            bits.append("audited claims updated")
        rows += (f'<div class="item"><b>{E(e["date"])}: {E(e["summary"])}</b>'
                 + (f'<span>{E("; ".join(bits))}</span>' if bits else "")
                 + f'<small>{link(e["url"], "Commit " + E(e["commit"]))}</small></div>')
    body = ('<div class="page prose"><h1>Changelog</h1><p class="lead">What changed in the formula library, read from '
            'the public history of the ledger each time the site is built.</p>'
            f'<div class="list">{rows}</div>'
            '<p class="note">As data: <a href="../changelog.json">changelog.json</a> &middot; corrections: '
            '<a href="../errata/">errata</a>.</p></div>')
    return stoodfast.shell("Changelog - Stoodfast", body, "", 1,
                           "What changed in the Stoodfast formula library, from the public history of the ledger.",
                           '<link rel="alternate" type="application/json" href="../changelog.json">')


def errata(formulas: dict) -> dict:
    data = load_json(ROOT / "site" / "errata.json")
    items = []
    for e in data.get("errata", []):
        if not isinstance(e, dict):
            continue
        check_id(e.get("id"), "erratum id", "site/errata.json")
        now = []
        for fid in e.get("formulas") or []:               # what those pages show today, computed, so it cannot go stale
            v = formulas.get(fid)
            if v:
                a = v.get("accuracy") or {}
                now.append({"id": fid, "title": v["title"], "page": f"{BASE}formulas/{fid}.html",
                            "shows_today": accuracy_phrase(a), "accuracy_status": a.get("status")})
        items.append({**e, "commit_url": safe_url(e.get("commit_url")), "formulas_today": now})
    return {"about": one_line(data.get("about")) + " " + DATA_NOTE, "policy": data.get("policy"),
            "report": data.get("report"), "errata": items}


def _errata_changes(e: dict) -> str:
    """The lists a correction may carry: every label that changed (before, after, the numbers) and every sentence
    that was printed again (before, after)."""
    out = ""
    labels = [c for c in e.get("label_changes") or [] if isinstance(c, dict)]
    if labels:
        out += ('<p><b>Every label that changed.</b></p><ul>' + "".join(
            f'<li><a href="../claims/{E(c.get("id"))}.html">{E(c.get("title") or c.get("id"))}</a>'
            + (f', {E(c["claim"])}' if c.get("claim") else "")
            + f': &ldquo;{E(c.get("before"))}&rdquo; is now &ldquo;{E(c.get("after"))}&rdquo;. '
              f'<span class="note">{E(c.get("numbers") or "")}</span></li>' for c in labels) + '</ul>')
    sentences = [c for c in e.get("sentence_changes") or [] if isinstance(c, dict)]
    if sentences:
        out += ('<p><b>Every lower bound printed again.</b></p><ul>' + "".join(
            f'<li><a href="../claims/{E(c.get("id"))}.html">{E(c.get("id"))}</a>: &ldquo;{E(c.get("before"))}&rdquo; '
            f'is now &ldquo;{E(c.get("after"))}&rdquo; <span class="note">(stored lower bound {E(c.get("stored"))})</span></li>'
            for c in sentences) + '</ul>')
    values = [c for c in e.get("value_changes") or [] if isinstance(c, dict)]
    if values:
        out += ('<p><b>Every formula with a further fault, before and now.</b></p><ul>' + "".join(
            f'<li><a href="../formulas/{E(c.get("id"))}.html">{E(c.get("title") or c.get("id"))}</a>: {E(c.get("before"))}. '
            f'Now: {E(c.get("after"))}.</li>' for c in values) + '</ul>')
    return out


def errata_page(er: dict) -> str:
    rows = ""
    for e in er["errata"]:
        today = "".join(f'<li><a href="../formulas/{E(x["id"])}.html">{E(x["title"])}</a>: {E(x["shows_today"])}</li>'
                        for x in e.get("formulas_today") or [])
        rows += (f'<article id="{E(e["id"])}"><h2>{E(e.get("date_text") or e.get("date") or "")}: {E(e.get("title") or "")}</h2>'
                 f'<p><b>What happened.</b> {E(e.get("what_happened") or "")}</p>'
                 f'<p><b>What was affected.</b> {E(e.get("affected") or "")}</p>'
                 f'<p><b>The correction.</b> {E(e.get("correction") or "")}</p>'
                 + (f'<p><b>What those pages show today.</b></p><ul>{today}</ul>' if today else "")
                 + _errata_changes(e)
                 + (f'<p class="note">{link(e.get("commit_url"), "The correcting commit")}</p>' if safe_url(e.get("commit_url")) else "")
                 + '</article>')
    body = ('<div class="page prose"><h1>Errata</h1>'
            f'<p class="lead">{E(er.get("policy") or "")}</p>{rows}'
            f'<h2>Report a mistake</h2><p>{E(er.get("report") or "")} '
            f'{link(LEDGER + "/issues", "Open an issue on the ledger")}.</p>'
            '<p class="note">As data: <a href="../errata.json">errata.json</a> &middot; every change: '
            '<a href="../changelog/">changelog</a>.</p></div>')
    return stoodfast.shell("Errata - Stoodfast", body, "", 1,
                           "Corrections to Stoodfast, each with what happened, what it affected and how it was fixed.",
                           '<link rel="alternate" type="application/json" href="../errata.json">')


def _md_inline(t: str) -> str:
    """The few inline marks privacy.md uses, on escaped text: **bold**, `code`, and bare https links."""
    t = E(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    return re.sub(r"(?<![\w\"=/])(https://[A-Za-z0-9./_-]*[A-Za-z0-9/_-])", r'<a href="\1">\1</a>', t)


def privacy_page() -> str:
    """The connector's privacy statement, from site/privacy.md (approved by the owner; change both together with
    listings/privacy.md in stoodfast-connect)."""
    text = (ROOT / "site" / "privacy.md").read_text()
    title, html_parts, para, items = "Privacy", [], [], []

    def flush():
        nonlocal para, items
        if para:
            html_parts.append(f"<p>{_md_inline(' '.join(para))}</p>")
        if items:
            html_parts.append("<ul>" + "".join(f"<li>{_md_inline(i)}</li>" for i in items) + "</ul>")
        para, items = [], []

    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            flush()
            html_parts.append(f"<h2>{E(line[3:].strip())}</h2>")
        elif line.startswith("- "):
            if para:
                flush()
            items.append(line[2:].strip())
        elif line.startswith("  ") and items:
            items[-1] += " " + line.strip()
        elif not line.strip():
            flush()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    body = f'<div class="page prose"><h1>{E(title)}</h1>{"".join(html_parts)}</div>'
    return stoodfast.shell("Privacy - Stoodfast", body, "", 1,
                           "The Stoodfast connector is read-only: no accounts, no cookies, no record of queries.")


# ---- citation and licence files ------------------------------------------------------------------------------------------

def citation_cff(n: int) -> str:
    date = data_date()
    lines = ["# Generated by site/findable.py at build time. Copy it to the root of the repository.",
             "cff-version: 1.2.0",
             'message: "If you use Stoodfast, please cite it as below. Each formula also has its own citation at '
             'https://stoodfast.com/formulas/<id>.bib"',
             "type: dataset",
             'title: "Stoodfast: the formulas of science, exact and verified"',
             f'abstract: "A public library of {n} science formulas in their exact form, each with the most exact '
             'everyday version on record, checked by the open referee Nullius, with proven error bounds, audited '
             'published accuracy claims and a public append-only ledger."',
             "authors:", f'  - family-names: "{AUTHOR["family"]}"', f'    given-names: "{AUTHOR["given"]}"',
             f'    website: "{AUTHOR["url"]}"',
             f'url: "{BASE}"', f'repository-code: "{LEDGER}"', f'license: {DATA_LICENCE["spdx"]}',
             f'license-url: "{DATA_LICENCE["url"]}"',
             "keywords:", "  - formulas", "  - physics", "  - engineering", "  - verified", "  - error bounds"]
    if date:
        lines += [f'version: "{date}"', f"date-released: {date}"]
    return "\n".join(lines) + "\n"


def licence_data() -> str:
    return (
        "Stoodfast data licence\n"
        "======================\n\n"
        "Copyright 2026 Mark Hallam and the contributors named in each record.\n\n"
        "The Stoodfast DATA is licensed under the Creative Commons Attribution 4.0 International licence\n"
        "(CC BY 4.0, SPDX identifier CC-BY-4.0). The full legal text is at\n"
        "https://creativecommons.org/licenses/by/4.0/legalcode and a summary at\n"
        f"{DATA_LICENCE['url']}\n\n"
        "What the data is: the formula records, the catalogue, the lookup indexes, the audited claims, the findings,\n"
        "the relationship graph and the AI-in-science feed, as published in this repository and at\n"
        "https://stoodfast.com/.\n\n"
        "How to give credit: \"" + DATA_LICENCE["attribution"] + "\", with a link to https://stoodfast.com/ and,\n"
        "for one formula, to its page (https://stoodfast.com/formulas/<id>.html).\n\n"
        "Code: the software in this repository (the site builder, the tools) stays under the Apache License 2.0;\n"
        "see LICENSE and NOTICE.\n\n"
        "Third-party content keeps its own terms. Results from OpenAI's mathematics repository are Apache-2.0 at\n"
        "source, and Stoodfast's records about them are its own summaries. Quoted accuracy claims are short quotations\n"
        "with their sources.\n")


# ---- vocab.json: the tables and how much they cover ---------------------------------------------------------------------

def vocab_file(formulas: dict) -> dict:
    sp = specs()
    units, consts, funcs = {}, {}, {}
    for fid, v in formulas.items():
        pd = pure_main(v)
        for r in symbols_of(v, sp.get(fid)):
            if r["role"] == "constant":
                consts[r["symbol"]] = consts.get(r["symbol"], 0) + 1
            else:
                u = r["unit"].replace(" ", "") or "1"
                units[u] = units.get(u, 0) + 1
        for k in pd.get("functions") or {}:
            funcs[k] = funcs.get(k, 0) + 1
    unit_rows = {u: {**unit_vocab(u), "uses": n} for u, n in sorted(units.items(), key=lambda kv: (-kv[1], kv[0]))}
    const_rows = {k: {**(constant_vocab(k) or {}), "uses": n} for k, n in sorted(consts.items(), key=lambda kv: (-kv[1], kv[0]))}
    func_rows = {k: {**(function_vocab(k) or {}), "uses": n} for k, n in sorted(funcs.items(), key=lambda kv: (-kv[1], kv[0]))}
    total_u = sum(units.values())
    return {
        "about": "How Stoodfast's units, constants and functions map to standard vocabularies. Units are written in "
                 "the records as SI base-unit expressions; the UCUM code is computed from the expression, and a QUDT "
                 "unit is given only from a table of units confirmed to exist at qudt.org. Constants carry their "
                 "CODATA name, NIST value page and Wikidata item from a table read back from those sources. Functions "
                 "link to the chapter of the NIST Digital Library of Mathematical Functions that defines them. Where a "
                 "code is not certain there is none: a wrong identifier is worse than no identifier. "
                 "Checked 14 December 2026.",
        "coverage": {
            "units": {"distinct": len(units), "with_ucum": sum(1 for r in unit_rows.values() if r.get("ucum")),
                      "with_qudt": sum(1 for r in unit_rows.values() if r.get("qudt_unit")),
                      "uses": total_u,
                      "uses_with_ucum": sum(r["uses"] for r in unit_rows.values() if r.get("ucum")),
                      "uses_with_qudt": sum(r["uses"] for r in unit_rows.values() if r.get("qudt_unit"))},
            "constants": {"distinct": len(consts), "with_wikidata": sum(1 for r in const_rows.values() if r.get("wikidata")),
                          "with_codata_name": sum(1 for r in const_rows.values() if r.get("codata_name"))},
            "functions": {"distinct": len(funcs), "with_dlmf": sum(1 for r in func_rows.values() if r.get("dlmf"))},
            "formulas": {"count": len(formulas), "with_wikidata": 0,
                         "note": "Formulas themselves carry no Wikidata, Wikipedia or DLMF equation identifier: none "
                                 "can be derived with certainty from the records. Only constants and functions do."}},
        "qudt_match": {"same": "the QUDT unit is this very unit expression",
                       "equal": "the QUDT unit is the SI named unit equal to this expression; it does not say which "
                                "quantity is meant (a joule and a newton metre are the same unit)"},
        "units": unit_rows, "constants": const_rows, "functions": func_rows,
        "license": DATA_LICENCE["spdx"], "license_url": DATA_LICENCE["url"]}


# ---- JSON-LD ----------------------------------------------------------------------------------------------------------------

PERSON = {"@type": "Person", "name": AUTHOR["name"], "url": AUTHOR["url"]}
ORG = {"@type": "Organization", "@id": BASE + "#org", "name": "Stoodfast", "url": BASE, "founder": PERSON}
ORG_REF = {"@type": "Organization", "@id": BASE + "#org", "name": "Stoodfast", "url": BASE}
DATASET_ID = BASE + "formulas/#dataset"
CLAIMS_ID = BASE + "claims/#dataset"


def _ld(obj) -> str:
    """A JSON-LD script element; '<', '>' and '&' are written as escapes so data can never close the element."""
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{text}</script>'


def _download(name, path):
    return {"@type": "DataDownload", "name": name, "encodingFormat": "application/json", "contentUrl": BASE + path}


def ld_library(n: int, field_names: list[str], modified: str | None, brief: bool = False) -> dict:
    d = {"@type": "Dataset", "@id": DATASET_ID, "name": "Stoodfast formula library",
         "description": f"{n} science formulas in their exact form, each with the most exact everyday version on "
                        "record, its accuracy stated as proven, measured or reported, and its sources, symbols and units. "
                        f"{library.value_counts(library.pure_forms())['formulas_with_test_values']} of them carry test "
                        "values at exact inputs, each with how many digits are known and how. Checked by the open "
                        "referee Nullius.",
         "url": BASE + "formulas/", "license": DATA_LICENCE["url"], "isAccessibleForFree": True,
         "creator": PERSON, "publisher": ORG_REF}
    if brief:
        return d
    d.update({"identifier": BASE + "formulas/", "keywords": field_names, "inLanguage": "en",
              "creditText": DATA_LICENCE["attribution"],
              "includedInDataCatalog": {"@type": "DataCatalog", "@id": BASE + "#catalog", "name": "Stoodfast", "url": BASE},
              "distribution": [_download("Every formula in full", "formulas/all.json"),
                               _download("Catalogue: one short entry per formula", "formulas/catalog.json"),
                               _download("Compact index: id, title, fields, accuracy", "formulas/compact.json"),
                               _download("Relationships between formulas", "formulas/graph.json"),
                               _download("Lookup recipe and sharded indexes", "formulas/lookup.json"),
                               _download("Integrity manifest: SHA-256 of every data file", "manifest.json")]})
    if modified:
        d["dateModified"] = modified
        d["version"] = modified
    return d


def ld_claims(n: int, brief: bool = False) -> dict:
    d = {"@type": "Dataset", "@id": CLAIMS_ID, "name": "Stoodfast audited accuracy claims",
         "description": f"{n} published everyday formulas whose quoted accuracy was audited by proof: the proven worst "
                        "error of each over its stated range, the claim quoted for it, and the verdict.",
         "url": BASE + "findings/#proven-in-use", "license": DATA_LICENCE["url"], "isAccessibleForFree": True,
         "creator": PERSON, "publisher": ORG_REF}
    if not brief:
        d["distribution"] = [_download("Index of audits", "claims/index.json"),
                             _download("Every audit in full", "published-claims.json")]
    return d


def ld_formula(lib_fields: dict, v: dict, desc: str) -> dict:
    fid = v["id"]
    page = f"{BASE}formulas/{fid}.html"
    ident = v.get("identifier") or {}
    pd = (v.get("pure") or {}).get("exact_definition") or {}
    parts = []
    text, latex = (pd.get("text") or {}).get("target"), (pd.get("latex") or {}).get("target")
    t = (v.get("target") or v.get("_target") or {}).get("name")
    lhs = f"{t} = " if t else ""
    stated = kinds.statement_lines(v) if kinds.is_kind(v) else []
    if stated:                                          # a statement: its lines as text and as LaTeX, as the page shows them
        what = kinds.LABEL[v["kind"]]
        parts.append({"@type": "CreativeWork", "name": f"{what}, as text", "encodingFormat": "text/plain",
                      "text": "\n".join(l["text"] for l in stated)})
        if any(l.get("latex") for l in stated):
            parts.append({"@type": "CreativeWork", "name": f"{what}, as LaTeX", "encodingFormat": "application/x-latex",
                          "text": "\n".join(l["latex"] for l in stated if l.get("latex"))})
    elif text:
        parts.append({"@type": "CreativeWork", "name": "Exact definition, as text", "encodingFormat": "text/plain",
                      "text": lhs + text})
    elif (v.get("exact_definition") or {}).get("text"):
        parts.append({"@type": "CreativeWork", "name": "Exact definition, as text", "encodingFormat": "text/plain",
                      "text": v["exact_definition"]["text"]})
    if latex:
        parts.append({"@type": "CreativeWork", "name": "Exact definition, as LaTeX", "encodingFormat": "application/x-latex",
                      "text": latex})
    best = v.get("most_exact_formula")
    if best and best.get("expression") and len(best["expression"]) <= 400:
        parts.append({"@type": "CreativeWork", "name": "Most exact everyday formula on record: " + one_line(best.get("name")),
                      "encodingFormat": "text/plain", "text": lhs + best["expression"]})
    ids = [{"@type": "PropertyValue", "propertyID": "Stoodfast formula id", "value": fid},
           {"@type": "PropertyValue", "propertyID": "Stoodfast record version", "value": ident.get("record_version")}]
    if ident.get("fingerprint"):
        ids.append({"@type": "PropertyValue", "propertyID": "Nullius formula fingerprint", "value": ident["fingerprint"]})
    sources = [s for s in v.get("sources") or []] or [s.get("source") for s in v.get("lineage") or []
                                                      if isinstance(s, dict) and s.get("source")
                                                      and "to trace" not in str(s.get("source"))]
    fields = [lib_fields.get(f, f) for f in v.get("fields") or []]
    d = {"@context": "https://schema.org", "@type": "TechArticle", "@id": page + "#article", "url": page,
         "mainEntityOfPage": page, "headline": _cap(v["title"], 110), "name": v["title"], "description": desc,
         "identifier": ids, "inLanguage": "en", "isAccessibleForFree": True,
         "about": {"@type": "DefinedTerm", "@id": page + "#term", "name": v["title"], "termCode": fid,
                   "description": library.cap(one_line(v.get("computes"))), "url": page,
                   "inDefinedTermSet": BASE + "formulas/"},
         "articleSection": fields, "keywords": fields,
         "isPartOf": {"@type": "Dataset", "@id": DATASET_ID, "name": "Stoodfast formula library", "url": BASE + "formulas/"},
         "license": DATA_LICENCE["url"], "creditText": DATA_LICENCE["attribution"],
         "author": ORG_REF, "publisher": ORG_REF, "version": ident.get("record_version"),
         "encoding": {"@type": "MediaObject", "encodingFormat": "application/json", "contentUrl": f"{BASE}formulas/{fid}.json"}}
    if sources:
        d["isBasedOn"] = [{"@type": "CreativeWork", "name": _cap(s, 300)} for s in sources[:12]]
    if parts:
        d["hasPart"] = parts
    if kinds.is_kind(v):                                # what kind of entry it is, and the referee's own sentence on it
        d["genre"] = kinds.LABEL[v["kind"]]
        d["keywords"] = fields + [kinds.LABEL[v["kind"]]]
        d["abstract"] = one_line((v.get("status") or {}).get("summary"))
    if v.get("date_modified"):
        d["dateModified"] = v["date_modified"]
    return d


_NOT_A_CLAIM = ("no error claimed", "no figure claimed", "proven error supplied", "not judged")


def ld_claim(c: dict, desc: str) -> dict:
    page = c["page"]
    graph = [{"@type": "WebPage", "@id": page, "url": page, "name": c["name"] + ": audited accuracy",
              "description": desc, "isPartOf": {"@id": BASE + "#website"}, "license": DATA_LICENCE["url"],
              "about": ({"@id": c["library_formula"]["page"] + "#term"} if isinstance(c["library_formula"], dict)
                        else {"@type": "Thing", "name": c["name"]})}]
    sources = [{"@type": "CreativeWork", "name": _cap(x.get("source"), 300)} for x in c["claims_quoted"]
               if isinstance(x, dict) and x.get("source") and x.get("source") != "unverified"]
    for i, x in enumerate(c["verdicts"], 1):               # a ClaimReview only for a quoted accuracy claim with a verdict
        if not isinstance(x, dict) or not x.get("claim") or not x.get("verdict"):
            continue
        if str(x["verdict"]).lower().startswith(_NOT_A_CLAIM) or c["kind"] != "proven error bound":
            continue
        claim = {"@type": "Claim", "text": _cap(f'{c["name"]}: {x["claim"]}', 300)}
        # where the claim appears: only a source the verdict's own wording names (its first author), never all of them
        named = [s_ for s_ in sources if (m_ := re.match(r"[A-Z][A-Za-zà-ÿ]{3,}", s_["name"])) and m_.group(0) in x["claim"]]
        if named:
            claim["appearance"] = named[:3]
        graph.append({"@type": "ClaimReview", "@id": f"{page}#review-{i}", "url": page,
                      "claimReviewed": _cap(f'{c["name"]}: {x["claim"]}', 300), "itemReviewed": claim,
                      "reviewRating": {"@type": "Rating", "alternateName": _cap(x["verdict"], 120)},
                      "reviewBody": _cap(x.get("why") or "", 500), "author": ORG_REF, "license": DATA_LICENCE["url"]})
    return {"@context": "https://schema.org", "@graph": graph}


def ld_page(kind: str, url: str, name: str, desc: str, modified: str | None = None, about: dict | None = None) -> dict:
    d = {"@context": "https://schema.org", "@type": kind, "@id": url, "url": url, "name": name, "description": desc,
         "inLanguage": "en", "isPartOf": {"@type": "WebSite", "@id": BASE + "#website", "name": "Stoodfast", "url": BASE},
         "publisher": ORG_REF}
    if modified:
        d["dateModified"] = modified
    if about:
        d["about"] = about
    return d


# ---- head tags, sitemaps, robots, manifest -------------------------------------------------------------------------------

AI_CRAWLERS = ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot", "anthropic-ai",
               "Google-Extended", "GoogleOther", "PerplexityBot", "Perplexity-User", "CCBot", "Applebot-Extended",
               "Amazonbot", "meta-externalagent", "cohere-ai", "MistralAI-User", "DuckAssistBot", "YouBot", "Bytespider")
NO_INDEX = {"404.html", "ai-in-science/index.html"}        # the not-found page and a redirect stub: no canonical of their own
_TITLE = re.compile(r"<title>(.*?)</title>", re.S)
_DESC = re.compile(r'<meta name="description" content="(.*?)">', re.S)
OG_IMAGE = {"file": "og.png", "width": 1200, "height": 630,
            "alt": "Stoodfast: the formulas of science, exact and verified"}


def page_url(rel: str) -> str:
    return BASE + (rel[:-len("index.html")] if rel.endswith("index.html") else rel)


def head_tags(rel: str, page: str, ld: dict | None, kind: str = "website", image: bool = True) -> str:
    """The page with its canonical link, Open Graph and Twitter tags and JSON-LD added before </head>. The title and
    description are the page's own (already escaped); nothing is invented here."""
    if 'rel="canonical"' in page:
        return page
    url = page_url(rel)
    t, m = _TITLE.search(page), _DESC.search(page)
    title = t.group(1).strip() if t else "Stoodfast"
    desc = m.group(1).strip() if m else ""
    short = re.sub(r"\s+-\s+Stoodfast$", "", title)
    tags = (f'<link rel="canonical" href="{E(url)}">'
            f'<meta property="og:site_name" content="Stoodfast"><meta property="og:type" content="{kind}">'
            f'<meta property="og:title" content="{short}"><meta property="og:description" content="{desc}">'
            f'<meta property="og:url" content="{E(url)}">')
    if image:
        tags += (f'<meta property="og:image" content="{BASE}{OG_IMAGE["file"]}">'
                 f'<meta property="og:image:width" content="{OG_IMAGE["width"]}">'
                 f'<meta property="og:image:height" content="{OG_IMAGE["height"]}">'
                 f'<meta property="og:image:alt" content="{E(OG_IMAGE["alt"])}">'
                 '<meta name="twitter:card" content="summary_large_image">'
                 f'<meta name="twitter:image" content="{BASE}{OG_IMAGE["file"]}">')
    else:
        tags += '<meta name="twitter:card" content="summary">'
    tags += f'<meta name="twitter:title" content="{short}"><meta name="twitter:description" content="{desc}">'
    if ld:
        tags += _ld(ld)
    return page.replace("</head>", tags + "</head>", 1)


def _meta(page: str) -> tuple[str, str]:
    t, m = _TITLE.search(page), _DESC.search(page)
    return (html.unescape(t.group(1).strip()) if t else "Stoodfast", html.unescape(m.group(1).strip()) if m else "")


def robots_txt() -> str:
    agents = "\n".join(f"User-agent: {a}" for a in AI_CRAWLERS)
    return ("# Stoodfast: every page and every data file is open to people, search engines and AI agents.\n"
            "User-agent: *\nAllow: /\n\n"
            "# AI crawlers and agents are welcome here, by name, so there is no doubt.\n"
            f"{agents}\nAllow: /\n\n"
            f"Sitemap: {BASE}sitemap.xml\n\n"
            f"# For agents: {BASE}llms.txt (how to look a formula up) and {BASE}formulas/lookup.json\n"
            f"# Data licence: CC BY 4.0, credit \"{DATA_LICENCE['attribution']}\". Code: Apache 2.0.\n")


def write_sitemaps(out: Path, pages: dict) -> list[str]:
    """pages: site-relative html path -> lastmod (YYYY-MM-DD) or None. Writes sitemap.xml (an index) and the shards it
    lists under sitemaps/, at most PER_SITEMAP addresses each; returns the files written."""
    groups = {"pages": [], "formulas": [], "records": [], "claims": []}
    for rel in sorted(pages):
        top = rel.split("/")[0]
        key = "formulas" if top == "formulas" and rel not in ("formulas/index.html", "formulas/map.html") else \
            top if top in ("records", "claims") else "pages"
        groups[key].append(rel)
    d = out / "sitemaps"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir()
    written, index = [], []
    for key, rels in groups.items():
        for i in range(0, len(rels), PER_SITEMAP):
            chunk = rels[i:i + PER_SITEMAP]
            name = f"sitemaps/{key}-{i // PER_SITEMAP + 1}.xml"
            body = "".join(f"<url><loc>{E(page_url(r))}</loc>"
                           + (f"<lastmod>{E(pages[r])}</lastmod>" if pages[r] else "") + "</url>\n" for r in chunk)
            (out / name).write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "</urlset>\n")
            mods = [pages[r] for r in chunk if pages[r]]
            index.append((name, max(mods) if mods else None))
            written.append(name)
    (out / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<sitemap><loc>{BASE}{n}</loc>" + (f"<lastmod>{m}</lastmod>" if m else "") + "</sitemap>\n"
                  for n, m in index) + "</sitemapindex>\n")
    return ["sitemap.xml"] + written


def write_manifest(out: Path) -> dict:
    """manifest.json: every published data file (everything that is not an HTML page) with its size and SHA-256, so a
    copy fetched from anywhere can be checked against the release."""
    files = {}
    for p in sorted(out.rglob("*")):
        rel = p.relative_to(out).as_posix()
        if not p.is_file() or p.suffix == ".html" or rel == "manifest.json" or p.name.startswith("."):
            continue
        b = p.read_bytes()
        files[rel] = {"bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
    man = {"about": "Every data file Stoodfast publishes (JSON, text, citation and sitemap files; not the HTML pages), "
                    "with its size in bytes and its SHA-256. To check a file: sha256sum it and compare. Files that "
                    "carry the build time (stoodfast.json, findings.json) change with every build.",
           "base": BASE, "release": data_date(), "algorithm": "sha256",
           "license": DATA_LICENCE["spdx"], "license_url": DATA_LICENCE["url"], "attribution": DATA_LICENCE["attribution"],
           "code_license": CODE_LICENCE["spdx"], "count": len(files),
           "bytes": sum(f["bytes"] for f in files.values()), "files": files}
    (out / "manifest.json").write_text(_dump(man))
    return man


# ---- finish: called last by build.main -------------------------------------------------------------------------------------

def finish(out: Path, meta: dict, laws: list) -> dict:
    out = Path(out)
    full = json.loads((out / "formulas" / "all.json").read_text())
    formulas, lib_fields = full["formulas"], full["fields"]
    modified = data_date()
    summary = build_lookup(out, lib_fields, formulas)
    claims = build_claims(out)
    summary["claims"] = len(claims)

    # citations, licence, changelog, errata, vocabulary
    for fid, v in formulas.items():
        c = citation(v)
        (out / "formulas" / f"{fid}.bib").write_text(c["bibtex"])
        (out / "formulas" / f"{fid}.csl.json").write_text(_pretty([c["csl"]]))
    (out / "CITATION.cff").write_text(citation_cff(len(formulas)))
    (out / "LICENSE-DATA").write_text(licence_data())
    (out / "LICENSE-DATA.txt").write_text(licence_data())    # the same, with an extension a browser shows as text
    log = changelog()
    (out / "changelog.json").write_text(_pretty(log))
    (out / "changelog").mkdir(exist_ok=True)
    (out / "changelog" / "index.html").write_text(changelog_page(log))
    er = errata(formulas)
    (out / "errata.json").write_text(_pretty(er))
    (out / "errata").mkdir(exist_ok=True)
    (out / "errata" / "index.html").write_text(errata_page(er))
    (out / "privacy").mkdir(exist_ok=True)
    (out / "privacy" / "index.html").write_text(privacy_page())
    (out / "vocab.json").write_text(_pretty(vocab_file(formulas)))
    og = ROOT / "site" / OG_IMAGE["file"]
    has_image = og.exists()
    if has_image:
        shutil.copyfile(og, out / OG_IMAGE["file"])
    if (ROOT / "site" / "og.svg").exists():
        shutil.copyfile(ROOT / "site" / "og.svg", out / "og.svg")
    # files served as they are: the connector's server card (.well-known/), the OpenAPI description, the icons
    static = ROOT / "site" / "static"
    if static.is_dir():
        shutil.copytree(static, out, dirs_exist_ok=True)

    # canonical link, Open Graph, Twitter card and JSON-LD on every page; the sitemap lists exactly those pages
    field_names = sorted(lib_fields[f] for f in {f for v in formulas.values() for f in v["fields"]})
    law_by_page = {f'records/{x["pack"]}/{x["id"]}-{x["fingerprint"][:8]}.html': x for x in laws}
    a = audits()
    pages = {}
    try:
        ai_items = json.loads((out / "ai-science.json").read_text()).get("items") or []
    except (OSError, ValueError):
        ai_items = []
    ai_date = max((str(x.get("date"))[:10] for x in ai_items if isinstance(x, dict)
                   and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(x.get("date"))[:10])), default=None)
    for p in sorted(out.rglob("*.html")):
        rel = p.relative_to(out).as_posix()
        if rel in NO_INDEX:
            continue
        page = p.read_text()
        name, desc = _meta(page)
        url, kind, lastmod = page_url(rel), "website", modified
        bits = rel.split("/")
        if rel == "index.html":
            ld = {"@context": "https://schema.org", "@graph": [
                {"@type": "WebSite", "@id": BASE + "#website", "url": BASE, "name": "Stoodfast", "description": desc,
                 "inLanguage": "en", "publisher": {"@id": BASE + "#org"}, "license": DATA_LICENCE["url"]},
                ORG,
                {"@type": "DataCatalog", "@id": BASE + "#catalog", "name": "Stoodfast", "url": BASE,
                 "description": "The formulas of science, exact and verified, for people and agents.",
                 "license": DATA_LICENCE["url"], "creator": PERSON,
                 "dataset": [ld_library(len(formulas), field_names, modified, brief=True), ld_claims(len(claims), brief=True)]}]}
        elif rel == "formulas/index.html":
            ld = {"@context": "https://schema.org", **ld_library(len(formulas), field_names, modified)}
        elif bits[0] == "formulas" and len(bits) == 2 and bits[1][:-5] in formulas:
            v = formulas[bits[1][:-5]]
            ld, kind, lastmod = ld_formula(lib_fields, v, desc), "article", v.get("date_modified")
        elif bits[0] == "claims" and len(bits) == 2 and bits[1][:-5] in a["claims"]:
            ld, kind = ld_claim(a["claims"][bits[1][:-5]], desc), "article"
            lastmod = file_dates().get("site/published-claims.json")
        elif rel in law_by_page:
            x = law_by_page[rel]
            lastmod = str(x.get("last") or "")[:10] or None
            about = {"@id": f'{BASE}formulas/{x["pack"]}.html#term'} if x["pack"] in formulas else None
            ld = ld_page("WebPage", url, name, desc, lastmod, about)
        elif rel == "findings/index.html":
            ld = {"@context": "https://schema.org", "@graph": [
                {k: v_ for k, v_ in ld_page("CollectionPage", url, name, desc, modified).items() if k != "@context"},
                ld_claims(len(claims))]}
        elif rel == "ai-science/index.html":
            lastmod = ai_date
            ld = ld_page("CollectionPage", url, name, desc, lastmod)
        else:
            dated = bits[0] in ("changelog", "formulas", "contribute") or rel == "formulas/map.html"
            lastmod = modified if dated else (max((str(e.get("date") or "") for e in er["errata"]), default="") or None
                                              if bits[0] == "errata" else None)
            ld = ld_page("WebPage", url, name, desc, lastmod)
        p.write_text(head_tags(rel, page, ld, kind, has_image))
        pages[rel] = lastmod
    summary["pages"] = len(pages)
    summary["sitemaps"] = write_sitemaps(out, pages)
    (out / "robots.txt").write_text(robots_txt())
    summary["manifest_files"] = write_manifest(out)["count"]
    return summary


# ---- verify: the guarantees above, checked on a built site (tools/check_site.py runs this) ------------------------------

SHARD_DIRS = ("formulas/alpha", "formulas/fields", "formulas/symbols", "formulas/aliases", "formulas/keywords",
              "formulas/quantities", "claims")
SMALL_FILES = ("formulas/aliases.json", "formulas/quantities.json", "formulas/lookup.json", "llms.txt")
_LD_SCRIPT = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
_CANON = re.compile(r'<link rel="canonical" href="([^"]*)">')
_OG = ("og:title", "og:description", "og:url", "og:type", "twitter:card", "twitter:title")


def _fetch(out: Path, url: str):
    """What a web fetch of a Stoodfast address returns, read from the built site."""
    return json.loads((out / url[len(BASE):]).read_text())


def lookup(out: Path, kind: str, term: str) -> list:
    """Look a name ('aliases') or a word ('keywords') up exactly as llms.txt tells an agent to, using only the files
    an agent would fetch: the shard for its first two letters, then the part whose range holds it."""
    term = norm(term)
    path = out / "formulas" / kind / f"{prefix(term)}.json"
    if not path.exists():
        return []
    doc = json.loads(path.read_text())
    key = "names" if kind == "aliases" else "words"
    if "parts" in doc:
        for part in doc["parts"]:
            if part["from"] <= term <= part["to"]:
                return _fetch(out, part["url"]).get(key, {}).get(term, [])
        return []
    return doc.get(key, {}).get(term, [])


def verify(out: Path) -> list[str]:
    """Every problem found in a built site with the guarantees this module makes; an empty list means all hold."""
    out, bad = Path(out), []
    formulas = json.loads((out / "formulas" / "all.json").read_text())["formulas"]

    # every page: one canonical link (its own address), Open Graph and Twitter tags, JSON-LD that parses
    pages, titles = set(), {}
    for p in sorted(out.rglob("*.html")):
        rel = p.relative_to(out).as_posix()
        if rel in NO_INDEX:
            continue
        pages.add(page_url(rel))
        text = p.read_text()
        head = text[:text.find("</head>")]
        canon = _CANON.findall(head)
        if canon != [page_url(rel)]:
            bad.append(f"{rel}: canonical link is {canon}, want one, {page_url(rel)}")
        for prop in _OG:
            if f'="{prop}" content="' not in head:
                bad.append(f"{rel}: no {prop} tag")
        t = _TITLE.search(head)
        if not t or not t.group(1).strip() or not (_DESC.search(head) and _DESC.search(head).group(1).strip()):
            bad.append(f"{rel}: no title or description")
        lds = _LD_SCRIPT.findall(head)
        if not lds:
            bad.append(f"{rel}: no JSON-LD")
        for raw in lds:
            try:
                ld = json.loads(raw)
            except ValueError as e:
                bad.append(f"{rel}: JSON-LD does not parse ({e})")
                continue
            if ld.get("@context") != "https://schema.org" or not (ld.get("@type") or ld.get("@graph")):
                bad.append(f"{rel}: JSON-LD has no schema.org context or type")
            bits = rel.split("/")
            if bits[0] == "formulas" and len(bits) == 2 and bits[1][:-5] in formulas:
                need = ("identifier", "name", "description", "about", "license", "isPartOf", "hasPart")
                if ld.get("@type") != "TechArticle" or any(not ld.get(k) for k in need):
                    bad.append(f"{rel}: formula JSON-LD lacks one of {need}")
                titles.setdefault(t.group(1) if t else "", []).append(rel)
            if rel == "formulas/index.html":
                for dist in ld.get("distribution") or [{}]:
                    if not (out / str(dist.get("contentUrl", ""))[len(BASE):]).is_file():
                        bad.append(f"{rel}: Dataset distribution {dist.get('contentUrl')} is not a published file")
            if rel == "index.html" and "DataCatalog" not in raw:
                bad.append("index.html: no DataCatalog in its JSON-LD")
            if bits[0] == "claims" and "ClaimReview" in raw:
                for node in ld.get("@graph", []):
                    if node.get("@type") == "ClaimReview" and not (node.get("claimReviewed") and node.get("itemReviewed")
                                                                   and (node.get("reviewRating") or {}).get("alternateName")):
                        bad.append(f"{rel}: a ClaimReview without its claim, its item or its rating")
    bad += [f"two formula pages share the title {t!r}: {r}" for t, r in titles.items() if len(r) > 1]

    # the sitemap lists every page, and only pages that exist
    listed = set()
    try:
        shards = re.findall(r"<loc>([^<]+)</loc>", (out / "sitemap.xml").read_text())
        for sh in shards:
            listed.update(html.unescape(u) for u in re.findall(r"<loc>([^<]+)</loc>", (out / sh[len(BASE):]).read_text()))
    except OSError as e:
        bad.append(f"sitemap: {e}")
    if listed != pages:
        bad.append(f"sitemap: {len(pages - listed)} pages missing ({sorted(pages - listed)[:3]}), "
                   f"{len(listed - pages)} listed that do not exist ({sorted(listed - pages)[:3]})")
    robots = (out / "robots.txt").read_text() if (out / "robots.txt").exists() else ""
    if f"Sitemap: {BASE}sitemap.xml" not in robots or "Disallow" in robots \
            or any(f"User-agent: {a}" not in robots for a in ("GPTBot", "ClaudeBot", "Google-Extended", "PerplexityBot", "CCBot")):
        bad.append("robots.txt: must allow all, name the sitemap and welcome the AI crawlers by name")

    # lookup shards: there, under the limit (a part may be over only if it holds a single row), parts all present
    for d in SHARD_DIRS:
        files = sorted((out / d).glob("*.json"))
        if not files:
            bad.append(f"{d}: no lookup files")
        for p in files:
            rel = p.relative_to(out).as_posix()
            doc = json.loads(p.read_text())
            rows = next((doc[k] for k in ("by_title", "formulas", "uses", "names", "words", "claims") if k in doc), None)
            if p.stat().st_size > LIMIT and not (rows is not None and len(rows) == 1):
                bad.append(f"{rel}: {p.stat().st_size} bytes, over the {LIMIT} promised")
            for part in doc.get("parts") or []:
                if not (out / part["url"][len(BASE):]).is_file():
                    bad.append(f"{rel}: part {part['url']} is missing")
    for rel in SMALL_FILES + tuple(f"formulas/{d}/index.json" for d in ("alpha", "fields", "symbols", "keywords")):
        if not (out / rel).is_file() or (out / rel).stat().st_size > (10_000 if rel == "llms.txt" else LIMIT):
            bad.append(f"{rel}: missing or over its size limit")
    ids = set()
    for p in (out / "formulas" / "alpha").glob("?.json"):
        ids.update(json.loads(p.read_text()).get("ids", []))
    if ids != set(formulas):
        bad.append(f"formulas/alpha: lists {len(ids)} ids, the library has {len(formulas)}")
    fields_ix = json.loads((out / "formulas" / "fields" / "index.json").read_text())["fields"]
    llms = (out / "llms.txt").read_text()
    for slug, f in fields_ix.items():
        if slug not in llms:
            bad.append(f"llms.txt: field slug {slug} is not listed")
        if f["count"] == 1 and not f.get("also_listed_under"):
            bad.append(f"formulas/fields/{slug}.json: a single-entry field that no larger field also lists")
    if "formulas/llms.txt" not in llms or "CC BY 4.0" not in llms:
        bad.append("llms.txt: must link formulas/llms.txt and state the data licence")

    # names resolve by the documented recipe: every formula by its own title and id, and the three named examples
    for name, want in (("blackbody", "blackbody"), ("Darcy", "colebrook-friction-factor"), ("Moody", "colebrook-friction-factor")):
        if want in formulas and want not in lookup(out, "aliases", name):
            bad.append(f"aliases: {name!r} does not find {want}")
    for fid in list(formulas)[::37]:
        if fid not in lookup(out, "aliases", formulas[fid]["title"]) or fid not in lookup(out, "aliases", fid):
            bad.append(f"aliases: {fid} is not found by its own title and id")
        word = max(_WORD.findall(norm(formulas[fid]["title"])), key=len, default="")
        if word and word not in _STOP and fid not in lookup(out, "keywords", word):
            listed_common = json.loads((out / "formulas" / "keywords" / "index.json").read_text())["common_words"]
            if word not in listed_common:
                bad.append(f"keywords: {fid} is not found by the word {word!r} of its title")

    # entries of mathematics and statistics: the engine's status word for word, never more than its level says
    bad += kinds.verify(out, formulas)

    # every formula record: the unified accuracy object, licence, identifier, citation files; audits attached
    a = audits()
    for fid, v in formulas.items():
        acc = v.get("accuracy")
        if not isinstance(acc, dict) or acc.get("status") not in STATUSES or acc.get("unit") != UNIT \
                or any(k not in acc for k in ("value", "percent_text", "range", "method", "evidence_url")):
            bad.append(f"formulas/{fid}.json: no unified accuracy object with an allowed status")
            continue
        lab = (v.get("provenance") or {}).get("claim_status") in (library.UNCONFIRMED, library.MACHINE_CHECKED)
        if (acc["status"] in (REPORTED, library.MACHINE_CHECKED)) != lab:
            bad.append(f"formulas/{fid}.json: accuracy status {acc['status']!r} disagrees with its provenance")
        if (acc["status"] == "proven") != (has_proven_bound(v) and not lab):
            bad.append(f"formulas/{fid}.json: accuracy says proven exactly when a certificate proves it; this one does not")
        if acc["status"] == "proven" and acc["value"] != v["proven_error_bound"]["bound"]:
            bad.append(f"formulas/{fid}.json: the proven value differs from the certificate's bound")
        if not safe_url(acc.get("evidence_url")):
            bad.append(f"formulas/{fid}.json: accuracy has no https evidence_url")
        if v.get("license") != DATA_LICENCE["spdx"] or not (v.get("identifier") or {}).get("record_version"):
            bad.append(f"formulas/{fid}.json: no licence or no record version")
        if json.loads((out / "formulas" / f"{fid}.json").read_text()).get("accuracy") != acc:
            bad.append(f"formulas/{fid}.json differs from its entry in all.json")
        if not (out / "formulas" / f"{fid}.bib").is_file() or not (out / "formulas" / f"{fid}.csl.json").is_file():
            bad.append(f"formulas/{fid}: no citation files")
        want = a["by_formula"].get(fid, [])
        got = {r.get("claim_id") for r in v.get("audited_everyday_formulas") or []}
        if set(want) != got:
            bad.append(f"formulas/{fid}.json: audited claims {sorted(want)} are not all attached (has {sorted(got)})")
        if want:
            page = (out / "formulas" / f"{fid}.html").read_text()
            raw = (out / "formulas" / f"{fid}.json").read_text()
            if "not yet judged" in page or "not yet judged" in raw:
                bad.append(f"formulas/{fid}: has audited everyday formulas and still says 'not yet judged'")
            if 'id="audited"' not in page or any(f"claims/{c}.html" not in page for c in want):
                bad.append(f"formulas/{fid}.html: does not show its audited everyday formulas")
            for r in v["audited_everyday_formulas"]:
                if (r.get("proven_worst_error") or {}).get("status") != "proven" or not r.get("verdict"):
                    bad.append(f"formulas/{fid}.json: audited formula {r.get('claim_id')} lacks its proven error or verdict")
    index = json.loads((out / "claims" / "index.json").read_text())
    index_ids = set(index.get("claims") or {})
    for part in index.get("parts") or []:
        index_ids |= set(_fetch(out, part["url"])["claims"])
    for cid in a["claims"]:
        if not (out / "claims" / f"{cid}.json").is_file() or not (out / "claims" / f"{cid}.html").is_file():
            bad.append(f"claims/{cid}: no JSON file or no page")
    if index_ids != set(a["claims"]):
        bad.append("claims/index.json does not list every audited claim")

    # the manifest: every data file, with the hash it really has
    man = json.loads((out / "manifest.json").read_text())
    on_disk = {p.relative_to(out).as_posix() for p in out.rglob("*")
               if p.is_file() and p.suffix != ".html" and p.name != "manifest.json" and not p.name.startswith(".")}
    if set(man["files"]) != on_disk:
        bad.append(f"manifest.json: lists {len(man['files'])} files, {len(on_disk)} are published")
    for rel, f in man["files"].items():
        p = out / rel
        if not p.is_file():
            continue
        b = p.read_bytes()
        if len(b) != f["bytes"] or hashlib.sha256(b).hexdigest() != f["sha256"]:
            bad.append(f"manifest.json: {rel} does not match its size or SHA-256")

    # the pages and files this module writes say nothing private and carry no negative status line
    forbidden = ("no users yet", "0 reviews", "not finished", "no contributions yet", "no corrections", "no errata",
                 "not yet audited", "stoodfast is in beta", "status: beta", "/users/", "/private/tmp")
    mine = [out / n for n in ("changelog/index.html", "errata/index.html", "privacy/index.html", "changelog.json", "errata.json", "vocab.json",
                              "CITATION.cff", "LICENSE-DATA", "robots.txt", "llms.txt", "formulas/lookup.json")]
    mine += sorted((out / "claims").glob("*"))
    for p in mine:
        if not p.is_file():
            bad.append(f"{p.relative_to(out).as_posix()}: not written")
            continue
        low = p.read_text().lower()
        bad += [f"{p.relative_to(out).as_posix()}: contains {w!r}" for w in forbidden
                if re.search(r"(?<![\d,.])" + re.escape(w), low)]
    return bad
