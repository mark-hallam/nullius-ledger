"""The Nullius formula library: one page and one JSON file per formula, a relationship map, and a plain-text guide
for AI agents. Built from site/library.json (curated: exact definitions, lineage, links) and the ledger (judged:
every formula on record and how accurate it is).

    python site/build.py _site      (builds the findings page and, through this module, _site/formulas/)
"""
from __future__ import annotations

import ast
import html
import json
import keyword
import math
import re
from pathlib import Path

from safety import DATA_NOTE, E, FIELD, LICENCE, check_id, clean, link, load_json, one_line, plain_stats, \
    pretty_math_prose, readable, safe_url, sanitize_mathml, spec_files
from figures import certificate_matches, has_proven_bound, pct, pct_up
from map_page import map_back, map_page as atlas_page, resting_on
import kinds

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/mark-hallam/nullius-ledger/blob/main/"
SITE = "https://stoodfast.com/"


# The accuracy status of an entry whose own formula is its definition: one constant, used wherever the status or its
# text is written, with one definition wherever the statuses are explained.
EXACT = "exact as written"
EXACT_MEANS = ("exact as written: the entry's formula is evaluated exactly as it is written, with no approximation "
               "error inside its own stated model; this says nothing about how well the model matches nature or "
               "another entry")


def cap(text):
    """First letter upper case, the rest as written (str.capitalize would lower 'Seebeck')."""
    return text[:1].upper() + text[1:]


def _load(path: Path):
    """A tracked data file, parsed and cleaned; one that does not parse stops the build, naming the file and line
    (a broken file must fail CI, never quietly drop a formula, a pure form or a certificate from the site)."""
    try:
        return load_json(path)
    except ValueError as e:
        raise SystemExit(f"refused: {Path(path).relative_to(ROOT)} is not valid JSON ({e})") from None


def _all_passed(checks) -> bool:
    """Every generated-form check passed, and there was at least one: no checks is not 'all passed'."""
    return isinstance(checks, list) and bool(checks) and all(isinstance(c, dict) and c.get("passed") is True
                                                             for c in checks)


NOT_CLOSED = ("integral(", "nsum(", "root(", "fermi(", "polylog(", "lambertw(")

# A formula whose equality or sharpness is a laboratory's own report, not a result the field has confirmed, says so
# wherever it appears: a banner at the top of its page, a label on its row, a field in its JSON. The spec carries it as
# "provenance": {"claim_status": ..., "lab": ..., "source": ..., "lean": {"present": ..., "covers": ...}, "note": ...}.
UNCONFIRMED = "reported by the authors, not independently confirmed"
# The lab's Lean proof was compiled by Stoodfast itself (it builds, proves the lab's own statement, standard axioms
# only): stronger than a report, still not a confirmation by mathematicians outside the lab.
MACHINE_CHECKED = "machine-checked by Stoodfast, awaiting outside review"
CLAIM_STATUSES = ("classical", UNCONFIRMED, MACHINE_CHECKED)


def provenance(spec) -> dict | None:
    """The spec's provenance block, reduced to the fields the site shows, or None if it has none. A claim_status the
    site does not know stops the build: an unconfirmed claim must never be shown as an ordinary entry by a typo."""
    pv = spec.get("provenance") if isinstance(spec, dict) else None
    if pv is None:
        return None
    if not isinstance(pv, dict) or pv.get("claim_status") not in CLAIM_STATUSES:
        raise SystemExit(f"refused: formula {str(spec.get('id'))[:60]!r} has a provenance block whose claim_status is "
                         f"not one of {CLAIM_STATUSES}")
    lean = pv.get("lean") if isinstance(pv.get("lean"), dict) else {}
    out = {"claim_status": pv["claim_status"], "lab": one_line(clean(str(pv.get("lab") or "")))[:80],
           "source": safe_url(pv.get("source")), "note": one_line(clean(str(pv.get("note") or "")))[:600],
           "lean": {"present": lean.get("present") is True,
                    "covers": one_line(clean(str(lean.get("covers") or "")))[:400],
                    "statement_file": safe_url(lean.get("statement_file")),
                    # what Stoodfast itself compiled, if anything: said in full, never as "confirmed"
                    "compiled_by_stoodfast": one_line(clean(str(lean.get("compiled_by_stoodfast") or "")))[:700]}}
    if out["claim_status"] == MACHINE_CHECKED and not (out["lean"]["present"] and out["lean"]["compiled_by_stoodfast"]):
        raise SystemExit(f"refused: formula {str(spec.get('id'))[:60]!r} is marked machine-checked by Stoodfast but "
                         "records no Lean proof that Stoodfast compiled")
    if out["claim_status"] in (UNCONFIRMED, MACHINE_CHECKED) and not out["lab"]:
        raise SystemExit(f"refused: formula {str(spec.get('id'))[:60]!r} is marked as an unconfirmed report but names "
                         "no lab")
    return out


def is_unconfirmed(v) -> bool:
    return ((v or {}).get("provenance") or {}).get("claim_status") in (UNCONFIRMED, MACHINE_CHECKED)


def claim_heading(v) -> str:
    """The words that name the status of such a formula, on its banner and its list row."""
    pv = v["provenance"]
    if pv.get("claim_status") == MACHINE_CHECKED:
        return f'Reported by {E(pv["lab"])}; machine-checked by Stoodfast, awaiting outside review'
    return f'Reported by {E(pv["lab"])}, not independently confirmed'


def claim_banner(v) -> str:
    """The banner at the top of the page of a formula whose claim is reported, not confirmed; empty otherwise."""
    if not is_unconfirmed(v):
        return ""
    pv = v["provenance"]
    lean = pv.get("lean") or {}
    covers = f' ({E(lean["covers"])})' if lean.get("covers") else ""
    if lean.get("present") and lean.get("compiled_by_stoodfast"):
        lean_text = (f'The lab published Lean code for it{covers}. {E(lean["compiled_by_stoodfast"])} No mathematician '
                     "outside the lab has confirmed the result yet.")
    elif lean.get("present"):
        lean_text = (f"The lab published Lean code for it{covers}; Stoodfast has not compiled it and nobody outside the "
                     "lab has confirmed the result.")
    else:
        lean_text = "The lab published no machine-checked proof for it."
    note = f'<p>{E(pv["note"])}</p>' if pv.get("note") else ""
    return ('<div class="claim" role="note" data-claim="unconfirmed">'
            f'<b>{claim_heading(v)}</b>{note}'
            f'<p>{lean_text} {link(pv.get("source"), "The lab&rsquo;s source &#x203A;")}</p></div>')


def claim_label(v) -> str:
    """The label on the library-list row of such a formula; empty otherwise."""
    return (f'<span class="claimtag">{claim_heading(v)}</span>'
            if is_unconfirmed(v) else "")


def require_banner(page: str, v) -> str:
    """The page, unless it is the page of an unconfirmed claim and does not carry the banner: then the build stops."""
    if is_unconfirmed(v) and claim_banner(v) not in page:
        raise SystemExit(f"refused: the page of {str(v.get('id'))[:60]!r} is an unconfirmed report by a lab and was "
                         "rendered without its banner")
    return page


def spec_entries(lib):
    """Formulas added as specs (library/specs/<field>/<id>.json, checked by the referee on every pull request), in the
    shape of the curated entries of library.json. Curated entries take priority."""
    out, where = {}, {}
    for p in spec_files(ROOT):
        d = _load(p)
        rel = p.relative_to(ROOT).as_posix()
        check_id(d.get("id"), "formula id", rel)
        if d["id"] in where:
            raise SystemExit(f"refused: formula id {d['id']!r} is used by two specs, {where[d['id']]} and {rel}; "
                             "each formula needs its own id")
        where[d["id"]] = rel
        if d["id"] in lib["formulas"]:                   # a curated entry of library.json takes priority, by design
            continue
        if kinds.kind_of(d, rel) != "formula":           # an identity, inequality, closed form, distribution, statistic
            out[d["id"]] = kinds.entry(d, REPO + rel)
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


# ---- test values -----------------------------------------------------------------------------------------------------
# Shape 2 (Nullius 0.20.0): the value at exactly the inputs printed, with how many of its digits are known and how. All
# the site says about a test value is worded here, so a page, a count and tools/check_site.py cannot disagree.

TEST_VALUES_VERSION = 2
MEANS = {"proven": "Proven: every step was done in ball arithmetic, which carries a guaranteed error bound. The true "
                   "value lies between the two numbers given.",
         "computed": "Computed: two separate computations, by different methods, agree on every digit shown."}


def forms_of(pf: dict) -> list[dict]:
    """Every form a pure file holds: the exact definition and each formula on record, or the statement."""
    return [f for f in [pf.get("exact_definition"), pf.get("statement"), *(pf.get("formulas_on_record") or [])]
            if isinstance(f, dict)]


def current(pf: dict, where: str = "") -> dict:
    """A pure file as the site reads and publishes it: what was measured at the earlier test inputs gives way to what
    is measured at the ones it prints. Each check in test_value_checks takes the place of the check of the same name,
    largest_error_at_test_points is dropped for largest_error_at_test_values, and all_checks_passed follows from the
    checks shown. Test values of any other shape stop the build: their digits belong to inputs nobody is shown."""
    for f in forms_of(pf):
        if f.get("test_values") and f.get("test_values_version") != TEST_VALUES_VERSION:
            raise SystemExit(f"refused: {where or pf.get('id')} has test values of shape "
                             f"{f.get('test_values_version')!r}; the site reads shape {TEST_VALUES_VERSION} (run "
                             "`nullius pure --values-only`)")
        f.pop("largest_error_at_test_points", None)
        now = {c["check"]: c for c in f.get("test_value_checks") or []}
        if now:
            f["checks"] = [now.get(c.get("check"), c) for c in f.get("checks") or []]
    if "all_checks_passed" in pf:
        pf["all_checks_passed"] = all(_all_passed(f.get("checks")) for f in forms_of(pf))
    return pf


def known(k: dict, digits: str = "digits") -> str:
    """How a test value is known, in words: 'proven to 30 digits' or 'computed, 27 digits'."""
    n, how = k.get(digits), k.get("certainty")
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 30 or how not in MEANS:
        raise SystemExit(f"refused: a test value is {str(how)[:40]!r} to {str(n)[:40]!r} digits; the site knows proven "
                         "and computed, from 1 to 30 digits")
    s = "" if n == 1 else "s"
    return f"proven to {n} digit{s}" if how == "proven" else f"computed, {n} digit{s}"


def enclosure(k: dict) -> str:
    """The two numbers the true value of a proven test value lies between, in words; empty for a computed one."""
    if k.get("certainty") != "proven":
        return ""
    lo, hi = k.get("lower"), k.get("upper")
    if not isinstance(lo, str) or not isinstance(hi, str):
        raise SystemExit("refused: a proven test value without the two numbers its true value lies between")
    return f"exactly {lo}" if lo == hi else f"between {lo} and {hi}"


def known_html(k: dict, digits: str = "digits") -> str:
    """How a value is known, and the enclosure of a proven one in small type under it."""
    enc = E(enclosure(k))
    if enc.startswith("between "):                       # each of the two numbers on a line of its own, one above the other
        lo, hi = enc[len("between "):].split(" and ")
        enc = f"between <span>{lo}</span> and <span>{hi}</span>"
    return f'<span class="known">{E(known(k, digits))}</span>' + (f'<span class="encl">{enc}</span>' if enc else "")


def means(how) -> str:
    """What the words proven and computed mean, for those of the two a table uses."""
    how = set(how)
    return " ".join(MEANS[k] for k in MEANS if k in how)


def value_counts(pures: dict) -> dict:
    """Every count of test values the site states, from the pure files it publishes (never typed by hand)."""
    forms = [forms_of(pf) for pf in pures.values() if "statement" not in pf]     # statements word their own (kinds.py)
    held = [t for fs in forms for f in fs for t in f.get("test_values") or []]
    n = lambda **w: sum(1 for t in held if all(t.get(k) == v for k, v in w.items()))     # noqa: E731
    comp = [t["digits"] for t in held if t["certainty"] == "computed"]
    return {"formulas_with_test_values": sum(1 for fs in forms if any(f.get("test_values") for f in fs)),
            "test_values": len(held), "proven": n(certainty="proven"),
            "proven_to_30_digits": n(certainty="proven", digits=30), "computed": len(comp),
            "computed_digits": [min(comp), max(comp)] if comp else None}


_PURES: dict = {}


def pure_forms():
    """The pure forms written by `nullius pure` (library/pure/<id>.json), as the site publishes them (current())."""
    if not _PURES:
        for p in sorted((ROOT / "library" / "pure").glob("*.json")):
            d = _load(p)
            if not isinstance(d, dict) or not isinstance(d.get("id"), str):
                raise SystemExit(f"refused: {p.relative_to(ROOT)} has no formula id")
            _PURES[d["id"]] = current(d, p.relative_to(ROOT).as_posix())
    return _PURES


def _pure_summary(pf):
    """What a page and an agent need from a pure form; the whole of it is published as formulas/pure/<id>.json."""
    if not pf:
        return None
    return {"fingerprint": pf["fingerprint"], "format": pf["format"], "text": pf["text"], "latex": pf["latex"],
            "mathml": pf["mathml"], "python": pf["python"], "symbols": pf["symbols"], "constants": pf["constants"],
            "functions": pf["functions"], "checks": pf.get("checks"), "test_values": (pf.get("test_values") or [])[:20],
            **{k: pf[k] for k in ("test_values_version", "test_value_checks", "python_digits") if k in pf}}


def connections():
    path = ROOT / "library" / "connections.jsonl"
    rows = []
    for n, l in enumerate(path.read_text().splitlines() if path.exists() else [], 1):
        if l.strip():
            try:
                rows.append(clean(json.loads(l)))
            except ValueError as e:
                raise SystemExit(f"refused: library/connections.jsonl line {n} is not valid JSON ({e})") from None
    return [r for r in rows if r.get("verdict") == "holds" and r.get("label") != "trivial"]


def entries(meta, by_pack):
    """The library entries, judged numbers filled in from the ledger."""
    lib = load_json(ROOT / "site" / "library.json")
    lean_ix = load_json(ROOT / "site" / "lean-links.json") if (ROOT / "site" / "lean-links.json").exists() else {}
    spec_checks, spec_known, spec_computes, spec_target, spec_notes, spec_prov = {}, {}, {}, {}, {}, {}
    for sp in spec_files(ROOT):
        d = _load(sp)
        if isinstance(d, dict) and isinstance(d.get("id"), str):     # spec_entries refuses one without a valid id
            c = d.get("_checked") or {}
            rev = c.get("review") or {}
            spec_known[d["id"]] = d.get("known_values") or []
            spec_computes[d["id"]] = d.get("computes") or ""
            spec_target[d["id"]] = d.get("target") or {}
            spec_notes[d["id"]] = d.get("notes") or ""
            spec_prov[d["id"]] = provenance(d)
            spec_checks[d["id"]] = {"author": c.get("author"), "reviewer": rev.get("by"), "review": rev.get("verdict"),
                                    "status": c.get("status"), "cross_check": c.get("cross_check"),
                                    "settled": c.get("settled"),
                                    "spec": REPO + sp.relative_to(ROOT).as_posix()}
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
        if kinds.is_kind(cur):                           # no exact definition and no candidates: a statement, a status
            out[fid] = kinds.record(fid, cur, p.get("title") or cur.get("title") or cap(cur["computes"]),
                                    p.get("plain") or cur.get("plain") or "",
                                    ({"repository": lean_ix["repository"], "commit": lean_ix["commit"],
                                      **lean_ix["specs"][fid]} if fid in lean_ix.get("specs", {}) else None), SITE)
            out[fid]["_target"] = spec_target.get(fid) or {}
            out[fid]["_notes"] = spec_notes.get(fid, "")
            if spec_prov.get(fid):
                out[fid]["provenance"] = spec_prov[fid]
            kinds.attach(out[fid], pure_forms().get(fid), f"{SITE}formulas/pure/{fid}.json")
            continue
        # most exact first; formulas judged against measurements (no exact answer to compare with) come after,
        # fewest tuned numbers first
        passed = sorted((x for x in items if x["survived"] and (x["error"] is None or math.isfinite(x["error"]))),
                        key=lambda x: (x["error"] is None, x["error"] or 0, x["tuned"]))
        use = [x for x in items if x["id"] in p.get("in_use", [])]
        use_best = min(use, key=lambda x: x["error"] if x["error"] is not None else math.inf) if use else None

        def law(x):
            data = ((x.get("_record") or {}).get("versions") or {}).get("data") or {}
            return {"id": x["id"], "fingerprint": x["fingerprint"], "name": x["name"], "expression": x["expression"],
                    # JSON has no infinity: a formula whose predictions are not finite on the data carries no
                    # number here; its text and reason say what happened.
                    "largest_error": x["error"] if x["error"] is None or math.isfinite(x["error"]) else None,
                    "data_hash": next(iter(data.values()), None), "survived": x["survived"],
                    "reason": readable(x.get("reason", "")),
                    "error_status": ("measured" if x["error"] is not None and math.isfinite(x["error"]) else
                                     "not finite on the data" if x["error"] is not None else "agrees with measurements"),
                    "error_unit": "relative fraction (multiply by 100 for percent)",
                    "error_kind": ("measured: the largest gap from the exact answer over the referee's 400-point grid"
                                   if x["error"] is not None else "agrees with measurements within their uncertainty"),
                    "largest_error_text": pct(x["error"]) if x["error"] is not None else
                    "within the measurements' uncertainty", "tuned_numbers": x["tuned_names"],
                    "label": x.get("kind") or ("matches the exact definition: no tuned numbers" if not x["tuned_names"] and x["error"] is not None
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
                                    and math.isfinite(use_best["error"]) and best["error"] is not None and best["error"] > 0 else None),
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
            "_target": spec_target.get(fid) or {},
            "_notes": spec_notes.get(fid, ""),
            "newness": (lit.get("note") or "Not yet traced back to the original derivations: until it is, nothing here "
                        "is claimed as new, only as more accurate."),
            "links": [], "page": f"{SITE}formulas/{fid}.html", "json": f"{SITE}formulas/{fid}.json",
        }
        if spec_prov.get(fid):          # classical, or a lab's report that nobody has confirmed: said in the JSON too
            out[fid]["provenance"] = spec_prov[fid]
    for fid, v in out.items():                           # a statistic and the distribution it is stated to follow
        dist = (v.get("statement") or {}).get("distribution") if kinds.is_kind(v) else None
        ref = dist.get("ref") if isinstance(dist, dict) else None
        if ref and ref in out and out[ref].get("kind") == "distribution":
            dist.update(in_library=True, title=out[ref]["title"], page=out[ref]["page"], json=out[ref]["json"])
            if not any(l_["from"] == fid and l_["to"] == ref for l_ in lib["links"]):
                lib["links"].append({"from": fid, "to": ref, "type": "follows",
                                     "note": ("under: " + dist["under"]) if dist.get("under") else ""})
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
              "error": (v.get("most_exact_formula") or {}).get("largest_error_text"),
              # an entry that is not a formula says which kind it is and how far it is established
              **({"entry_kind": v["kind"], "status": kinds.site_status(v), "status_text": kinds.short_status(v)}
                 if kinds.is_kind(v) else {})} for k, v in out.items()]
    nodes += [{"id": k, "title": v["title"], "kind": "piece", "field": "shared", "about": v["about"]}
              for k, v in lib["pieces"].items()]
    about = "Nodes are formulas and the shared mathematical pieces they are built on; links say how they relate."
    if any(kinds.is_kind(v) for v in out.values()):
        about += (" A node with entry_kind is an entry of mathematics or statistics (" + ", ".join(kinds.KINDS)
                  + "): its status is one of " + "; ".join(kinds.STATUSES) + ".")
    return {"about": about, **LICENCE, "fields": lib["fields"], "nodes": nodes, "links": lib["links"]}


CSS_EXTRA = """
.claim{border:1px solid #ecd9a6;background:#fff8e6;border-radius:12px;padding:0.75rem 1rem;margin:0 0 1.125rem}
.claim b{display:block}.claim p{margin:0.25rem 0 0;font-size:0.9375rem}
.claimtag{display:inline-block;width:fit-content;margin-top:0.25rem;font-size:0.75rem;color:#7c4a03;background:#fdf0cf;border-radius:999px;padding:0.0625rem 0.5rem}
@media (prefers-color-scheme:dark){.claim{background:#33290f;border-color:#6b5420}.claimtag{color:#fcd88a;background:#4a3a14}}
.crumbs{font-size:0.9375rem;margin:0 0 1.125rem}.eq{overflow-x:auto;margin:0.625rem 0;padding:0.5rem 0;max-width:100%}
.eq.wide{-webkit-mask-image:linear-gradient(90deg,#000 92%,transparent);mask-image:linear-gradient(90deg,#000 92%,transparent)}
.eq .tn{color:#c2410c;text-decoration:underline}@media (prefers-color-scheme:dark){.eq .tn{color:#fdba74}}
html{scroll-padding-top:4.25rem}.eq .plain{display:block;font-size:0.8125rem}
math{font-size:1.125rem}.chips{display:flex;gap:0.5rem;flex-wrap:wrap;margin:0.5rem 0 1.125rem}
.chip{font-size:0.8125rem;color:var(--mut);background:var(--card);border-radius:999px;padding:0.1875rem 0.625rem}
.search{width:100%;font:inherit;font-size:1.0625rem;min-height:2.75rem;padding:0.625rem 0.875rem;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--fg);margin:0 0 0.75rem}
.fbar{display:flex;flex-wrap:wrap;gap:0.5rem;align-items:center;margin:0 0 0.75rem}
.fsel{font:inherit;font-size:0.9375rem;min-height:2.75rem;padding:0.5rem 2rem 0.5rem 0.875rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--fg);cursor:pointer;max-width:100%}
.summary-strip{background:var(--card);border-radius:18px;padding:0.25rem min(1.25rem,4vw);margin:0 0 1.25rem}
.srow{display:grid;grid-template-columns:11rem minmax(0,1fr);gap:0.25rem 1rem;padding:0.625rem 0;border-top:1px solid var(--line);align-items:baseline;font-size:0.9375rem}
.srow:first-child{border-top:0}
.srow dt{color:var(--mut);font-weight:500;font-size:0.8125rem;margin:0}
.srow dd{margin:0;min-width:0;overflow-wrap:anywhere}
@media (max-width:40em){.srow{grid-template-columns:1fr;gap:0.125rem}}
.nums4{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1rem 1.25rem;margin:0.875rem 0 0.75rem}
@media (max-width:46em){.nums4{grid-template-columns:repeat(2,minmax(0,1fr))}}
.start-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(13rem,100%),1fr));gap:0.625rem;margin:0 0 1.25rem}
.start-strip a{display:flex;flex-direction:column;justify-content:center;min-height:2.75rem;background:var(--card);border-radius:14px;padding:0.75rem 1rem;color:var(--fg);text-decoration:none}
.start-strip a:hover{background:var(--line);text-decoration:none}
.start-strip b{font-size:0.9375rem;color:var(--acc)}.start-strip span{font-size:0.8125rem;color:var(--mut)}
.pager{display:flex;flex-wrap:wrap;gap:0.625rem;align-items:center;margin:0 0 1.875rem}
.pager button{font:inherit;font-size:0.9375rem;min-height:2.75rem;padding:0.5rem 1.125rem;border-radius:999px;border:1px solid var(--line);background:var(--bg);color:var(--acc);cursor:pointer}
.pager button:hover{background:var(--card)}
.list{background:var(--card);border-radius:16px;overflow:hidden;margin:0 0 1rem}
.row{display:flex;align-items:center;gap:0.875rem;padding:0.875rem 1.125rem;border-top:1px solid var(--line);color:var(--fg);text-decoration:none;min-height:3.25rem}
.row:first-child{border-top:0}.row:hover{background:var(--line);text-decoration:none}.row .t{flex:1;min-width:0}.row .t b{display:block;overflow-wrap:anywhere}
.row .t span{color:var(--mut);font-size:0.875rem;display:block;overflow-wrap:anywhere}.row .e{text-align:right;font-size:0.9375rem;color:var(--acc);white-space:nowrap}
.row .e span{display:block;color:var(--mut);font-size:0.75rem}.chev{color:var(--mut);font-size:1.25rem}
.box{background:var(--card);border-radius:18px;padding:min(1.25rem,4.5vw) min(1.375rem,4.5vw);margin:0 0 1.125rem;min-width:0;max-width:100%}.box h2,.box h3{margin-top:0}
.box h2{font-size:1.375rem;margin:0 0 0.5rem;letter-spacing:-.01em}
.parts{background:var(--bg);border:1px solid var(--line);border-radius:14px;padding:min(0.875rem,3.5vw) min(1rem,3.5vw);margin:0.75rem 0;min-width:0;max-width:100%}
.part{padding:0.5rem 0;border-top:1px solid var(--line);min-width:0;max-width:100%}.part:first-child{border-top:0;padding-top:0}.part:last-child{padding-bottom:0}
.part-lbl{font-size:0.8125rem;color:var(--mut);margin:0 0 0.125rem}
.part .eq{margin:0.125rem 0;padding:0.25rem 0}
table.r{width:100%;border-collapse:collapse;font-size:0.875rem}table.r td,table.r th{text-align:left;padding:0.5rem 0.375rem;border-top:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
table.r th{color:var(--mut);font-weight:500;border-top:0}
table.r td.sym{white-space:nowrap;font-size:1rem}
.known{display:block}.encl{display:block;color:var(--mut);font-size:0.6875rem;line-height:1.45;margin-top:0.125rem;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.encl span{display:block}
@media (min-width:40.01em){table.tv{table-layout:fixed}table.tv th:first-child{width:23%}table.tv th:last-child{width:41%}table.tvk th{white-space:nowrap;overflow-wrap:normal}table.tvk td.ex code{white-space:nowrap}}
@media (max-width:40em){table.tv .known{display:inline}}
@media (max-width:40em){
 table.r.stack thead,table.r.stack tr.hd{display:none}
 table.r.stack,table.r.stack tbody,table.r.stack tr,table.r.stack td{display:block;width:100%}
 table.r.stack tr{padding:0.625rem 0;border-top:1px solid var(--line)}
 table.r.stack tr:first-child{border-top:0}
 table.r.stack td{border:0;padding:0.125rem 0;white-space:normal}
 table.r.stack td[data-label]:before{content:attr(data-label) ": ";font-weight:600;color:var(--mut);font-size:0.8125rem}
 table.r.stack td.sym:before{display:none}
 table.r.stack td.sym{font-weight:600;font-size:1.0625rem;margin-bottom:0.125rem}
 .row{flex-wrap:wrap;gap:0.25rem 0.75rem}.row .e{text-align:left;white-space:normal}
 .chev{display:none}
}
code{font:0.8125rem ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere}
ul.l{padding-left:1.25rem}ul.l li{margin:0 0 0.5rem;overflow-wrap:anywhere}.hide{display:none}
"""


REVERSE = {"verified connection": "verified connection", "uses": "used by", "built on": "underlies", "limit of": "has as a limit", "same structure": "same structure as",
           "shared method": "shared method with", "extends": "extended by", "metal limit": "metal limit of",
           "semiconductor limit": "semiconductor limit of", "follows": "is the distribution of"}


def _shell(title, body, css, desc="", alt=""):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{E(title)}</title><meta name="description" '
            f'content="{E(desc)}">{alt}<style>{css}{CSS_EXTRA}</style></head><body><main>{body}<p class="note" style="margin-top:2.75rem">Stoodfast is the work of '
            f'Mark Hallam: more at <a href="https://markhallam.com.au" rel="author">markhallam.com.au</a>. A reference, '
            f'not professional advice. Licence: data <a rel="license" href="https://creativecommons.org/licenses/by/4.0/">'
            f'CC BY 4.0</a> (credit &ldquo;Stoodfast (stoodfast.com), by Mark Hallam&rdquo;), code Apache 2.0: '
            f'<a href="../agents/#licence">details</a>. <a href="../changelog/">Changelog</a> &middot; '
            f'<a href="../errata/">Errata</a>.</p></main></body></html>')


def index_page(lib, out, css):
    rows = ""
    fcounts, kcounts = {}, {}
    for fid, v in sorted(out.items(), key=lambda kv: kv[1]["title"]):
        for fld in v["fields"]:
            fcounts[fld] = fcounts.get(fld, 0) + 1
        kind = v["kind"] if kinds.is_kind(v) else "formula"
        kcounts[kind] = kcounts.get(kind, 0) + 1
        best = v.get("most_exact_formula")
        proven = (v.get("proven_error_bound") or {})
        if kind != "formula":                            # its status, in the site's words for the engine's level
            err = f'<span>{E(kinds.site_status(v))}</span>'
        elif has_proven_bound(v):
            err = f'&le; {E(pct_up(proven["bound"]))}<span>proven bound</span>'
        elif best and best["largest_error"] is not None:
            err = f'{E(best["largest_error_text"])}<span>largest error, measured</span>'
        elif best:
            err = '<span>matches the measurements</span>'
        elif (v.get("accuracy") or {}).get("status_note"):   # itself an approximation of another entry, or audited itself
            line = str(v["accuracy"].get("percent_text") or "").replace("<= ", "≤ ")
            head, sep, tail = line.partition(" against ")
            err = (f'{E(head)}<span>against {E(tail)}</span>' if sep and head.startswith("≤ ") else f'<span>{E(line)}</span>')
        elif v["exact_definition"].get("closed_form_exists"):
            err = f'<span>{E(EXACT)}</span>'
        elif v["exact_definition"].get("text", "").startswith("No exact"):
            err = '<span>open question</span>'
        else:
            err = f'<span>{E(EXACT)}, computed numerically</span>'

        pr = "1" if has_proven_bound(v) else ""
        cl = "1" if is_unconfirmed(v) else ""
        # a row that is not a formula says its kind: in an attribute for the Kind filter, in a label, in its search text
        kattr = f' data-kind="{E(kind)}"' if kind != "formula" else ""
        ktag = f'<span class="kindtag">{E(kinds.LABEL[kind])}</span>' if kind != "formula" else ""
        ktext = (" " + kinds.LABEL[kind]) if kind != "formula" else ""
        rows += (f'<a class="row" href="{E(fid)}.html" data-proven="{pr}" data-claim="{cl}"{kattr} data-fields="{E("|".join(v["fields"]))}" data-text="{E((v["title"] + " " + v["computes"] + ktext).lower())}">'
                 f'<div class="t"><b>{E(v["title"])}</b><span>{E(cap(v["computes"]))}</span>{ktag}{claim_label(v)}</div>'
                 f'<div class="e">{err}</div><div class="chev" aria-hidden="true">&#x203A;</div></a>')
    n_total = len(out)
    exact_means = EXACT_MEANS.split(": ", 1)[1]             # the one definition, as the legend prints it
    # The Kind filter, its script and its words are there only when the library holds more than formulas: a kind with
    # no entry is not offered, and a library of formulas alone reads as it always has.
    many = len(kcounts) > 1
    kind_sel = ('\n<select id="kind" class="fsel" aria-label="Filter by kind">'
                + f'<option value="">All kinds ({n_total:,})</option>'
                + "".join(f'<option value="{E(k)}">{E(kinds.LABEL[k])} ({kcounts[k]:,})</option>'
                          for k in kinds.ORDER if kcounts.get(k)) + '</select>') if many else ""
    kjs_decl = "const ks=document.getElementById('kind');let kd='';" if many else ""
    kjs_test = "&&(!kd||(r.dataset.kind||'formula')===kd)" if many else ""
    kjs_on = "ks.addEventListener('change',()=>{kd=ks.value;limit=PAGE;show()});\n" if many else ""
    kind_tags = ("; <b>proven identity</b> or <b>proven inequality</b> = Nullius holds its own proof of the statement; "
                 "<b>proven in part</b> = proven for a window of whole numbers, checked beyond it; <b>checked, not a "
                 "proof</b> = holds at every point checked, which is evidence and not a proof") if many else ""
    kind_css = ('<style>.kindtag{display:inline-block;width:fit-content;margin-top:0.25rem;font-size:0.75rem;'
                'color:var(--mut);border:1px solid var(--line);border-radius:999px;padding:0.0625rem 0.5rem}</style>') if many else ""
    n_proven = rows.count('data-proven="1"')
    n_claim = rows.count('data-claim="1"')
    claim_chip = (f'\n<button type="button" class="chipf" id="cf" aria-pressed="false">Reported, not confirmed '
                  f'({n_claim})</button>' if n_claim else "")
    used = sorted({f for v in out.values() for f in v["fields"]}, key=lambda f: lib["fields"][f].lower())
    found = [l_["connection"] for l_ in lib["links"] if l_.get("connection")]
    items = "".join(f'<li><b>{E(c.get("label", ""))}</b>: <a href="{E(c["a"])}.html">{E(out[c["a"]]["title"])}</a> and '
                    f'<a href="{E(c["b"])}.html">{E(out[c["b"]]["title"])}</a>. {E(c.get("statement", ""))}</li>'
                    for c in found if c["a"] in out and c["b"] in out)
    news = (f'<div class="box"><h2>Connections between formulas</h2><p>Each is an identity that holds to 50 digits at '
            'random points, then checked against the literature. A connection not found in print is a finding of its '
            f'own.</p><ul class="l">{items}</ul></div>') if items else ""
    opts = f'<option value="">All fields ({n_total:,})</option>' + "".join(
        f'<option value="{E(f)}">{E(lib["fields"][f])} ({fcounts.get(f, 0)})</option>' for f in used)
    body = f'''<p class="crumbs"><a href="../">Nullius</a></p>
<h1>Formula library</h1>
<p class="sub">The most exact formula on record for each problem, with its exact definition, where every piece comes from, and how it connects to other formulas. For people and AI agents.</p>
<div class="start-strip" aria-label="Start here">
<a href="../findings/"><b>Greatest findings &rsaquo;</b><span>New formulas beating what engineers use today</span></a>
<a href="../findings/#proven-in-use"><b>Proven everyday formulas &rsaquo;</b><span>Published formulas whose quoted accuracy was audited</span></a>
<a href="map.html"><b>Relationship map &rsaquo;</b><span>See how {n_total:,} formulas connect across {len(used)} fields</span></a>
</div>
<input class="search" id="q" type="search" placeholder="Search {n_total:,} formulas (try: Hall factor, pipe friction)" aria-label="Search formulas">
<div class="fbar">
<select id="field" class="fsel" aria-label="Filter by field">{opts}</select>{kind_sel}
<button type="button" class="chipf" id="pf" aria-pressed="false">Proven error bound ({n_proven})</button>{claim_chip}
</div>
<p id="count" class="note" aria-live="polite" style="margin:0 0 0.5rem"></p>
<p class="note" style="margin:0 0 0.75rem">Tags: <b>proven bound</b> = worst error proved over the whole range; <b>measured</b> = largest error on the 400-point test grid; <b>exact as written</b> = {E(exact_means)}; <b>computed numerically</b> = its definition is an integral, a sum or a root{kind_tags}.</p>
<div class="list" id="list">{rows}</div>
<div class="pager" id="pager"><button type="button" id="more">Show 50 more</button><button type="button" id="all">Show all</button></div>
<p id="none" class="note hide">No formula matches.</p>
<div class="box"><h2>How formulas connect</h2><p>Formulas share mathematical pieces: {resting_on(lib["links"], "fermi-dirac-integrals", out)} formulas in the library rest on the same Fermi&ndash;Dirac integrals, and the low-temperature resistance of a metal uses the same integral family as the glow of a hot object. Perfect one piece and every formula built on it can improve.</p><p><a href="map.html#fermi-dirac-integrals">Open the relationship map &#x203A;</a></p></div>
{news}<div class="box"><h2>For AI agents</h2><p>Find a formula with small files: <a href="lookup.json">lookup.json</a> says which to fetch (by title, another name, symbol, word, unit or field; each under 15 KB). Everything here is machine-readable: <a href="compact.json">compact.json</a> (lightweight id/title/field index), <a href="catalog.json">catalog.json</a> (full catalogue with error summaries), <a href="all.json">all.json</a> (every formula in full; also at index.json), <code>formulas/&lt;id&gt;.json</code> (one formula), <a href="graph.json">graph.json</a> (the relationships), and <a href="llms.txt">llms.txt</a> (how to use them). From a terminal: <code>nullius lookup hall-factor</code>.</p></div>
<p class="note">How to read an error: the largest gap between the formula and the exact answer anywhere on the referee&rsquo;s test grid. A tuned number is one chosen to fit rather than derived; each is listed. &ldquo;More accurate&rdquo; is never a claim to be new: a formula is called new only after it is traced back to the original derivations.</p>
<script>
const q=document.getElementById('q'),rows=[...document.querySelectorAll('.row')],sel=document.getElementById('field'),pf=document.getElementById('pf'),cnt=document.getElementById('count'),pager=document.getElementById('pager'),moreBtn=document.getElementById('more'),allBtn=document.getElementById('all'),none=document.getElementById('none');
const cf=document.getElementById('cf');{kjs_decl}const PAGE=50,TOTAL=rows.length;let f='',c=false,p=new URLSearchParams(location.search).get('proven')==='1',limit=PAGE,matched=[];
function show(){{const term=q.value.toLowerCase().trim();matched=[];rows.forEach(r=>{{const ok=(!f||r.dataset.fields.split('|').includes(f))&&(!p||r.dataset.proven==='1')&&(!c||r.dataset.claim==='1'){kjs_test}&&(!term||r.dataset.text.includes(term));if(ok)matched.push(r);r.classList.add('hide')}});
const shown=Math.min(matched.length,limit);for(let i=0;i<shown;i++)matched[i].classList.remove('hide');
none.classList.toggle('hide',matched.length>0);pf.setAttribute('aria-pressed',p);if(cf)cf.setAttribute('aria-pressed',c);
const rem=matched.length-shown;pager.classList.toggle('hide',rem<=0);
if(rem>0){{moreBtn.textContent='Show '+Math.min(PAGE,rem)+' more ('+rem.toLocaleString()+' remaining)';allBtn.textContent='Show all '+matched.length.toLocaleString()}}
cnt.textContent=matched.length===0?'0 of '+TOTAL.toLocaleString()+' formulas':(shown<matched.length?'Showing '+shown.toLocaleString()+' of '+matched.length.toLocaleString()+(matched.length<TOTAL?' matching':'')+' formulas':(matched.length<TOTAL?matched.length.toLocaleString()+' of '+TOTAL.toLocaleString()+' formulas':TOTAL.toLocaleString()+' formulas'))}}
pf.addEventListener('click',()=>{{p=!p;limit=PAGE;const u=new URL(location.href);if(p)u.searchParams.set('proven','1');else u.searchParams.delete('proven');history.replaceState(null,'',u);show()}});
if(cf)cf.addEventListener('click',()=>{{c=!c;limit=PAGE;show()}});
sel.addEventListener('change',()=>{{f=sel.value;limit=PAGE;show()}});
{kjs_on}q.addEventListener('input',()=>{{limit=PAGE;show()}});
q.addEventListener('keydown',e=>{{if(e.key==='Enter'&&matched.length===1){{e.preventDefault();location.href=matched[0].getAttribute('href')}}}});
moreBtn.addEventListener('click',()=>{{limit+=PAGE;show()}});
allBtn.addEventListener('click',()=>{{limit=TOTAL;show()}});
show();
</script>'''
    return _shell("Formula library - Stoodfast", body, css, "The most exact formula on record for each problem, for people and AI agents.",
                  '<link rel="alternate" type="application/json" href="catalog.json">' + kind_css)


def _law_row(fid: str, x: dict) -> str:
    tuned = ", ".join(x["tuned_numbers"]) or "none"
    rid = f"{fid}/{x['id']}"
    return (f'<tr><td data-label="Largest error">{E(x["largest_error_text"] or "")}</td>'
            f'<td data-label="Formula">{E(x["name"])}<br><span class="plain">{E(x["label"])}</span></td>'
            f'<td data-label="Tuned numbers">{E(tuned)}</td>'
            f'<td data-label="Verdict">{link(x["record"], "Record " + E(rid))}</td></tr>')


def _unify_mathml(m: str) -> str:
    """Use the same Unicode script F (ℱ) in MathML equations as in the symbols table."""
    return (m or "").replace('<mi mathvariant="script">F</mi>', '<mi>&#x2131;</mi>')


def _marked(pf: dict, tuned: list, title: str = "") -> tuple[str, list[str]]:
    """The typeset formula with its tuned numbers in orange, and its text form as the label screen readers speak.
    A decimal (0.705) and a fraction whose denominator is a multiple of 5 (51/5) are tuned wherever they are written,
    by the counting rule, so every place they appear is marked. A whole number or another fraction counted as tuned
    by hand (a switch steepness of 5, a centre of 3/2) is marked only where it is the one number of that value in the
    formula: when it also appears elsewhere (a tuned 5 beside the exact 5 of zeta(5)), the page cannot tell which
    one is tuned, so none is marked and it is returned in the second value, to be named in words instead."""
    m = _unify_mathml(sanitize_mathml((pf.get("mathml") or {}).get("target", ""), title))
    unmarked = []
    for t in tuned:
        p, _, q = str(t).partition("/")
        if not p.replace(".", "", 1).replace("-", "", 1).isdigit() or (q and not q.isdigit()):
            continue                                     # a declared constant is a symbol, not a written number
        mn = f"<mn>{p}</mn>"
        if q:
            find, put = f"<mfrac>{mn}<mn>{q}</mn></mfrac>", f'<mfrac class="tn">{mn}<mn>{q}</mn></mfrac>'
            everywhere = int(q) % 5 == 0
            alone = m.count(find) == 1 and m.count(mn) == 1 and m.count(f"<mn>{q}</mn>") == 1
        else:
            find, put = mn, f'<mn class="tn">{p}</mn>'
            everywhere = "." in p
            alone = m.count(find) == 1
        if find in m and (everywhere or alone):
            m = m.replace(find, put)
        elif find in m:
            unmarked.append(str(t))
    t = (pf.get("text") or {}).get("target", "")
    label = E(f"{title} = {t}" if title and t else t)
    return m.replace("<math ", f'<math aria-label="{label}" ', 1), unmarked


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
    if has_proven_bound(v):
        over = c.get("covers") or c.get("range") or {}
        where = "; ".join(_friendly(k, a, b) for k, (a, b) in over.items())
        return (f'<p><b>Proven bound:</b> never more than {pct_up(c["bound"])} off anywhere for {E(where)}, '
                f'a mathematical guarantee from ball arithmetic over {c.get("pieces") or 0:,} pieces of the range, not '
                f'a sample.</p>')
    if c.get("proven") is True:
        return '<p><b>Proven:</b> the formula is the exact definition itself.</p>'
    return f'<p class="note">Error bound not yet proven: {E(readable(c.get("reason") or ""))}. The largest error above is measured.</p>'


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
        rows += (f'<li><p><b>{E(cap(KIND_WORDS.get(l.get("kind"), l.get("kind") or "proved")))}.</b> {E(pretty_math_prose(l.get("proved") or ""))}</p>'
                 + (f'<p class="note">Assumed: {E(pretty_math_prose(l["assumed"]))}</p>' if l.get("assumed") else "")
                 + (f'<p class="note">Not proved here: {E(pretty_math_prose(l["not_proved"]))}</p>' if l.get("not_proved") else "")
                 + f'<p class="note">Theorems {names} in {link(base + str(l.get("lean_file") or ""), E(l.get("lean_file") or ""))}</p></li>')
    return (f'<div class="box"><h2>Proved in Lean</h2><p>Machine-checked in the '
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


def _latex_sym(name: str) -> str:
    """Format a symbol name for LaTeX LHS: 'r_H' -> 'r_H', 'Delta' -> '\\Delta', 'S' -> 'S'."""
    s = (name or "").strip()
    if not s:
        return ""
    if "_" in s:
        b, sub = s.split("_", 1)
        b_tex = ("\\" + b) if b in GREEK and b not in ("eps", "lam") else b
        s_tex = ("\\" + sub) if sub in GREEK and sub not in ("eps", "lam") else sub
        if len(s_tex) == 1 and not s_tex.startswith("\\"):
            return f"{b_tex}_{s_tex}"
        return f"{b_tex}_{{{s_tex}}}"
    if s in GREEK and s not in ("eps", "lam"):
        return "\\" + s
    return s


def _py_ident(name: str) -> str:
    s = (name or "").strip()
    if s and s.isidentifier() and not keyword.iskeyword(s):
        return s
    return "f"


def _copies(pf: dict, title: str, what: str, target_name: str = "") -> str:
    """Copy the form as LaTeX, Python or plain text, matching the rendered equation (including LHS like 'r_H = ')."""
    def joined(field, sep="\n"):
        parts = []
        uses_mp = False
        for k, val in (pf.get(field) or {}).items():
            if not val:
                continue
            raw_name = k.split(":", 1)[1] if k.startswith("input:") else target_name
            if field == "python":
                if "mp." in val:
                    uses_mp = True
                fn_id = _py_ident(raw_name)
                code = val
                if code.startswith("def f(") and fn_id != "f":
                    code = f"def {fn_id}(" + code[len("def f("):]
                hdr = f"# {raw_name}\n" if k.startswith("input:") else (f"# {title} ({raw_name})\n" if raw_name else f"# {title}\n")
                parts.append(hdr + code.rstrip())
            elif field == "latex":
                lhs = _latex_sym(raw_name)
                if lhs and not val.lstrip().startswith(lhs + " ="):
                    parts.append(f"{lhs} = {val}")
                else:
                    parts.append(val)
            else:
                lhs = (raw_name or "").strip()
                if lhs and not val.lstrip().startswith(lhs + " ="):
                    parts.append(f"{lhs} = {val}")
                else:
                    parts.append(val)
        body = ("\n\n" if field == "python" else sep).join(parts)
        if field == "python" and uses_mp and body:
            body = "import mpmath as mp\n\n" + body
        return body
    btns = [(f"Copy {what} as LaTeX", joined("latex"), "Copy LaTeX"),
            (f"Copy {what} as Python", joined("python"), "Copy Python"),
            (f"Copy {what} as text", joined("text"), "Copy text")]
    n = pf.get("python_digits")
    note = (f'<p class="note">The Python code gives at least {n} digit{"" if n == 1 else "s"} at every test value; the '
            'test values give more.</p>') if isinstance(n, int) and n < 30 else ""
    return '<div class="copies">' + "".join(_copy(a, b, c) for a, b, c in btns if b) + '</div>' + note


def master_note(pd: dict, fid: str, agree: str = "to agree with it to 40 digits") -> str:
    """The exact master's fingerprint, and what the checks of the forms generated from it found."""
    checks = pd.get("checks") or []
    own = f'<a href="pure/{E(fid)}.json">its JSON</a>'
    if not _all_passed(checks):
        k = sum(1 for c in checks if c.get("passed") is True)
        said = (f'Text, LaTeX, MathML and Python are generated from it, and {k} of the {len(checks)} checks on them pass: '
                f'{own} lists each check with its result. To copy the formula exactly, use the master in that file or '
                'the reference code.')
    elif (pd.get("python_digits") or 30) < 30:          # its code and its master share one routine: their agreement says little
        said = 'Text, LaTeX, MathML and Python are all generated from it, and checked to read back to it exactly.'
    else:
        said = ('Text, LaTeX, MathML and Python are all generated from it, and checked to read back to it exactly and '
                f'{agree}.')
    return (f'<p class="note">Exact master, fingerprint <code>{E(str(pd["fingerprint"])[:22])}&hellip;</code>. {said}</p>')


def test_values_table(pd: dict, fid: str) -> str:
    """The first test values of an exact definition: the inputs, the value, and how it is known."""
    tv = pd.get("test_values") or []
    if not tv:
        return ""
    rows, follows = "", []
    for t in tv[:5]:
        gives = ""
        for s, x in (t.get("inputs") or {}).items():     # an input given by the internal variable: known, not chosen
            if s not in follows:
                follows.append(s)
            k = t["inputs_known"][s]
            gives += f'<span class="encl" title="{E(enclosure(k))}">gives {E(s)} = {E(x)}, {E(known(k))}</span>'
        rows += (f'<tr><td data-label="At"><code>{E(", ".join(f"{a}={b}" for a, b in t["at"].items()))}</code>{gives}</td>'
                 f'<td data-label="Value"><code>{E(t["value"])}</code></td><td data-label="Known">{known_html(t)}</td></tr>')
    chosen = "Each input is the exact decimal shown" + (
        f" before &ldquo;gives&rdquo;; {E(' and '.join(follows))} {'is' if len(follows) == 1 else 'are'} computed from it"
        if follows else "") + "."
    head = "at (inputs in SI units)" if not follows else "at (the internal variable and the inputs chosen, in SI units)"
    return ('<details><summary>Test values to check any copy against</summary><table class="r stack tv"><thead>'
            f'<tr class="hd"><th>{head}</th><th>value</th><th>known</th></tr></thead><tbody>{rows}</tbody></table>'
            f'<p class="note">{chosen} {E(means(t["certainty"] for t in tv))} Zeros at the end of a value are left '
            f'off.</p><p class="note">{min(5, len(tv))} shown; all {len(tv)}: '
            f'<a href="pure/{E(fid)}.json">pure/{E(fid)}.json</a></p></details>')


def _unit(u: str) -> str:
    """'kg*m**2/(s**3*A*K)' -> 'kg·m²/(s³·A·K)'; '1' -> 'dimensionless'."""
    if not u or u.strip() == "1":
        return "dimensionless"
    sup = str.maketrans("0123456789-/", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻ᐟ")
    u = re.sub(r"\*\*\(?(-?\d+(?:/\d+)?)\)?", lambda m: m.group(1).translate(sup), u)
    return u.replace("*", "·")


DERIVED_UNITS = {
    "kg*m**2/(s**3*A*K)": "V/K",
    "kg*m**2/(s**3*A)": "V",
    "kg*m**2/s**2": "J",
    "kg*m**2/s**3": "W",
    "kg/(m*s**2)": "Pa",
    "kg*m/s**2": "N",
    "kg*m**2/(s**3*A**2)": "Ω",
    "kg*m**2/(s**2*A**2)": "H",
    "kg/(s**2*A)": "T",
    "s**4*A**2/(kg*m**2)": "F",
    "A*s": "C",
    "kg*m**2/(s**2*K)": "J/K",
    "kg*m/(s**3*K)": "W/(m·K)",
    "kg/(s**3*K)": "W/(m²·K)",
    "kg*m**2/(s**3*K)": "W/K",
    "s**3*A**2/(kg*m**3)": "S/m",
    "kg*m**3/(s**3*A**2)": "Ω·m",
    "kg/(m*s)": "Pa·s",
    "kg*m**2/(s**2*mol*K)": "J/(mol·K)",
    "kg*m**2/(s**2*mol)": "J/mol",
    "kg*m**2/(s**2*A)": "Wb",
    "kg**2*m**4/(s**6*A**2*K**2)": "V²/K²",
    "kg*m**4/(s**4*A**2*K**2)": "W·Ω/K²",
    "A*s**2/kg": "m²/(V·s)",
    "s**2*A/kg": "m²/(V·s)",
    "kg/(s**3*K**4)": "W/(m²·K⁴)",
}


def _unit_html(u: str) -> str:
    """Preferred SI unit, with SI base units in small type underneath when a derived unit name is clearer."""
    raw = (u or "").strip()
    if not raw or raw == "1":
        return "dimensionless"
    pretty = _unit(raw)
    derived = DERIVED_UNITS.get(raw.replace(" ", ""))
    if derived:
        return f'{E(derived)}<br><small class="plain">base SI: {E(pretty)}</small>'
    return E(pretty)


GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "eps": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "lam": "λ",
    "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}


def _sym_html(name: str) -> str:
    """Format a symbol name to match typeset math: 'eta' -> 'η', 'r_H' -> 'r_H' with subscript."""
    s = (name or "").strip()
    if s == "hbar":
        return "<i>&#x210F;</i>"
    if s == "euler_gamma":
        return "<i>&gamma;</i>"
    if s.startswith("zeta") and s[4:].isdigit():
        return f"&zeta;({E(s[4:])})"
    if "_" in s:
        base, sub = s.split("_", 1)
        b_txt = GREEK.get(base, base)
        s_txt = GREEK.get(sub, sub)
        b_html = E(b_txt) if base in GREEK and base[0].isupper() else f"<i>{E(b_txt)}</i>"
        return f"{b_html}<sub>{E(s_txt)}</sub>"
    if s in GREEK:
        return E(GREEK[s]) if s[0].isupper() or s == "pi" else f"<i>{E(GREEK[s])}</i>"
    if len(s) == 1 and s.isalpha():
        return f"<i>{E(s)}</i>"
    return f"<i>{E(s)}</i>"


# (html symbol, html meaning, html SI unit)
CONSTANT_INFO = {
    "k_B": ("<i>k</i><sub>B</sub>", "Boltzmann constant (1.380649 &times; 10<sup>&minus;23</sup>)",
            'J/K<br><small class="plain">base SI: kg&middot;m&sup2;/(s&sup2;&middot;K)</small>'),
    "e": ("<i>e</i>", "elementary charge (1.602176634 &times; 10<sup>&minus;19</sup>)",
          'C<br><small class="plain">base SI: A&middot;s</small>'),
    "h": ("<i>h</i>", "Planck constant (6.62607015 &times; 10<sup>&minus;34</sup>)",
          'J&middot;s<br><small class="plain">base SI: kg&middot;m&sup2;/s</small>'),
    "hbar": ("<i>&#x210F;</i>", "reduced Planck constant, <i>h</i>/(2&pi;) (1.054571817 &times; 10<sup>&minus;34</sup>)",
             'J&middot;s<br><small class="plain">base SI: kg&middot;m&sup2;/s</small>'),
    "c": ("<i>c</i>", "speed of light in vacuum (299,792,458)", "m/s"),
    "N_A": ("<i>N</i><sub>A</sub>", "Avogadro constant (6.02214076 &times; 10<sup>23</sup>)", "mol<sup>&minus;1</sup>"),
    "R": ("<i>R</i>", "molar gas constant (8.314462618)",
          'J/(mol&middot;K)<br><small class="plain">kg&middot;m&sup2;/(s&sup2;&middot;mol&middot;K)</small>'),
    "pi": ("&pi;", "ratio of circumference to diameter (3.14159265&hellip;)", "dimensionless"),
    "mu0": ("<i>&mu;</i><sub>0</sub>", "vacuum magnetic permeability (1.25663706 &times; 10<sup>&minus;6</sup>)",
            'H/m<br><small class="plain">kg&middot;m/(s&sup2;&middot;A&sup2;)</small>'),
    "mu_0": ("<i>&mu;</i><sub>0</sub>", "vacuum magnetic permeability (1.25663706 &times; 10<sup>&minus;6</sup>)",
             'H/m<br><small class="plain">kg&middot;m/(s&sup2;&middot;A&sup2;)</small>'),
    "epsilon0": ("<i>&epsilon;</i><sub>0</sub>", "vacuum electric permittivity (8.85418782 &times; 10<sup>&minus;12</sup>)",
                 'F/m<br><small class="plain">s<sup>4</sup>&middot;A&sup2;/(kg&middot;m&sup3;)</small>'),
    "epsilon_0": ("<i>&epsilon;</i><sub>0</sub>", "vacuum electric permittivity (8.85418782 &times; 10<sup>&minus;12</sup>)",
                  'F/m<br><small class="plain">s<sup>4</sup>&middot;A&sup2;/(kg&middot;m&sup3;)</small>'),
    "eps0": ("<i>&epsilon;</i><sub>0</sub>", "vacuum electric permittivity (8.85418782 &times; 10<sup>&minus;12</sup>)",
             'F/m<br><small class="plain">s<sup>4</sup>&middot;A&sup2;/(kg&middot;m&sup3;)</small>'),
    "G": ("<i>G</i>", "Newtonian constant of gravitation (6.67430 &times; 10<sup>&minus;11</sup>)",
          "m&sup3;/(kg&middot;s&sup2;)"),
    "m_e": ("<i>m</i><sub>e</sub>", "electron mass (9.10938371 &times; 10<sup>&minus;31</sup>)", "kg"),
    "m_p": ("<i>m</i><sub>p</sub>", "proton mass (1.67262192 &times; 10<sup>&minus;27</sup>)", "kg"),
    "m_n": ("<i>m</i><sub>n</sub>", "neutron mass (1.67492750 &times; 10<sup>&minus;27</sup>)", "kg"),
    "m_u": ("<i>m</i><sub>u</sub>", "atomic mass constant (1.66053907 &times; 10<sup>&minus;27</sup>)", "kg"),
    "u": ("<i>m</i><sub>u</sub>", "atomic mass constant (1.66053907 &times; 10<sup>&minus;27</sup>)", "kg"),
    "sigma_SB": ("<i>&sigma;</i><sub>SB</sub>", "Stefan&ndash;Boltzmann constant (5.67037442 &times; 10<sup>&minus;8</sup>)",
                 'W/(m&sup2;&middot;K<sup>4</sup>)<br><small class="plain">kg/(s&sup3;&middot;K<sup>4</sup>)</small>'),
    "F": ("<i>F</i>", "Faraday constant (96,485.3321)", 'C/mol<br><small class="plain">A&middot;s/mol</small>'),
    "g": ("<i>g</i><sub>0</sub>", "standard acceleration of gravity (9.80665)", "m/s&sup2;"),
    "g_0": ("<i>g</i><sub>0</sub>", "standard acceleration of gravity (9.80665)", "m/s&sup2;"),
    "g0": ("<i>g</i><sub>0</sub>", "standard acceleration of gravity (9.80665)", "m/s&sup2;"),
    "g_n": ("<i>g</i><sub>n</sub>", "standard acceleration of gravity (9.80665)", "m/s&sup2;"),
    "a_0": ("<i>a</i><sub>0</sub>", "Bohr radius (5.29177211 &times; 10<sup>&minus;11</sup>)", "m"),
    "a0": ("<i>a</i><sub>0</sub>", "Bohr radius (5.29177211 &times; 10<sup>&minus;11</sup>)", "m"),
    "alpha": ("<i>&alpha;</i>", "fine-structure constant (&approx; 1/137.036)", "dimensionless"),
    "mu_B": ("<i>&mu;</i><sub>B</sub>", "Bohr magneton (9.27401007 &times; 10<sup>&minus;24</sup>)", "J/T"),
    "mu_N": ("<i>&mu;</i><sub>N</sub>", "nuclear magneton (5.05078375 &times; 10<sup>&minus;27</sup>)", "J/T"),
    "R_inf": ("<i>R</i><sub>&infin;</sub>", "Rydberg constant (1.09737316 &times; 10<sup>7</sup>)", "m<sup>&minus;1</sup>"),
    "R_infty": ("<i>R</i><sub>&infin;</sub>", "Rydberg constant (1.09737316 &times; 10<sup>7</sup>)", "m<sup>&minus;1</sup>"),
    "M_sun": ("<i>M</i><sub>&#x2609;</sub>", "solar mass (1.98847 &times; 10<sup>30</sup>)", "kg"),
    "L_sun": ("<i>L</i><sub>&#x2609;</sub>", "solar luminosity (3.828 &times; 10<sup>26</sup>)", "W"),
    "R_sun": ("<i>R</i><sub>&#x2609;</sub>", "solar radius (6.957 &times; 10<sup>8</sup>)", "m"),
    "AU": ("AU", "astronomical unit (1.495978707 &times; 10<sup>11</sup>)", "m"),
    "pc": ("pc", "parsec (3.08567758 &times; 10<sup>16</sup>)", "m"),
    "euler_gamma": ("<i>&gamma;</i>", "Euler&rsquo;s constant (0.57721566&hellip;)", "dimensionless"),
    "zeta3": ("&zeta;(3)", "Riemann zeta at 3 (1.20205690&hellip;)", "dimensionless"),
    "zeta5": ("&zeta;(5)", "Riemann zeta at 5 (1.03692776&hellip;)", "dimensionless"),
    "zeta7": ("&zeta;(7)", "Riemann zeta at 7 (1.00834928&hellip;)", "dimensionless"),
    "zeta9": ("&zeta;(9)", "Riemann zeta at 9 (1.00200839&hellip;)", "dimensionless"),
    "zeta11": ("&zeta;(11)", "Riemann zeta at 11 (1.00049419&hellip;)", "dimensionless"),
    "e_math": ("e", "Euler&rsquo;s number (2.71828183&hellip;)", "dimensionless"),
    "E_euler": ("e", "Euler&rsquo;s number (2.71828183&hellip;)", "dimensionless"),
    "phi_gold": ("&phi;", "golden ratio (1.61803399&hellip;)", "dimensionless"),
    "R_H": ("<i>R</i><sub>H</sub>", "Rydberg constant for hydrogen", "m<sup>&minus;1</sup>"),
    "c_1": ("<i>c</i><sub>1</sub>", "first radiation constant, 2&pi;<i>h</i><i>c</i>&sup2;", "W&middot;m&sup2;"),
    "c_2": ("<i>c</i><sub>2</sub>", "second radiation constant, <i>h</i><i>c</i>/<i>k</i><sub>B</sub>", "m&middot;K"),
    "Phi_0": ("&Phi;<sub>0</sub>", "magnetic flux quantum, <i>h</i>/(2<i>e</i>)", "Wb"),
    "G_0": ("<i>G</i><sub>0</sub>", "conductance quantum, 2<i>e</i>&sup2;/<i>h</i>", "S"),
    "R_K": ("<i>R</i><sub>K</sub>", "von Klitzing constant, <i>h</i>/<i>e</i>&sup2;", "&Omega;"),
    "Z_0": ("<i>Z</i><sub>0</sub>", "characteristic impedance of vacuum", "&Omega;"),
}

CONSTANT_NAMES = {k: v[1] for k, v in CONSTANT_INFO.items()}


def _fn_row(k: str, desc: str) -> str:
    """Format a function row in the symbols table cleanly, matching typeset equations (no raw 'fermi' or 'oo')."""
    if k == "fermi":
        sym = "&#x2131;<sub><i>j</i></sub>(<i>&eta;</i>)"
        meaning = ("&#x222B;<sub>0</sub><sup>&infin;</sup> <i>x</i><sup><i>j</i></sup> / (1 + exp(<i>x</i> &minus; <i>&eta;</i>)) d<i>x</i> "
                   "(complete Fermi&ndash;Dirac integral, without the 1/&Gamma;(<i>j</i>+1) normalisation)")
        return (f'<tr><td class="sym" data-label="Symbol">{sym}</td>'
                f'<td data-label="Meaning">{meaning}</td>'
                f'<td data-label="Unit (SI)">dimensionless</td></tr>')
    fn_syms = {
        "besselk0": "<i>K</i><sub>0</sub>(<i>x</i>)",
        "besselk1": "<i>K</i><sub>1</sub>(<i>x</i>)",
        "besselj0": "<i>J</i><sub>0</sub>(<i>x</i>)",
        "besselj1": "<i>J</i><sub>1</sub>(<i>x</i>)",
        "besseli0": "<i>I</i><sub>0</sub>(<i>x</i>)",
        "besseli1": "<i>I</i><sub>1</sub>(<i>x</i>)",
        "polylog": "Li<sub><i>s</i></sub>(<i>z</i>)",
        "lambertw": "<i>W</i>(<i>x</i>)",
        "erf": "erf(<i>x</i>)",
        "erfc": "erfc(<i>x</i>)",
        "gamma": "&Gamma;(<i>x</i>)",
        "digamma": "&psi;(<i>x</i>)",
        "zeta": "&zeta;(<i>s</i>)",
        "ellipk": "<i>K</i>(<i>m</i>)",
        "ellipe": "<i>E</i>(<i>m</i>)",
    }
    sym = fn_syms.get(k, f"<code>{E(k)}</code>")
    d = str(desc or "")
    d = re.sub(r"\bintegral from 0 to oo of\b", "∫₀^∞", d)
    d = re.sub(r"\bfrom 0 to oo\b", "from 0 to ∞", d)
    d = re.sub(r"\bto oo\b", "to ∞", d)
    d = re.sub(r"\boo\b", "∞", d)
    d = re.sub(r"\beta\b", "η", d)
    return (f'<tr><td class="sym" data-label="Symbol">{sym}</td>'
            f'<td data-label="Meaning">{E(d)}</td>'
            f'<td data-label="Unit (SI)">dimensionless</td></tr>')


def _symbols(pf: dict, target: dict | None = None, notes: str = "", has_exp: bool = False) -> str:
    """A symbols-and-units table built from the pure form: output target, inputs/parameters, constants and functions."""
    rows = ""
    seen = set()
    if target and target.get("name"):
        tname = target["name"]
        seen.add(tname)
        tmean = target.get("meaning") or "output quantity"
        tunit = _unit_html(target.get("unit") or "1")
        rows += (f'<tr><td class="sym" data-label="Symbol">{_sym_html(tname)}</td>'
                 f'<td data-label="Meaning">{E(tmean)}</td>'
                 f'<td data-label="Unit (SI)">{tunit}</td></tr>')
    funcs = pf.get("functions") or {}
    consts = pf.get("constants") or []
    syms = pf.get("symbols") or {}
    uses_charge_e = "e" in consts or "e" in syms
    uses_euler_e = (
        has_exp
        or "fermi" in funcs
        or "exp(" in " ".join((pf.get("text") or {}).values())
        or 'mathvariant="normal">e<' in " ".join((pf.get("mathml") or {}).values())
    )
    for k, sym in syms.items():
        if k in seen:
            continue
        seen.add(k)
        r = sym.get("range")
        rng = f", from {r[0]:g} to {r[1]:g}" if isinstance(r, (list, tuple)) and len(r) == 2 and all(
            isinstance(x, (int, float)) for x in r) else ""
        meaning = (sym.get("meaning") or "").strip()
        if not meaning or meaning.lower() == "parameter":
            if k == "eta" and ("fermi" in funcs or "fermi" in notes.lower() or "chemical potential" in notes.lower()):
                meaning_html = ('reduced Fermi level (chemical potential), '
                                '(<i>E</i><sub>F</sub> &minus; <i>E</i><sub>c</sub>)/(<i>k</i><sub>B</sub><i>T</i>)'
                                + E(rng))
            else:
                meaning_html = E((meaning or "internal parameter") + rng)
        else:
            meaning_html = E(meaning + rng)
        rows += (f'<tr><td class="sym" data-label="Symbol">{_sym_html(k)}</td>'
                 f'<td data-label="Meaning">{meaning_html}</td>'
                 f'<td data-label="Unit (SI)">{_unit_html(sym.get("unit") or "")}</td></tr>')
    for k in consts:
        if k in seen:
            continue
        seen.add(k)
        info = CONSTANT_INFO.get(k)
        if info:
            csym, cmean, cunit = info
            if k == "e" and uses_euler_e:
                cmean = cmean + "; italic <i>e</i> is the elementary charge, not Euler&rsquo;s number"
        else:
            csym, cmean, cunit = _sym_html(k), "named constant", "dimensionless"
        rows += (f'<tr><td class="sym" data-label="Symbol">{csym}</td>'
                 f'<td data-label="Meaning">{cmean}</td>'
                 f'<td data-label="Unit (SI)">{cunit}</td></tr>')
    if uses_charge_e and uses_euler_e and "e_math" not in seen and "E_euler" not in seen:
        rows += ('<tr><td class="sym" data-label="Symbol">exp(&middot;) / <span style="font-style:normal">e</span></td>'
                 '<td data-label="Meaning">Euler&rsquo;s number (2.71828183&hellip;), written as <code>exp(&hellip;)</code> or upright e to distinguish it from the elementary charge <i>e</i></td>'
                 '<td data-label="Unit (SI)">dimensionless</td></tr>')
    for k, d in funcs.items():
        rows += _fn_row(k, d)
    if not rows:
        return ""
    return (f'<h3 style="margin:1.125rem 0 0.375rem;font-size:1.0625rem">Symbols and units</h3>'
            f'<table class="r stack"><thead><tr class="hd"><th>Symbol</th><th>Meaning</th><th>Unit (SI)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')


# ---- named-parts rendering for long everyday formulas ----------------------------------------------------------------

def _ast_const_val(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    return None


def _ast_is_one(node) -> bool:
    v = _ast_const_val(node)
    return v == 1


def _ast_eq(a, b) -> bool:
    return ast.dump(a) == ast.dump(b)


def _ast_sub_var(node, target_dump: str, replacement: str):
    """Replace every subtree matching target_dump with ast.Name(id=replacement)."""
    if ast.dump(node) == target_dump:
        return ast.Name(id=replacement, ctx=ast.Load())
    if isinstance(node, ast.BinOp):
        return ast.BinOp(
            left=_ast_sub_var(node.left, target_dump, replacement),
            op=node.op,
            right=_ast_sub_var(node.right, target_dump, replacement),
        )
    if isinstance(node, ast.UnaryOp):
        return ast.UnaryOp(op=node.op, operand=_ast_sub_var(node.operand, target_dump, replacement))
    if isinstance(node, ast.Call):
        return ast.Call(
            func=node.func,
            args=[_ast_sub_var(a, target_dump, replacement) for a in node.args],
            keywords=node.keywords,
        )
    return node


def _ast_count_dump(node, target_dump: str) -> int:
    if ast.dump(node) == target_dump:
        return 1
    total = 0
    for child in ast.iter_child_nodes(node):
        total += _ast_count_dump(child, target_dump)
    return total


def _num_token(v) -> str:
    if isinstance(v, int):
        return str(v)
    return repr(v)


def _is_tuned_frac(p_node, q_node, tuned_set: set[str], tuned_counts: dict[str, int]) -> str | None:
    pv, qv = _ast_const_val(p_node), _ast_const_val(q_node)
    if isinstance(pv, int) and isinstance(qv, int):
        tok = f"{pv}/{qv}"
        if tok in tuned_set and (qv % 5 == 0 or tuned_counts.get(tok, 0) == 1):
            return tok
    return None


def _ast_to_mml(node, tuned_set: set[str], tuned_counts: dict[str, int], prec: int = 0, use_exp_fn: bool = False) -> str:
    """Render a Python math AST node to clean presentation MathML, keeping tuned numbers highlighted."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        s = _num_token(node.value)
        is_dec = "." in s
        mark = s in tuned_set and (is_dec or tuned_counts.get(s, 0) == 1)
        return f'<mn class="tn">{E(s)}</mn>' if mark else f"<mn>{E(s)}</mn>"
    if isinstance(node, ast.Name):
        n = node.id
        if n == "pi":
            return "<mi>&#x3C0;</mi>"
        if n == "euler_gamma":
            return "<mi>&#x3B3;</mi>"
        if n.startswith("zeta") and n[4:].isdigit():
            return f"<mrow><mi>&#x3B6;</mi><mo>(</mo><mn>{E(n[4:])}</mn><mo>)</mo></mrow>"
        if "_" in n:
            b, sub = n.split("_", 1)
            b_m = GREEK.get(b, b)
            s_m = GREEK.get(sub, sub)
            return f"<msub><mi>{E(b_m)}</mi><mi>{E(s_m)}</mi></msub>"
        if n in GREEK:
            return f"<mi>{E(GREEK[n])}</mi>"
        return f"<mi>{E(n)}</mi>"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _ast_to_mml(node.operand, tuned_set, tuned_counts, 3, use_exp_fn)
        return f"<mrow><mo>&#x2212;</mo>{inner}</mrow>"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and len(node.args) == 1:
        fn = node.func.id
        arg = node.args[0]
        if fn == "sqrt":
            return f"<msqrt>{_ast_to_mml(arg, tuned_set, tuned_counts, 0, use_exp_fn)}</msqrt>"
        if fn == "exp":
            arg_mml = _ast_to_mml(arg, tuned_set, tuned_counts, 0, use_exp_fn)
            if use_exp_fn:
                return f'<mrow><mi mathvariant="normal">exp</mi><mo>(</mo>{arg_mml}<mo>)</mo></mrow>'
            return f'<msup><mi mathvariant="normal">e</mi>{arg_mml}</msup>'
        if fn == "besselk0":
            return f"<mrow><msub><mi>K</mi><mn>0</mn></msub><mo>(</mo>{_ast_to_mml(arg, tuned_set, tuned_counts, 0, use_exp_fn)}<mo>)</mo></mrow>"
        if fn == "besselk1":
            return f"<mrow><msub><mi>K</mi><mn>1</mn></msub><mo>(</mo>{_ast_to_mml(arg, tuned_set, tuned_counts, 0, use_exp_fn)}<mo>)</mo></mrow>"
        if fn == "log":
            fn = "ln"
        return f'<mrow><mi mathvariant="normal">{E(fn)}</mi><mo>(</mo>{_ast_to_mml(arg, tuned_set, tuned_counts, 0, use_exp_fn)}<mo>)</mo></mrow>'
    if isinstance(node, ast.BinOp):
        op = node.op
        if isinstance(op, (ast.Add, ast.Sub)):
            # Flatten chains of +/- nicely
            def flatten_add(nd):
                if isinstance(nd, ast.BinOp) and isinstance(nd.op, ast.Add):
                    return flatten_add(nd.left) + [("+", nd.right)]
                if isinstance(nd, ast.BinOp) and isinstance(nd.op, ast.Sub):
                    return flatten_add(nd.left) + [("-", nd.right)]
                return [(None, nd)]
            terms = flatten_add(node)
            out = []
            for sign, t in terms:
                if sign is None:
                    out.append(_ast_to_mml(t, tuned_set, tuned_counts, 1, use_exp_fn))
                elif sign == "+":
                    if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.USub):
                        out.append("<mo>&#x2212;</mo>" + _ast_to_mml(t.operand, tuned_set, tuned_counts, 2, use_exp_fn))
                    else:
                        out.append("<mo>+</mo>" + _ast_to_mml(t, tuned_set, tuned_counts, 1, use_exp_fn))
                else:
                    out.append("<mo>&#x2212;</mo>" + _ast_to_mml(t, tuned_set, tuned_counts, 2, use_exp_fn))
            res = "<mrow>" + "".join(out) + "</mrow>"
            return f"<mrow><mo>(</mo>{res}<mo>)</mo></mrow>" if prec > 1 else res
        if isinstance(op, ast.Div):
            tf = _is_tuned_frac(node.left, node.right, tuned_set, tuned_counts)
            if tf:
                pv, qv = tf.split("/")
                return f'<mfrac class="tn"><mn>{E(pv)}</mn><mn>{E(qv)}</mn></mfrac>'
            num = _ast_to_mml(node.left, tuned_set, tuned_counts, 0, use_exp_fn)
            den = _ast_to_mml(node.right, tuned_set, tuned_counts, 0, use_exp_fn)
            return f"<mfrac>{num}{den}</mfrac>"
        if isinstance(op, ast.Mult):
            a = _ast_to_mml(node.left, tuned_set, tuned_counts, 2, use_exp_fn)
            b = _ast_to_mml(node.right, tuned_set, tuned_counts, 2, use_exp_fn)
            # Use explicit dot between two numbers or fractions; invisible times otherwise
            sep = "<mo>&#xB7;</mo>" if (
                isinstance(node.left, ast.BinOp) and isinstance(node.left.op, ast.Div)
                and isinstance(node.right, (ast.BinOp, ast.Call))
            ) else "<mo>&#x2062;</mo>"
            res = f"<mrow>{a}{sep}{b}</mrow>"
            return f"<mrow><mo>(</mo>{res}<mo>)</mo></mrow>" if prec > 2 else res
        if isinstance(op, ast.Pow):
            base = _ast_to_mml(node.left, tuned_set, tuned_counts, 4, use_exp_fn)
            if isinstance(node.left, (ast.BinOp, ast.UnaryOp)):
                base = f"<mrow><mo>(</mo>{_ast_to_mml(node.left, tuned_set, tuned_counts, 0, use_exp_fn)}<mo>)</mo></mrow>"
            exp_ = _ast_to_mml(node.right, tuned_set, tuned_counts, 0, use_exp_fn)
            return f"<msup>{base}{exp_}</msup>"
    return f"<mtext>{E(ast.unparse(node))}</mtext>"


def _count_tokens_in_ast(node, counts: dict[str, int]):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        s = _num_token(node.value)
        counts[s] = counts.get(s, 0) + 1
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        pv, qv = _ast_const_val(node.left), _ast_const_val(node.right)
        if isinstance(pv, int) and isinstance(qv, int):
            tok = f"{pv}/{qv}"
            counts[tok] = counts.get(tok, 0) + 1
    for c in ast.iter_child_nodes(node):
        _count_tokens_in_ast(c, counts)


def _match_blend(node):
    """Recognise B + (A - B)/(1 + D), w*A + (1 - w)*B, or ((1-u)/2)*A + ((1+u)/2)*B.
    Returns (A, B, w) AST nodes, or None."""
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)):
        return None
    L, R = node.left, node.right
    # Case 1: B + (A - B)/(1 + D)
    if isinstance(R, ast.BinOp) and isinstance(R.op, ast.Div):
        num, den = R.left, R.right
        if isinstance(num, ast.BinOp) and isinstance(num.op, ast.Sub) and _ast_eq(L, num.right):
            w = ast.BinOp(left=ast.Constant(1), op=ast.Div(), right=den)
            return num.left, L, w
    # Case 2: (A - B)/(1 + D) + B
    if isinstance(L, ast.BinOp) and isinstance(L.op, ast.Div):
        num, den = L.left, L.right
        if isinstance(num, ast.BinOp) and isinstance(num.op, ast.Sub) and _ast_eq(R, num.right):
            w = ast.BinOp(left=ast.Constant(1), op=ast.Div(), right=den)
            return num.left, R, w
    # Case 3: w * A + (1 - w) * B  (with nested multiplications on the left or right)
    def split_mul_lead(nd):
        if isinstance(nd, ast.BinOp) and isinstance(nd.op, ast.Mult):
            # Walk left-associative product a*b*c -> (a, b*c)
            factors = []
            cur = nd
            while isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Mult):
                factors.append(cur.right)
                cur = cur.left
            factors.append(cur)
            factors.reverse()
            rest = factors[1]
            for f in factors[2:]:
                rest = ast.BinOp(left=rest, op=ast.Mult(), right=f)
            return factors[0], rest
        return None
    ml, mr = split_mul_lead(L), split_mul_lead(R)
    if ml and mr:
        w1, A = ml
        w2, B = mr
        # w1 and 1 - w1
        if isinstance(w2, ast.BinOp) and isinstance(w2.op, ast.Sub) and _ast_is_one(w2.left) and _ast_eq(w1, w2.right):
            return A, B, w1
        # (1 - u)/2 and (1 + u)/2
        if (isinstance(w1, ast.BinOp) and isinstance(w1.op, ast.Div) and _ast_const_val(w1.right) == 2
                and isinstance(w2, ast.BinOp) and isinstance(w2.op, ast.Div) and _ast_const_val(w2.right) == 2
                and isinstance(w1.left, ast.BinOp) and isinstance(w1.left.op, ast.Sub) and _ast_is_one(w1.left.left)
                and isinstance(w2.left, ast.BinOp) and isinstance(w2.left.op, ast.Add) and _ast_is_one(w2.left.left)
                and _ast_eq(w1.left.right, w2.left.right)):
            return A, B, w1
    return None


def _mml_block(lhs_mml: str, rhs_mml: str, aria: str) -> str:
    m = sanitize_mathml(f'<math display="block"><mrow>{lhs_mml}<mo>=</mo>{rhs_mml}</mrow></math>', aria)
    return f'<div class="eq">{m.replace("<math ", f"<math aria-label=" + chr(34) + E(aria) + chr(34) + " ", 1)}</div>'


def _named_parts(expr: str, target_name: str, tuned: list[str], title: str) -> tuple[str, list[str]] | None:
    """For long everyday formulas, render named branches and switch as readable MathML parts.
    Returns (html, unmarked_tuned) or None if the formula is short or does not match a switched-branch pattern."""
    if not expr or len(expr) < 140:
        return None
    try:
        tree = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return None
    # If the formula uses 'e' as a symbol (elementary charge), render exp(...) as exp(...) so it is never confused with e
    use_exp_fn = any(isinstance(nd, ast.Name) and nd.id == "e" for nd in ast.walk(tree))

    # Substitute common repeated dimensionless combinations
    sub_var = None
    for cand_expr, sym_name, meaning in (
        ("S*e/k_B", "x", "reduced Seebeck coefficient"),
        ("Theta/T", "x", "dimensionless inverse temperature"),
        ("T/T_c", "t", "reduced temperature"),
        ("n/N_c", "p", "reduced carrier density"),
    ):
        cand_ast = ast.parse(cand_expr, mode="eval").body
        cdump = ast.dump(cand_ast)
        if _ast_count_dump(tree, cdump) >= 3:
            tree = _ast_sub_var(tree, cdump, sym_name)
            sub_var = (sym_name, cand_ast, meaning)
            # Also simplify T_c/T -> 1/t when t = T/T_c
            if cand_expr == "T/T_c":
                inv_dump = ast.dump(ast.parse("T_c/T", mode="eval").body)
                tree = _ast_sub_var(tree, inv_dump, "__inv_t__")
                # Replace __inv_t__ with 1/t
                def _fix_inv(nd):
                    if isinstance(nd, ast.Name) and nd.id == "__inv_t__":
                        return ast.BinOp(left=ast.Constant(1), op=ast.Div(), right=ast.Name(id="t", ctx=ast.Load()))
                    for field, val in ast.iter_fields(nd):
                        if isinstance(val, ast.AST):
                            setattr(nd, field, _fix_inv(val))
                        elif isinstance(val, list):
                            setattr(nd, field, [_fix_inv(x) if isinstance(x, ast.AST) else x for x in val])
                    return nd
                tree = _fix_inv(tree)
            break

    tuned_set = {str(t) for t in tuned}
    counts: dict[str, int] = {}
    _count_tokens_in_ast(tree, counts)
    # Determine which tuned numbers cannot be highlighted unambiguously
    unmarked = []
    for t in tuned:
        ts = str(t)
        p_, _, q_ = ts.partition("/")
        if not p_.replace(".", "", 1).replace("-", "", 1).isdigit() or (q_ and not q_.isdigit()):
            continue
        is_always = (bool(q_) and int(q_) % 5 == 0) or ("." in p_ and not q_)
        if not is_always and counts.get(ts, 0) > 1:
            unmarked.append(ts)

    lhs = _ast_to_mml(ast.Name(id=target_name or "y", ctx=ast.Load()), set(), {})
    vname = sub_var[0] if sub_var else "x"
    v_mml = f"<mi>{E(vname)}</mi>"
    w_call = f"<mrow><mi>w</mi><mo>(</mo>{v_mml}<mo>)</mo></mrow>"
    a_call = f"<mrow><mi>A</mi><mo>(</mo>{v_mml}<mo>)</mo></mrow>"
    b_call = f"<mrow><mi>B</mi><mo>(</mo>{v_mml}<mo>)</mo></mrow>"
    blend_mml = f"<mrow>{w_call}<mo>&#x2062;</mo>{a_call}<mo>+</mo><mo>(</mo><mn>1</mn><mo>&#x2212;</mo>{w_call}<mo>)</mo><mo>&#x2062;</mo>{b_call}</mrow>"

    def render_blend_parts(summary_rhs: str, A, B, w, label_a="Branch A", label_b="Branch B") -> str:
        parts = [f'<div class="part"><div class="part-lbl">Joined form</div>{_mml_block(lhs, summary_rhs, f"{title} joined form")}</div>']
        if sub_var:
            sn, sast, smean = sub_var
            parts.append(f'<div class="part"><div class="part-lbl">Dimensionless variable ({E(smean)})</div>'
                         f'{_mml_block(f"<mi>{E(sn)}</mi>", _ast_to_mml(sast, set(), {}, 0, use_exp_fn), f"{sn} = {ast.unparse(sast)}")}</div>')
        parts.append(f'<div class="part"><div class="part-lbl">{E(label_a)}</div>'
                     f'{_mml_block(a_call, _ast_to_mml(A, tuned_set, counts, 0, use_exp_fn), f"A({vname}) = {ast.unparse(A)}")}</div>')
        parts.append(f'<div class="part"><div class="part-lbl">{E(label_b)}</div>'
                     f'{_mml_block(b_call, _ast_to_mml(B, tuned_set, counts, 0, use_exp_fn), f"B({vname}) = {ast.unparse(B)}")}</div>')
        parts.append(f'<div class="part"><div class="part-lbl">Switch (0 to 1)</div>'
                     f'{_mml_block(w_call, _ast_to_mml(w, tuned_set, counts, 0, use_exp_fn), f"w({vname}) = {ast.unparse(w)}")}</div>')
        return '<div class="parts">' + "".join(parts) + '</div>'

    # Try direct blend: B + (A-B)/(1+D) or w*A + (1-w)*B
    m = _match_blend(tree)
    if m:
        return render_blend_parts(blend_mml, *m), unmarked

    # Try prefactor * blend, prefactor * sqrt(blend), prefactor * blend**(2/3)
    if isinstance(tree, ast.BinOp) and isinstance(tree.op, ast.Mult):
        pref, body = tree.left, tree.right
        m = _match_blend(body)
        if m:
            pref_mml = _ast_to_mml(pref, tuned_set, counts, 2, use_exp_fn)
            return render_blend_parts(f"<mrow>{pref_mml}<mo>&#xB7;</mo><mo>[</mo>{blend_mml}<mo>]</mo></mrow>", *m), unmarked
        if isinstance(body, ast.Call) and isinstance(body.func, ast.Name) and body.func.id == "sqrt" and len(body.args) == 1:
            m = _match_blend(body.args[0])
            if m:
                pref_mml = _ast_to_mml(pref, tuned_set, counts, 2, use_exp_fn)
                return render_blend_parts(f"<mrow>{pref_mml}<mo>&#x2062;</mo><msqrt>{blend_mml}</msqrt></mrow>", *m), unmarked
        if isinstance(body, ast.BinOp) and isinstance(body.op, ast.Pow):
            m = _match_blend(body.left)
            if m:
                pref_mml = _ast_to_mml(pref, tuned_set, counts, 2, use_exp_fn)
                pow_mml = _ast_to_mml(body.right, tuned_set, counts, 0, use_exp_fn)
                return render_blend_parts(
                    f"<mrow>{pref_mml}<mo>&#xB7;</mo><msup><mrow><mo>[</mo>{blend_mml}<mo>]</mo></mrow>{pow_mml}</msup></mrow>",
                    *m,
                ), unmarked

    # Try x^2 / (g/B + L) (e.g. zt-seebeck)
    if (isinstance(tree, ast.BinOp) and isinstance(tree.op, ast.Div)
            and isinstance(tree.right, ast.BinOp) and isinstance(tree.right.op, ast.Add)):
        dl, dr = tree.right.left, tree.right.right
        if isinstance(dl, ast.BinOp) and isinstance(dl.op, ast.Div) and isinstance(dl.right, ast.Name):
            b_sym = dl.right.id
            g_call = f"<mrow><mi>g</mi><mo>(</mo>{v_mml}<mo>)</mo></mrow>"
            l_call = f"<mrow><mi>L</mi><mo>(</mo>{v_mml}<mo>)</mo></mrow>"
            num_m = _ast_to_mml(tree.left, tuned_set, counts, 0, use_exp_fn)
            b_m = _ast_to_mml(dl.right, set(), {}, 0, use_exp_fn)
            rhs = f"<mfrac>{num_m}<mrow><mfrac>{g_call}{b_m}</mfrac><mo>+</mo>{l_call}</mrow></mfrac>"
            parts = [f'<div class="part"><div class="part-lbl">Joined form</div>{_mml_block(lhs, rhs, f"{title} joined form")}</div>']
            if sub_var:
                sn, sast, smean = sub_var
                parts.append(f'<div class="part"><div class="part-lbl">Dimensionless variable ({E(smean)})</div>'
                             f'{_mml_block(f"<mi>{E(sn)}</mi>", _ast_to_mml(sast, set(), {}, 0, use_exp_fn), f"{sn} = {ast.unparse(sast)}")}</div>')
            parts.append(f'<div class="part"><div class="part-lbl">Weighted-mobility factor</div>'
                         f'{_mml_block(g_call, _ast_to_mml(dl.left, tuned_set, counts, 0, use_exp_fn), f"g({vname}) = {ast.unparse(dl.left)}")}</div>')
            parts.append(f'<div class="part"><div class="part-lbl">Reduced Lorenz number</div>'
                         f'{_mml_block(l_call, _ast_to_mml(dr, tuned_set, counts, 0, use_exp_fn), f"L({vname}) = {ast.unparse(dr)}")}</div>')
            return '<div class="parts">' + "".join(parts) + '</div>', unmarked

    return None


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


def _human_agent(text: str) -> str:
    """Make internal tool labels readable: 'codex-cli (gpt-6-luna)' -> 'GPT-6 Luna', 'Claude (Opus 5.5), by hand' -> 'Claude Opus 5.5'."""
    s = (text or "").strip()
    if not s:
        return ""
    s = re.sub(r",?\s*by hand\b", "", s, flags=re.I).strip()
    m = re.match(r"^(?:claude-cli|codex-cli|cursor-cli|agy-cli|antigravity-cli)\s*\(([^)]+)\)$", s, flags=re.I)
    if m:
        s = m.group(1).strip()
    s = re.sub(r"^Claude\s*\(([^)]+)\)$", r"Claude \1", s)
    s = re.sub(r"\bgpt-(\d+(?:\.\d+)?)-([a-z]+)\b", lambda x: f"GPT-{x.group(1)} {x.group(2).capitalize()}", s, flags=re.I)
    return s


def _summary_strip(v: dict, target_info: dict) -> str:
    """Four-line lookup summary directly under the formula title: exact definition, everyday formula,
    proven bound + measured error (labelled separately), tuned numbers, and verdict record link."""
    best = v.get("most_exact_formula")
    if not best:
        return ""
    use = v.get("formula_in_use")
    ex_raw = pretty_math_prose((v.get("exact_definition") or {}).get("text") or "")
    if len(ex_raw) > 150:
        head = ex_raw.split(";")[0].strip()
        if 30 <= len(head) <= 150:
            ex_text = head
        else:
            ex_text = ex_raw[:147].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    else:
        ex_text = ex_raw
    rid = f'{v["id"]}/{best["id"]}'
    rec_href = best["record"].replace(SITE, "../", 1) if str(best.get("record") or "").startswith(SITE) else ""
    rec_link = (f'<a href="{E(rec_href)}">Verdict record {E(rid)} &rsaquo;</a>' if rec_href
                else link(best["record"], "Verdict record " + E(rid) + " &rsaquo;"))
    acc_bits = []
    if has_proven_bound(v):
        acc_bits.append(f'<b>Proven bound:</b> &le; {E(pct_up(v["proven_error_bound"]["bound"]))} ({_proven_where(v)})')
    if best.get("largest_error") is not None:
        acc_bits.append(f'<b>Measured:</b> {E(best["largest_error_text"])} on 400 points')
    elif not acc_bits:
        acc_bits.append("Agrees with measurements within their uncertainty")
    ir = v.get("in_range")
    if ir and ir.get("times_more_accurate") and ir["times_more_accurate"] >= 1.5:
        acc_bits.append(f'at least {ir["times_more_accurate"]:,.0f}&times; vs formula in use ({E(ir["range"])}, unrounded errors)')
    elif v.get("times_more_accurate") and v["times_more_accurate"] >= 1.5 and use and use.get("largest_error_text"):
        acc_bits.append(f'{v["times_more_accurate"]:,.0f}&times; vs formula in use ({E(use["largest_error_text"])}, unrounded errors)')
    n_tuned = len(best.get("tuned_numbers") or [])
    tuned_list = (": " + E(", ".join(best["tuned_numbers"]))) if best.get("tuned_numbers") else ""
    base_tuned = ""
    if use and use.get("tuned_numbers") is not None:
        base_tuned = f' (formula in use: {len(use["tuned_numbers"])})'
    tuned_str = f'<b>{n_tuned} tuned number{"" if n_tuned == 1 else "s"}</b>{tuned_list}{base_tuned}'
    return (
        '<dl class="summary-strip" aria-label="Formula summary">'
        f'<div class="srow"><dt>Exact definition</dt><dd>{E(ex_text)} <a href="#exact">Definition &amp; symbols &darr;</a></dd></div>'
        f'<div class="srow"><dt>Most exact everyday formula</dt><dd><b>{E(best["name"])}</b> &mdash; <a href="#most-exact">Jump to equation &darr;</a></dd></div>'
        f'<div class="srow"><dt>Accuracy</dt><dd>{" &middot; ".join(acc_bits)}</dd></div>'
        f'<div class="srow"><dt>Tuned numbers &amp; record</dt><dd>{tuned_str} &middot; {rec_link}</dd></div>'
        '</dl>'
    )


# On every entry's page: an equation wider than the screen scrolls sideways, and says so.
EQ_SCRIPT = ('<script>(()=>{const markEq=()=>document.querySelectorAll(".eq").forEach(e=>{const over=e.scrollWidth>e.clientWidth+4;'
             'const next=e.nextElementSibling&&e.nextElementSibling.classList.contains("scroll-hint")?e.nextElementSibling:null;'
             'e.classList.toggle("wide",over);if(over){e.tabIndex=0;e.setAttribute("role","region");'
             'e.setAttribute("aria-label","Formula, wider than the screen: scroll sideways");'
             'if(!next){const p=document.createElement("p");p.className="note scroll-hint";p.textContent="Wider than the screen: scroll the formula sideways →";e.after(p)}}'
             'else{e.removeAttribute("tabindex");e.removeAttribute("role");if(next)next.remove()}});'
             'markEq();addEventListener("resize",markEq)})()</script>')


def formula_page(lib, v, css):
    import findable                      # here, not at the top: findable imports this module
    if kinds.is_kind(v):                 # an identity, inequality, closed form, distribution or statistic: its own page
        return kinds.page(lib, v, css)
    best, use = v["most_exact_formula"], v["formula_in_use"]
    audited = findable.own_audits_box(v) + findable.audited_box(v)
    approx_box = findable.approximation_box(v)
    chips = "".join(f'<span class="chip">{E(lib["fields"][f])}</span>' for f in v["fields"])
    target_info = v.get("_target") or {}
    tname = target_info.get("name") or ""
    notes_str = v.get("_notes") or ""
    summary = _summary_strip(v, target_info)
    if best:
        ir = v.get("in_range")
        if ir:
            more = (f'<p><b>At least {ir["times_more_accurate"]:,.0f} times</b> more accurate (computed from unrounded errors) in the range the formula in use '
                    f'was made for ({E(ir["range"])}): its error there is {pct(ir["error"])} ({E(ir["source"])}); this '
                    f'formula&rsquo;s is {pct(best["largest_error"])} over the whole range.'
                    + (f' Over the whole range the formula in use is off by {E(use["largest_error_text"])}, outside what '
                       'it was made for.' if use and use.get("largest_error_text") else "") + '</p>')
        elif v["times_more_accurate"] and v["times_more_accurate"] >= 1.5:
            same = use and use.get("data_hash") and use.get("data_hash") == best.get("data_hash")
            more = (f'<p><b>{v["times_more_accurate"]:,.0f} times</b> more accurate (computed from unrounded errors) than the formula in use, both measured '
                    + (f'on the same 400-point grid (the same data file, sha256 {E(best["data_hash"][:12])}&hellip;).'
                       if same else 'by the referee on the same problem.') + '</p>')
        else:
            more = ""
        pf_best = (v.get("pure") or {}).get("most_exact_formula") or {}
        parts_res = _named_parts(best["expression"], tname, best["tuned_numbers"], v["title"])
        if parts_res:
            eq_block, unmarked = parts_res
            parts_note = '<p class="note">Shown as named parts for reading; the copy buttons and &ldquo;as text&rdquo; below give the single expanded equation.</p>'
        else:
            typeset, unmarked = _marked(pf_best, best["tuned_numbers"], v["title"])
            eq_block = f'<div class="eq">{typeset}</div>' if pf_best else ""
            parts_note = ""
        has_frac_tuned = any("/" in str(t) for t in best["tuned_numbers"])
        tuned_note = (f'<p class="note">Tuned numbers are shown in orange and underlined'
                      + (' (fitted rational powers such as 29/5 are flagged alongside decimals)' if has_frac_tuned else '')
                      + '.'
                      + (f' Not marked, because the same number also appears elsewhere in it: {E(", ".join(unmarked))}.'
                         if unmarked else "") + '</p>' if best["tuned_numbers"] and (pf_best or parts_res) else "")
        rid = f'{v["id"]}/{best["id"]}'
        stat_count = (2 if has_proven_bound(v) else 1) + 1 + (1 if use and use.get("largest_error_text") else 0)
        nums_cls = "nums4" if stat_count == 4 else "nums"
        replay_cmd = f"nullius rejudge --ledger nullius-ledger --record {rid}"
        replay_box = (f'<div class="code"><div class="codebar"><span>Replay this verdict '
                      f'(<a href="../verify/#audit">install &amp; clone steps</a>)</span>'
                      f'{_copy("Copy replay command", replay_cmd, "Copy")}</div>'
                      f'<pre><code>{E(replay_cmd)}</code></pre></div>')
        top = (f'<div class="box" id="most-exact"><h2>Most exact formula on record</h2>'
               + ((f'<div class="{nums_cls}"><div class="num"><b>&le; {E(pct_up(v["proven_error_bound"]["bound"]))}</b><span>{_proven_where(v)}</span></div>'
                   f'<div class="num"><b>{E(best["largest_error_text"])}</b><span>largest error, measured at 400 points</span></div>')
                  if has_proven_bound(v) else
                  f'<div class="{nums_cls}"><div class="num"><b>{E(best["largest_error_text"])}</b><span>largest error, measured at 400 points</span></div>'
                  if best["largest_error"] is not None else
                  f'<div class="{nums_cls}"><div class="num"><b>&#x2713;</b><span>agrees with the measurements and the simulation, within their uncertainty</span></div>')
               + f'<div class="num"><b>{len(best["tuned_numbers"])}</b><span>tuned numbers{": " + E(", ".join(best["tuned_numbers"])) if best["tuned_numbers"] else ""}</span></div>'
               + (f'<div class="num old"><b>{E(use["largest_error_text"])}</b><span>the formula in use, same grid; '
                  f'{len(use.get("tuned_numbers") or [])} tuned numbers</span></div>' if use and use.get("largest_error_text") else "")
               + f'</div>{more}' + (f'<p class="note">{E(v["comparison_note"])}</p>' if v.get("comparison_note") else "") + f'{_proof(v)}'
               + f'<p class="note">Verdict record: {link(best["record"], "gate-by-gate verdict (" + E(rid) + ")")}.</p>'
               + (f'<p class="note">Outside Nullius&rsquo;s 0.1% accuracy budget ({E(use.get("name") or "the formula in use")} was not designed for that bar): '
                  f'{E(plain_stats(use.get("reason") or ""))}.</p>' if use and use.get("survived") is False and use.get("reason") else "")
               + f'<p class="law">{E(best["name"])}</p>'
               + (f'<p class="kind">{E(best["label"])}</p>' if best["label"] else "")
               + eq_block + parts_note + tuned_note
               + (_copies(pf_best, v["title"], "the most exact formula", tname) if pf_best else "")
               + f'<details><summary>The formula as judged, as text (single expanded equation)</summary><pre>{E(best["expression"])}</pre></details>'
               + f'<p class="meta">Judged {E(best["judged"])} by referee {E(best["referee"])} &middot; {link(best["record"], "verdict " + E(rid))}</p>'
               + replay_box + '</div>')
    else:
        top = '<div class="box" id="most-exact"><h2>Most exact formula on record</h2><p>None has passed the checks yet. It is an open question.</p></div>'
    ex = v["exact_definition"]
    pure_ = v.get("pure") or {}
    pd = pure_.get("exact_definition")
    shown, extra = "", ""
    if pd:
        rows_ = "".join(f'<div class="eq">{_unify_mathml(sanitize_mathml(m, v["id"])).replace("<math ", f"<math aria-label=" + chr(34) + E(lab) + chr(34) + " ", 1)}</div>'
                        for _, lab, m, _ in _forms(pd, v["title"]))
        best_has_exp = bool(best and "exp(" in (best.get("expression") or ""))
        shown = rows_ + _copies(pd, v["title"], "the exact definition", tname) + _symbols(pd, target_info, notes_str, has_exp=best_has_exp)
        extra = master_note(pd, v["id"]) + test_values_table(pd, v["id"])
    dfor = v.get("defined_for") or ""
    exact = (f'<div class="box" id="exact"><h2>Exact definition</h2>'
             + (f'<p><b>What it assumes:</b> this is {E(dfor)}.</p>' if dfor and dfor != v["computes"] else "")
             + (shown or f'<p>{E(ex["text"])}</p>')
             + (('<p class="note">The formula above is a closed form, evaluated exactly. Whether it equals the quantity '
                 'named is the lab&rsquo;s report: see the note at the top of the page.</p>' if is_unconfirmed(v) else
                 '<p class="note">It has a closed form: the formula above is exact as written. What it approximates is '
                 'said in the box at the top of this page.</p>' if approx_box else
                 f'<p class="note">It has a closed form: the formula above is {E(EXACT)}.</p>') if ex.get("closed_form_exists")
                else '<p class="note">It has no closed form: it is computed numerically, to any precision. The most exact formula below is the closest single equation on record.</p>')
             + (f'<details><summary>As plain text</summary><p>{E(ex["text"])}</p></details>' if shown else "")
             + extra
             + (f'<p>Compute it exactly: <code>{E(ex["python"])}</code> in the <a href="https://github.com/mark-hallam/nullius">nullius</a> package.</p>' if ex.get("python") else "")
             + f'<p>{link(ex.get("code"), "The reference code")}</p></div>')
    ranked = "".join(_law_row(v["id"], x) for x in v["every_formula_by_accuracy"])
    table = (f'<div class="box"><h2>Every formula that passed, most exact first</h2><table class="r stack"><thead><tr class="hd"><th>Largest error</th>'
             f'<th>Formula</th><th>Tuned numbers</th><th>Verdict</th></tr></thead><tbody>{ranked}</tbody></table></div>') if ranked else ""
    lineage = "".join(f'<li><b>{E(cap(s["stage"]))}:</b> {E(readable(s["what"]))}. <span class="plain">{E(s["source"])}</span></li>'
                      for s in v["lineage"])
    lin = (f'<div class="box"><h2>Where it comes from</h2><ul class="l">{lineage}</ul>'
           f'<p class="note">{E(v["newness"])}</p></div>')
    links = ""
    for l_ in v["links"]:
        target = (f'<a href="{E(l_["to"])}.html">{E(pretty_math_prose(l_["to_title"]))}</a>' if l_["kind"] == "formula"
                  else f'<a href="map.html#{E(l_["to"])}">{E(pretty_math_prose(l_["to_title"]))}</a>')
        verb = l_["type"] if l_["direction"] == "out" else REVERSE.get(l_["type"], l_["type"])
        note_clean = pretty_math_prose(l_["note"]) if l_["note"] else ""
        links += f'<li><b>{E(cap(verb))}</b> {target}{(": " + E(note_clean)) if note_clean else ""}</li>'
    con = f'<div class="box"><h2>Connected to</h2><ul class="l">{links}</ul><p><a href="map.html">The relationship map &#x203A;</a></p></div>' if links else ""
    chk = v.get("checked")
    if chk and chk.get("author"):
        vals = "".join(f'<li>{E(str(k.get("value")))} &mdash; {E(k.get("source", ""))}</li>' for k in v.get("published_values", []))
        inuse = ""
        if use and use.get("expression") and not use.get("largest_error_text"):
            inuse = (f'<p>Formula in use: {E(use.get("name") or "")}: <code>{E(use["expression"])}</code> '
                     f'<span class="plain">{E(use.get("source") or "")}</span> '
                     + ('(everyday formulas for this quantity are <a href="#audited">audited by proof</a>)</p>'
                        if audited else '(not yet judged by the referee)</p>'))
        author_h = _human_agent(chk["author"])
        reviewer_h = _human_agent(chk.get("reviewer") or "")
        con_ = (f'<div class="box"><h2>How this entry was checked</h2><p>Drafted with {E(author_h)}; checked by '
                'Nullius (units, the same value at 30 and 50 digits, every limit, every published value, anchored '
                f'to outside sources); independently reviewed with {E(reviewer_h)}, verdict: {E(chk.get("review") or "")}.'
                + (f' Standard reference: {E(chk["reference"].rstrip("."))}.' if chk.get("reference") else "")
                + '</p>' + (f'<p><b>Settled {E(chk["settled"].get("date", ""))}:</b> {E(chk["settled"].get("outcome", ""))} '
                            f'{E(chk["settled"].get("note", ""))} {link(chk["settled"].get("lean_file"), "The Lean proof")}.</p>'
                            if chk.get("settled") else "")
                + f'{inuse}' + (f'<p>Published values it reproduces:</p><ul class="l">{vals}</ul>' if vals else "")
                + '</div>')
    else:
        con_ = ""
    body = (f'<p class="crumbs"><a href="index.html">&#x2039; Formula library</a></p>{map_back(v["id"])}<h1>{E(v["title"])}</h1>'
            f'<p class="sub">{E(v["plain"] or cap(v["computes"]))}</p>{claim_banner(v)}<div class="chips">{chips}</div>'
            f'{approx_box}{summary}{exact}{_lean_box(v)}{top}{audited}{table}{con_}{lin}{con}{findable.cite_box(v)}'
            f'<p class="note">For agents: <a href="{E(v["id"])}.json">{E(v["id"])}.json</a> &middot; <code>nullius lookup {E(v["id"])}</code></p>'
            + EQ_SCRIPT)
    return require_banner(_shell(findable.page_title(lib, v), body, css, findable.page_description(lib, v),
                                 f'<link rel="alternate" type="application/json" href="{E(v["id"])}.json">'), v)


def error_summary(v) -> dict:
    """One formula's accuracy in a few fields: proven or measured, the value, and how a page shows it."""
    best, pb = v.get("most_exact_formula"), v.get("proven_error_bound") or {}
    if kinds.is_kind(v):                 # a statement has no error to quote: its status, and the level behind it
        return {"kind": kinds.site_status(v), "text": kinds.short_status(v), "level": v["status"]["level"]}
    if has_proven_bound(v):
        return {"kind": "proven", "bound": pb["bound"], "text": f"<= {pct_up(pb['bound'])}",
                "measured_largest_error": best["largest_error"],
                "measured_largest_error_text": best["largest_error_text"],
                "error_unit": "relative fraction (multiply by 100 for percent)"}
    if best and best.get("largest_error") is not None:
        return {"kind": "measured", "largest_error": best["largest_error"], "text": best["largest_error_text"],
                "error_unit": "relative fraction (multiply by 100 for percent)"}
    if best:
        return {"kind": "agrees with measurements", "text": "within the measurements' uncertainty"}
    acc = v.get("accuracy") or {}
    said = acc.get("percent_text") if acc.get("status") == EXACT and acc.get("status_note") else None
    if v["exact_definition"].get("closed_form_exists"):      # exact as written; a record that approximates another says so
        return {"kind": EXACT + ", closed form", "text": said or EXACT}
    return {"kind": "exact definition only", "text": said or "computed from its exact definition"}


def _field_slug(f: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f.lower()).strip("-")


def compact_index(lib, out) -> dict:
    """formulas/compact.json: a lightweight id/title/field lookup index for agents and web-fetch tools."""
    used = sorted({f for v in out.values() for f in v["fields"]})
    some = any(kinds.is_kind(v) for v in out.values())
    return {
        "about": "Compact lookup index of every Stoodfast formula: id -> [title, fields, error_summary]. "
                 "Fetch one formula at formulas/<id>.json, or one field at formulas/fields/<field>.json. "
                 "Full catalogue with descriptions: formulas/catalog.json."
                 + (" An entry that is not a formula has a fourth item, its kind (" + ", ".join(kinds.KINDS) + "), and "
                    "its third item is its status in words, not an error." if some else ""),
        "count": len(out), **LICENCE,
        "formula_url": f"{SITE}formulas/{{id}}.json",
        "catalog": f"{SITE}formulas/catalog.json",
        "fields": {f: {"name": lib["fields"][f], "json": f"{SITE}formulas/fields/{_field_slug(f)}.json"} for f in used},
        "formulas": {fid: [v["title"], v["fields"], error_summary(v)["text"]] + ([v["kind"]] if kinds.is_kind(v) else [])
                     for fid, v in sorted(out.items())},
    }


def catalogue(lib, out) -> dict:
    """formulas/catalog.json: one short entry per formula; each entry links to its full JSON."""
    return {"about": "The Stoodfast formula catalogue: one short entry per formula. For a smaller lookup index, read "
                     "formulas/compact.json or per-field shards at formulas/fields/<field>.json. Each entry's json link "
                     "has the full entry (exact definition, most exact formula, tuned numbers, proven or measured error, "
                     "pure form, lineage); every full entry at once is formulas/all.json. Errors are relative fractions "
                     "(5.38e-5 = 0.0054%)."
                     + (" An entry with a kind (" + ", ".join(kinds.KINDS) + ") is a statement of mathematics or "
                        "statistics, not a formula for a quantity: it has no error, and its accuracy_status is one of "
                        + "; ".join(kinds.STATUSES) + " (status_level is the engine's own level)."
                        if any(kinds.is_kind(v) for v in out.values()) else ""),
            "compact": f"{SITE}formulas/compact.json", **LICENCE,
            "full": f"{SITE}formulas/all.json", "fields": lib["fields"],
            "formulas": {fid: {"id": fid, "title": v["title"], "computes": v["computes"], "fields": v["fields"],
                               "error": error_summary(v), "json": v["json"],
                               **({"kind": v["kind"], "status_level": v["status"]["level"]} if kinds.is_kind(v) else {}),
                               **({"accuracy_status": v["accuracy"]["status"]} if v.get("accuracy") else {}),
                               **({"claim_status": v["provenance"]["claim_status"]} if v.get("provenance") else {})}
                         for fid, v in sorted(out.items())}}


def guide(out, lib=None):
    import findable                      # here, not at the top: findable imports this module
    used = sorted({f for v in out.values() for f in v["fields"]})
    f = f"{SITE}formulas/"
    lines = ["# Stoodfast formula library", "",
             f"> {len(out)} science formulas in their exact form, with the most exact everyday version on record, "
             "judged by the Nullius referee, with lineage and connections.", "",
             "Use it like this: find the formula's id with one of the lookup files below (each under 15 KB, or split "
             "into parts it lists), then read formulas/<id>.json. If you need the exact answer, compute the exact "
             "definition (Python path given); if you need one equation, use most_exact_formula. Quote "
             "accuracy.percent_text with accuracy.status (" + " | ".join(findable.FORMULA_STATUSES) + ") and "
             "accuracy.status_note where there is one (a formula that is exact as written and itself approximates "
             "another entry), plus its tuned_numbers. " + cap(EXACT_MEANS) + ". Never present a formula as new unless its 'newness' says the literature "
             "was checked.", "",
             "Kinds of entry. A record with no 'kind' is a formula. A record with kind identity, inequality, "
             "closed-form, distribution or statistic is a statement of mathematics or statistics: read 'statement' "
             "(its expressions by part, the domain of every input as a set, the constraints, its source) and 'status' "
             "(the referee's own level, summary and not_checked list) in place of exact_definition and "
             "most_exact_formula. Its accuracy.status is one of: proven identity | proven inequality (Nullius holds "
             "its own proof) | proven in part (proven for a window of whole numbers, checked beyond) | checked, not a "
             "proof (holds at every point checked; evidence only). Quote status.summary as written; never call such "
             "an entry proven unless accuracy.level is 'proven'.", "",
             DATA_NOTE, "",
             "## Lookup", "",
             "Write a name or word in lower case, without accents, with anything that is not a letter or digit as a space.", "",
             f"- By title or id: {f}alpha/<first letter or digit>.json (index: {f}alpha/index.json)",
             f"- By another name (eponym, common name, formula in use, quantity): {f}aliases/<first two letters>.json (how: {f}aliases.json)",
             f"- By symbol: {f}symbols/<first character, lower case>.json (index: {f}symbols/index.json)",
             f"- By descriptive words: {f}keywords/<first two letters of each word>.json; intersect (index: {f}keywords/index.json)",
             f"- By the unit of what it computes: {f}quantities.json",
             f"- By field: the files listed under Fields below (index: {f}fields/index.json)",
             f"- The recipe as JSON: {f}lookup.json",
             f"- One formula: {f}<id>.json; its pure form: {f}pure/<id>.json; its citation: {f}<id>.bib and {f}<id>.csl.json",
             f"- Audited everyday formulas (proven worst errors of published formulas): {SITE}claims/index.json", "",
             "## Large files (only if you can read them whole)", "",
             f"- Compact index (all {len(out)} ids and titles): {f}compact.json",
             f"- Catalogue (with descriptions and error summaries): {f}catalog.json",
             f"- Every formula in full (one large file): {f}all.json (also at formulas/index.json)",
             f"- Relationships: {f}graph.json",
             "- From a terminal: `pip install \"nullius[all] @ git+https://github.com/mark-hallam/nullius@v0.18.0\"` then `nullius lookup <id>`", "",
             "Licence: data CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), credit \"Stoodfast "
             "(stoodfast.com), by Mark Hallam\"; code Apache-2.0.", "",
             "## Fields", ""]
    for fld in used:
        cnt = sum(1 for v in out.values() if fld in v["fields"])
        label = (lib["fields"][fld] if lib and fld in lib["fields"] else cap(fld))
        lines.append(f"- {label} ({cnt}): {f}fields/{_field_slug(fld)}.json")
    return "\n".join(lines) + "\n"


def certificates() -> dict:
    """The proven-bound certificates (library/certified/<id>.json), by formula (problem) id. A file that does not
    parse, or names no formula, stops the build: a certificate is never dropped silently."""
    certs = {}
    for p in sorted((ROOT / "library" / "certified").glob("*.json")):
        c = _load(p)
        if not isinstance(c, dict) or not isinstance(c.get("id"), str):
            raise SystemExit(f"refused: {p.relative_to(ROOT)} has no formula id")
        certs[c["id"]] = c
    return certs


def build(out_dir: Path, meta, by_pack, css):
    lib, out = entries(meta, by_pack)
    d = out_dir / "formulas"
    d.mkdir(parents=True, exist_ok=True)
    pures = pure_forms()
    certs = certificates()
    (d / "pure").mkdir(exist_ok=True)
    (d / "fields").mkdir(exist_ok=True)
    for fid, v in out.items():
        if kinds.is_kind(v):             # its status and the pure form of its statement were read by entries()
            if pures.get(fid):
                (d / "pure" / f"{fid}.json").write_text(json.dumps(pures[fid], indent=1, ensure_ascii=False) + "\n")
            continue
        best = v["most_exact_formula"]
        # A certificate proves one formula, named by its fingerprint. It is shown only on the formula it proves: a
        # formula rewritten (a new fingerprint) keeps its id but not its proof until it is certified again.
        cert = certs.get(fid)
        if cert and best and certificate_matches(cert, best["fingerprint"]):
            pb = {k: cert.get(k) for k in ("proven", "bound", "range", "covers", "fixed", "method",
                                           "certified", "reason", "pieces")}
            if pb.get("proven") is True and isinstance(pb.get("bound"), (int, float)) and pb["bound"] > 0:
                pb["bound_text"] = f"<= {pct_up(pb['bound'])}"
                pb["error_status"] = "proven"
                pb["error_unit"] = "relative fraction (multiply by 100 for percent)"
            v["proven_error_bound"] = pb
        pf = pures.get(fid)
        if not pf:
            v["pure"] = None
            continue
        if "exact_definition" not in pf:
            raise SystemExit(f"refused: library/pure/{fid}.json is not the pure form of a formula (its kind is "
                             f"{str(pf.get('kind'))[:40]!r}), and the spec of {fid!r} is a formula")
        (d / "pure" / f"{fid}.json").write_text(json.dumps(pf, indent=1, ensure_ascii=False) + "\n")
        # the typeset form of the most exact formula is the pure form of the same fingerprint, never one with the
        # same id and name (an earlier wording of the formula keeps both)
        match = next((x for x in pf.get("formulas_on_record") or []
                      if best and (x.get("record") or {}).get("fingerprint") == best["fingerprint"]), None)
        v["pure"] = {"exact_definition": _pure_summary(pf["exact_definition"]),
                     "most_exact_formula": _pure_summary(match),
                     "all_checks_passed": pf.get("all_checks_passed"),
                     "file": f"{SITE}formulas/pure/{fid}.json"}
    import findable                      # here, not at the top: findable imports this module
    findable.enrich(lib, out)            # accuracy, audited everyday formulas, licence, identifiers, citation, vocabulary
    g = graph(lib, out)
    # Build HTML first (which uses internal _target and _notes), then strip private keys for JSON outputs
    (d / "index.html").write_text(index_page(lib, out, css))
    (d / "map.html").write_text(atlas_page(g, css, _shell, REVERSE, out))
    for fid, v in out.items():
        (d / f"{fid}.html").write_text(formula_page(lib, v, css))
    pub_out = {}
    for fid, v in out.items():
        clean_v = {k: val for k, val in v.items() if not k.startswith("_")}
        if v.get("_target"):
            clean_v["target"] = v["_target"]
        pub_out[fid] = clean_v
        (d / f"{fid}.json").write_text(json.dumps(clean_v, indent=1, ensure_ascii=False) + "\n")
    (d / "all.json").write_text(json.dumps({"about": lib["_about"], **LICENCE, "fields": lib["fields"], "formulas": pub_out},
                                           indent=1, ensure_ascii=False) + "\n")
    cat = catalogue(lib, pub_out)
    (d / "catalog.json").write_text(json.dumps(cat, indent=1, ensure_ascii=False) + "\n")
    (d / "compact.json").write_text(json.dumps(compact_index(lib, pub_out), ensure_ascii=False, separators=(",", ":")) + "\n")
    # the per-field files, and every other lookup shard, are written by findable.finish (each under 15 KB)
    (d / "index.json").write_text((d / "all.json").read_text())   # the full library stays at index.json: older engines read it
    (d / "graph.json").write_text(json.dumps(g, indent=1, ensure_ascii=False) + "\n")
    (d / "llms.txt").write_text(guide(pub_out, lib))
    return len(out), len(g["links"])
