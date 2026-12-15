"""Entries of mathematics and statistics: the kinds of library entry beyond "a formula for a quantity".

A spec with no "kind" is a formula, read and shown exactly as before. A spec with one of these kinds is judged by the
referee with checks that fit what it claims (nullius.kinds), and shown here for what it is:

  identity       lhs = rhs on a domain
  inequality     lhs <= rhs (or <, >=, >) on a domain, with the points of equality that are stated
  closed-form    a sum, product or sequence (the definition) and its closed form
  distribution   a probability distribution: parameters, support, density, cumulative function, mean, variance,
                 published quantiles
  statistic      an estimator or test statistic, and the distribution it is stated to follow

Everything said about how far such an entry is established comes from the engine, never from this module. The status
is the engine's own object (level, summary, counts, not_checked): from the pure form (library/pure/<id>.json, written
by `nullius pure` from validate()) and from the validation result kept in the spec (_checked.checks.status). Three
rules are enforced here, and the build stops when one would be broken:

  * a refuted entry, or one that is not established, is never published as an entry;
  * the sentence shown is the engine's status.summary, word for word;
  * the word "proven" is the site's own claim only at level "proven" ("proven in part" is shown as exactly that, and
    "checked" as "checked, not a proof"); whatever the engine did not check is listed under "Not checked". A single
    test value is another matter: its digits are proven or computed whatever the level of the statement, and it says so.

    kind_of(spec)             "formula" or one of KINDS (an unknown kind stops the build)
    entry(spec, spec_url)     the spec in the shape library.entries() reads
    record(fid, cur, ...)     the library entry (formulas/<id>.json)
    attach(v, pure_form)      the engine's status and the pure form of the statement, reconciled
    accuracy(v, base)         the site's unified accuracy object for such an entry
    page(lib, v, css)         its page
"""
from __future__ import annotations

import ast
import math
import re
import sys

from safety import E, link, one_line, pretty_math_prose, readable, sanitize_mathml

KINDS = ("identity", "inequality", "closed-form", "distribution", "statistic")
LABEL = {"formula": "Formula", "identity": "Identity", "inequality": "Inequality", "closed-form": "Closed form",
         "distribution": "Distribution", "statistic": "Statistic"}
PLURAL = {"identity": "identities", "inequality": "inequalities", "closed-form": "closed forms",
          "distribution": "distributions", "statistic": "statistics"}
ORDER = ("formula",) + KINDS

# The engine's levels (nullius.kinds), strongest first. An entry is published only at one of these.
LEVELS = ("proven", "proven in part", "checked")
NOT_ENTRIES = ("refuted", "not established")

# The site's accuracy statuses for these kinds (findable.STATUSES holds them beside proven, measured, reported, exact).
PROVEN_IDENTITY = "proven identity"            # level "proven", an equality: Nullius holds its own proof
PROVEN_INEQUALITY = "proven inequality"        # level "proven", an inequality (a finite domain, every point exact)
PROVEN_IN_PART = "proven in part"              # level "proven in part": proven on a window, checked beyond it
CHECKED = "checked, not a proof"               # level "checked": evidence only
STATUSES = (PROVEN_IDENTITY, PROVEN_INEQUALITY, PROVEN_IN_PART, CHECKED)
BADGE = {"proven": "Proven", "proven in part": "Proven in part", "checked": "Checked, not a proof"}

# What the "computes" line of a spec is for each kind: an identity states, a distribution describes.
SAYS = {"identity": "states", "inequality": "states", "closed-form": "computes", "distribution": "describes",
        "statistic": "computes"}
RELATIONS = ("=", "<=", "<", ">=", ">")
REL_TEXT = {"=": "=", "<=": "≤", "<": "<", ">=": "≥", ">": ">"}
REL_MO = {"=": "=", "<=": "&#x2264;", "<": "&lt;", ">=": "&#x2265;", ">": "&gt;"}
REL_LATEX = {"=": "=", "<=": "\\le", "<": "<", ">=": "\\ge", ">": ">"}

# The reviewer's rules for these kinds, as the engine gives them to a reviewer (nullius.library_build.KIND_REVIEW).
REVIEW_RULES = (
    "Nullius has evaluated the entry at many points of its stated domain, exactly in fractions where it could and to "
    "50 digits elsewhere, and reports its status. That is evidence, not a proof, unless the status says proven. The "
    "reviewer checks: (a) that the statement is the standard, correct one, on exactly the domain the source states it "
    "for (a domain narrowed to hide where it fails is a major issue); (b) that every identity, inequality, closed form "
    "and stated distribution names an outside source that really states it, and that every table value (published "
    "value, quantile, critical value) is copied from an outside table with its source: a missing, invented or "
    "self-made source is a major issue; (c) for a distribution: the right support, parameters, mean and variance; for "
    "a statistic: the right distribution under the right assumptions.")
REVIEW_TESTS = (
    "Tests for these kinds, beside a value or a law at a point: {\"at\": {<every input>}, \"fails\": true} names a "
    "point of the domain where the statement is false; \"of\": \"<part>\" beside \"value\" or \"form\" names which "
    "expression the value is of; for a distribution {\"at\": {<every parameter>}, \"p\": <probability>, \"value\": "
    "<the quantile from a table>, \"source\": \"...\"} is a quantile.")


def kind_of(spec, where: str = "") -> str:
    """"formula" for a spec with no kind (or "formula"); one of KINDS otherwise. A kind this site does not know stops
    the build: it must never be shown as a formula by default."""
    k = spec.get("kind") if isinstance(spec, dict) else None
    if k in (None, "formula"):
        return "formula"
    if k not in KINDS:
        raise SystemExit(f"refused: the spec {str(spec.get('id'))[:60]!r}{' in ' + where if where else ''} has the "
                         f"kind {str(k)[:40]!r}, which the site does not know (it knows: formula, {', '.join(KINDS)})")
    return k


def is_kind(v) -> bool:
    """An entry (or a spec) of mathematics or statistics: not a formula."""
    return isinstance(v, dict) and v.get("kind") in KINDS


# ---- the domain, in words ---------------------------------------------------------------------------------------------

def _inf(x) -> bool:
    if isinstance(x, str):
        return x.strip().lstrip("+-") in ("oo", "inf", "infinity")
    return isinstance(x, float) and math.isinf(x)


def num(x) -> str:
    """A bound or a coordinate as people write it: oo as ∞, a minus sign as −, a float without trailing noise."""
    if _inf(x):
        return ("−" if str(x).strip().startswith("-") else "") + "∞"
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, float):
        s = f"{x:.12g}"
    else:
        s = str(x).strip()
    return "−" + s[1:] if s.startswith("-") else s


def set_words(i: dict) -> str:
    """The set an input ranges over, in words: 'whole numbers ≥ 0', 'a probability, in [0, 1]', 'real numbers from −3
    to 3'. The same reading as nullius.domains: natural is whole numbers from 0, a probability lies in [0, 1], and a
    range's ends belong to it."""
    dom = i.get("domain", "real")
    r = i.get("range", {"natural": [0, "oo"], "probability": [0, 1]}.get(dom))
    whole = dom in ("integer", "natural")
    noun = "whole numbers" if whole else "real numbers"
    pair = isinstance(r, list) and len(r) == 2
    if dom == "probability":
        return "a probability, in [0, 1]" if not pair or (r[0] == 0 and r[1] == 1) else \
            f"a probability, from {num(r[0])} to {num(r[1])}"
    if not pair:
        return noun
    lo, hi = r
    if _inf(lo) and _inf(hi):
        return "every whole number" if whole else "every real number"
    if _inf(hi):
        return f"{noun} ≥ {num(lo)}"
    if _inf(lo):
        return f"{noun} ≤ {num(hi)}"
    return f"{noun} from {num(lo)} to {num(hi)}"


def rel_words(text) -> str:
    """A constraint or a relation as written, with ≤ and ≥ for <= and >=."""
    return " ".join(str(text).replace("<=", "≤").replace(">=", "≥").split())


def point(at) -> str:
    """A stated point: 'a = 3, b = 3'."""
    return ", ".join(f"{k} = {num(v)}" for k, v in at.items()) if isinstance(at, dict) else str(at)


def _rows(items, role: str) -> list[dict]:
    out = []
    for i in items if isinstance(items, list) else []:
        if isinstance(i, dict) and isinstance(i.get("name"), str):
            out.append({"symbol": i["name"], "role": role, "set": set_words(i), "domain": i.get("domain", "real"),
                        **({"range": i["range"]} if isinstance(i.get("range"), list) else {}),
                        "meaning": one_line(i.get("meaning") or ""), "unit": str(i.get("unit") or "1")})
    return out


# ---- the statement, read from the spec --------------------------------------------------------------------------------

def _text(block, key: str, fid: str, what: str) -> str:
    v = block.get(key) if isinstance(block, dict) else None
    if not isinstance(v, str) or not v.strip():
        raise SystemExit(f"refused: the spec {fid[:60]!r} has no {what}; an entry of its kind cannot be shown without it")
    return v.strip()


def _source(block) -> str:
    return one_line(block.get("source") or "") if isinstance(block, dict) else ""


def _table(items) -> list[dict]:
    """Published table values (quantiles, critical values) with their sources, as stated in the spec."""
    out = []
    for q in items if isinstance(items, list) else []:
        if isinstance(q, dict) and "value" in q:
            out.append({"at": q.get("at") if isinstance(q.get("at"), dict) else {}, **({"p": q["p"]} if "p" in q else {}),
                        "value": q["value"], "source": one_line(q.get("source") or "")})
    return out


def statement(spec: dict, kind: str) -> dict:
    """What the entry claims, from the spec as written: its expressions by part, the relation between them, the domain
    of every input as a set, the constraints, and the source named for it."""
    fid = str(spec.get("id"))
    st = {"kind": kind}
    parts = {}
    if kind in ("identity", "inequality"):
        block = spec.get(kind)
        rel = "=" if kind == "identity" else (block or {}).get("relation", "<=") if isinstance(block, dict) else "<="
        if rel not in RELATIONS or (kind == "inequality" and rel == "="):
            raise SystemExit(f"refused: the spec {fid[:60]!r} has the relation {str(rel)[:10]!r}; an inequality's is one "
                             "of <=, <, >=, >")
        parts["lhs"] = {"label": "Left side", "text": _text(block, "lhs", fid, f"{kind}.lhs")}
        parts["rhs"] = {"label": "Right side", "text": _text(block, "rhs", fid, f"{kind}.rhs")}
        st.update(relation=rel, text=f"{parts['lhs']['text']} {rel} {parts['rhs']['text']}", source=_source(block))
        if kind == "inequality":
            eq = block.get("equality")
            eq = eq if isinstance(eq, list) else [eq] if isinstance(eq, dict) else []
            st["equality"] = [{"at": e["at"]} for e in eq if isinstance(e, dict) and isinstance(e.get("at"), dict)]
        st["domain"] = _rows(spec.get("inputs"), "input")
    elif kind == "closed-form":
        t = spec.get("target") if isinstance(spec.get("target"), dict) else {}
        d = _text(spec.get("exact"), "expression", fid, "exact.expression (the definition)")
        c = _text(spec.get("closed_form"), "expression", fid, "closed_form.expression")
        what = "The sum" if d.startswith("nsum(") else "The product" if d.startswith("nprod(") else "The definition"
        parts["definition"] = {"label": what, "text": d}
        parts["closed_form"] = {"label": "Its closed form", "text": c}
        name = _text(t, "name", fid, "target.name")
        st.update(relation="=", text=f"{name} = {d} = {c}", source=_source(spec.get("closed_form")))
        st["domain"] = _rows(spec.get("inputs"), "input")
    elif kind == "distribution":
        v = spec.get("variate") if isinstance(spec.get("variate"), dict) else {}
        x = _text(v, "name", fid, "variate.name")
        dens = "pmf" if "pmf" in spec else "pdf"
        parts[dens] = {"label": "Probability mass function" if dens == "pmf" else "Probability density function",
                       "text": _text(spec, dens, fid, "pmf or pdf")}
        if isinstance(spec.get("cdf"), str) and spec["cdf"].strip():
            parts["cdf"] = {"label": "Cumulative distribution function", "text": spec["cdf"].strip()}
        for m in ("mean", "variance"):
            if isinstance(spec.get(m), str) and spec[m].strip():
                parts[m] = {"label": m.capitalize(), "text": spec[m].strip(),
                            **({"undefined": True} if spec[m].strip() == "undefined" else {})}
        sup = v.get("support") if isinstance(v.get("support"), list) and len(v["support"]) == 2 else None
        if sup is None:
            raise SystemExit(f"refused: the spec {fid[:60]!r} is a distribution without a support [low, high]")
        whole = v.get("domain", "real") in ("integer", "natural")
        st.update(density=dens, text=f"{dens}({x}) = {parts[dens]['text']}",
                  variate={"symbol": x, "domain": v.get("domain", "real"), "support": [str(s) for s in sup],
                           "set": support_words(x, sup, whole), "meaning": one_line(v.get("meaning") or ""),
                           "unit": str(v.get("unit") or "1")},
                  quantiles=_table(spec.get("quantiles")))
        st["domain"] = _rows(spec.get("parameters"), "parameter")
    else:                                                    # statistic
        t = spec.get("target") if isinstance(spec.get("target"), dict) else {}
        dist = spec.get("distribution") if isinstance(spec.get("distribution"), dict) else {}
        parts["statistic"] = {"label": "The statistic", "text": _text(spec.get("exact"), "expression", fid,
                                                                      "exact.expression")}
        params = dist.get("parameters") if isinstance(dist.get("parameters"), dict) else {}
        for k, e in params.items():
            parts[f"parameter:{k}"] = {"label": f"Parameter {k} of the distribution", "text": str(e)}
        name = _text(t, "name", fid, "target.name")
        st.update(text=f"{name} = {parts['statistic']['text']}",
                  distribution={"name": _text(dist, "name", fid, "distribution.name"),
                                **({"ref": dist["ref"]} if isinstance(dist.get("ref"), str) else {}),
                                "parameters": {str(k): str(e) for k, e in params.items()},
                                "under": one_line(dist.get("under") or ""), "source": _source(dist)},
                  critical_values=_table(spec.get("critical_values")))
        st["domain"] = _rows(spec.get("inputs"), "input")
    st["parts"] = parts
    cons = spec.get("constraints")
    st["constraints"] = [" ".join(c.split()) for c in cons if isinstance(c, str)] if isinstance(cons, list) else []
    proof = spec.get("proof")
    if isinstance(proof, dict) and proof.get("source"):      # a published proof the spec cites: cited, never checked here
        st["published_proof"] = {"source": one_line(proof["source"]), "checked_by_nullius": False}
    return st


def support_words(x: str, sup: list, whole: bool) -> str:
    lo, hi = sup
    noun = "whole numbers" if whole else "real numbers"
    if _inf(lo) and _inf(hi):
        return "every whole number" if whole else "every real number"
    if _inf(hi):
        return f"{noun} {x} ≥ {num(lo)}"
    if _inf(lo):
        return f"{noun} {x} ≤ {num(hi)}"
    return f"{noun} {x} from {num(lo)} to {num(hi)}"


def entry(spec: dict, spec_url: str) -> dict:
    """A spec of one of KINDS, in the shape library.entries() reads (as library.spec_entries gives a formula)."""
    kind = kind_of(spec)
    checked = spec.get("_checked") if isinstance(spec.get("_checked"), dict) else {}
    rev = checked.get("review") if isinstance(checked.get("review"), dict) else {}
    result = checked.get("checks") if isinstance(checked.get("checks"), dict) else {}
    return {"kind": kind, "fields": spec.get("fields") or ["general"], "computes": spec.get("computes", ""),
            "title": spec.get("title"), "plain": spec.get("plain", ""), "statement": statement(spec, kind),
            "result": result, "lineage": spec.get("lineage") or [], "in_use": [],
            "known_values": spec.get("known_values") or [], "sources": spec.get("sources") or [],
            "checked": {"author": checked.get("author"), "reviewer": rev.get("by"), "review": rev.get("verdict"),
                        "reference": rev.get("standard_reference"), "spec": spec_url},
            "spec_links": spec.get("links") or []}


# ---- the engine's status ----------------------------------------------------------------------------------------------

def _usable(st, fid: str, where: str) -> dict:
    """A status object from the engine, or the build stops: a refuted entry and one that is not established are never
    published, and a status the site cannot read is never guessed at."""
    level = st.get("level") if isinstance(st, dict) else None
    said = one_line(st.get("summary") or "")[:300] if isinstance(st, dict) else ""
    if level == "refuted":
        raise SystemExit(f"refused: {fid[:60]!r} is refuted ({where}): {said} A refuted statement is never published as "
                         "an entry; take its spec out of library/specs/")
    if level == "not established":
        raise SystemExit(f"refused: {fid[:60]!r} is not established ({where}): {said} An entry that failed a check is "
                         "never published; take its spec out of library/specs/ until it passes")
    if level not in LEVELS:
        raise SystemExit(f"refused: {fid[:60]!r} has a status of level {str(level)[:40]!r} ({where}); the site shows "
                         f"only {', '.join(LEVELS)}")
    if not isinstance(st.get("summary"), str) or not st["summary"].strip():
        raise SystemExit(f"refused: the status of {fid[:60]!r} ({where}) has no summary: its sentence is the engine's "
                         "own, so the site has nothing to show")
    return st


def engine_status(fid: str, result: dict | None, pure_form: dict | None) -> dict | None:
    """The engine's status for an entry, from the pure form and from the validation result kept in its spec. Either
    saying refuted or not established stops the build. When both are there and their levels differ (a proof search is
    not timed the same on every machine), the lesser claim is shown, never the greater."""
    found = []
    if isinstance(pure_form, dict):
        if pure_form.get("validated") is False:
            raise SystemExit(f"refused: {fid[:60]!r} did not pass its checks (library/pure/{fid}.json says validated: "
                             "false); it is never published as an entry")
        if pure_form.get("status") is not None:
            found.append(_usable(pure_form["status"], fid, f"library/pure/{fid}.json"))
    if isinstance(result, dict) and result:
        if result.get("passed") is False:
            raise SystemExit(f"refused: {fid[:60]!r} did not pass its checks (the validation result in its spec); it is "
                             "never published as an entry")
        if result.get("status") is not None:
            found.append(_usable(result["status"], fid, "the validation result in its spec"))
    if not found:
        return None
    pick = max(found, key=lambda s: LEVELS.index(s["level"]))      # max index: the weakest level
    if len({s["level"] for s in found}) > 1:
        print(f"warning: {fid}: its pure form and its spec give different levels "
              f"({', '.join(s['level'] for s in found)}); the site shows the lesser, {pick['level']!r}", file=sys.stderr)
    return pick


def site_status(v: dict) -> str:
    """The site's accuracy status for an entry of these kinds: one of STATUSES, decided by the engine's level alone."""
    st = v.get("status") or {}
    level = st.get("level")
    if level == "proven":
        if v.get("kind") in ("identity", "closed-form"):
            return PROVEN_IDENTITY
        if v.get("kind") == "inequality":
            return PROVEN_INEQUALITY
        raise SystemExit(f"refused: {str(v.get('id'))[:60]!r} is a {v.get('kind')} at level 'proven'; the site has no "
                         "wording for what would be proven about it, and will not invent one")
    if level == "proven in part":
        return PROVEN_IN_PART
    if level == "checked":
        return CHECKED
    raise SystemExit(f"refused: {str(v.get('id'))[:60]!r} has no status from the engine (neither library/pure/"
                     f"{v.get('id')}.json nor the validation result in its spec carries one); run `nullius pure` on "
                     "the library before building")


def short_status(v: dict) -> str:
    """A few words for a list row, the catalogue and the map, from the level and the counts the engine reports; the
    full sentence is always status.summary."""
    st = v.get("status") or {}
    status = site_status(v)
    pts = st.get("points") if isinstance(st.get("points"), dict) else {}
    if st["level"] == "proven":
        return f"proven by Nullius ({one_line(st.get('method') or 'its own proof')})"
    if st["level"] == "proven in part":
        return "proven in part, checked beyond"
    n = pts.get("total") if isinstance(pts.get("total"), int) else None
    m = pts.get("parameter_points") if isinstance(pts.get("parameter_points"), int) else None
    if n is not None:
        return f"checked at {n:,} point{'' if n == 1 else 's'}, not a proof"
    if m is not None:
        return f"checked at {m:,} choice{'' if m == 1 else 's'} of the parameters, not a proof"
    return status


_PROVEN = re.compile(r"\bprov(?:en|ed)\b", re.I)
# What a test value says about its own digits, on a page and in a record. It is about one number, not the statement.
_VALUE_PROVEN = re.compile(r'\bproven to \d{1,2} digits?\b|"certainty": "proven"|'
                           r"\bProven: every step was done in ball arithmetic\b")


def says_proven(text, level: str = "checked") -> list[str]:
    """Where a text says "proven" or "proved" as a claim that the level does not carry. Nothing at level "proven".
    Below it, "not proven" is always allowed (the engine's own "Checked, not proven"), and at level "proven in part"
    so is "proven in part"; so is what a test value says of its own digits ("proven to 30 digits"). Returns the offending snippets, each with a few words around it."""
    if level == "proven":
        return []
    t = _VALUE_PROVEN.sub("", str(text or ""))
    out = []
    for m in _PROVEN.finditer(t):
        before, after = t[max(0, m.start() - 4):m.start()].lower(), t[m.end():m.end() + 8].lower()
        if before.endswith("not ") or (level == "proven in part" and after.startswith(" in part")):
            continue
        out.append(t[max(0, m.start() - 40):m.end() + 30].strip())
    return out


def pure_summary(ps: dict | None) -> dict | None:
    """What a page and an agent need from the pure form of a statement; the whole of it is formulas/pure/<id>.json."""
    if not isinstance(ps, dict):
        return None
    keep = ("fingerprint", "format", "text", "latex", "mathml", "python", "symbols", "constants", "functions", "checks")
    out = {k: ps.get(k) for k in keep}
    out["test_values"] = (ps.get("test_values") or [])[:20]
    for k in ("relation", "target", "constant_values", "test_values_version", "test_value_checks", "python_digits"):
        if ps.get(k):
            out[k] = ps[k]
    return out


def attach(v: dict, pure_form: dict | None, pure_url: str) -> None:
    """Give an entry the engine's status and the pure form of its statement (in place). Stops the build for a refuted
    entry, one that is not established, one with no status at all, and a pure form that is not of this entry's kind."""
    fid = v["id"]
    if isinstance(pure_form, dict):
        if pure_form.get("kind") != v["kind"] or not isinstance(pure_form.get("statement"), dict):
            raise SystemExit(f"refused: library/pure/{fid}.json is not the pure form of a {v['kind']} (its kind is "
                             f"{str(pure_form.get('kind'))[:40]!r}); run `nullius pure` again")
    st = engine_status(fid, v.pop("_result", None), pure_form)
    if st is not None:
        v["status"] = st
    site_status(v)                                           # no status, or one the site cannot word: the build stops
    level = v["status"]["level"]
    # A spec never says a statement is proven: Nullius reports what it proved or checked (the engine's rule for
    # authors). Where the spec's own title or description says so and the status does not, the build stops; its
    # plain-words line is withheld instead, since the page reads well without it.
    for key in ("title", "computes"):
        if says_proven(v.get(key), level):
            raise SystemExit(f"refused: the {key} of {fid[:60]!r} says proven or proved "
                             f"({says_proven(v.get(key), level)[0]!r}), and Nullius's status for it is {level!r}; "
                             "reword the spec: it states the result, and Nullius reports what it proved or checked")
    if says_proven(v.get("plain"), level):
        print(f"warning: {fid}: its 'plain' line says proven or proved, and its status is {level!r}; the line is not "
              "shown", file=sys.stderr)
        v["plain"] = ""
    if isinstance(pure_form, dict):
        ps = pure_form["statement"]
        v["pure"] = {"statement": pure_summary(ps), "all_checks_passed": pure_form.get("all_checks_passed"),
                     "file": pure_url}
    else:
        v["pure"] = None


def record(fid: str, cur: dict, title: str, plain: str, lean, site: str) -> dict:
    """The library entry of a spec of these kinds (formulas/<id>.json): the statement and its status in place of the
    exact definition and the most exact formula of a formula's entry."""
    kind = cur["kind"]
    result = cur.get("result") or {}
    st = cur["statement"]
    v = {"id": fid, "kind": kind, "title": title, "computes": cur["computes"], SAYS[kind]: cur["computes"],
         "plain": plain, "fields": cur["fields"], "statement": st,
         "status": engine_status(fid, result, None),         # the pure form's, when there is one, is added by attach()
         "checks": [{"check": one_line(c.get("check")), "passed": c.get("passed") is True,
                     "note": one_line(c.get("note") or "")}
                    for c in result.get("checks") or [] if isinstance(c, dict)],
         "lean": lean, "lineage": cur.get("lineage") or [], "checked": cur.get("checked"),
         "published_values": cur.get("known_values") or [], "_result": result,
         "links": [], "page": f"{site}formulas/{fid}.html", "json": f"{site}formulas/{fid}.json"}
    if v["status"] is None:
        del v["status"]
    return v


def accuracy(v: dict, base: str) -> dict:
    """The site's unified accuracy object for an entry of these kinds. There is no error to quote: value and
    percent_text are null. status is one of STATUSES; level and method (the sentence) are the engine's own words."""
    st = v.get("status") or {}
    status = site_status(v)
    spec_url = (v.get("checked") or {}).get("spec")
    a = {"status": status, "value": None, "unit": "relative fraction", "percent_text": None,
         "range": st.get("domain"), "method": st["summary"],
         "evidence_url": (v.get("pure") or {}).get("file") or spec_url or v.get("page") or f"{base}formulas/{v['id']}.html",
         "applies_to": "statement", "kind": v["kind"], "level": st["level"], "text": short_status(v)}
    if st.get("method"):
        a["engine_method"] = st["method"]
    if st.get("not_checked"):
        a["not_checked"] = [one_line(x) for x in st["not_checked"] if isinstance(x, str)]
    return a


# ---- the page ----------------------------------------------------------------------------------------------------------

CSS = """
.kchip{color:var(--fg);font-weight:600}
.kstat{background:var(--card);border-radius:18px;padding:min(1.125rem,4.5vw) min(1.375rem,4.5vw);margin:0 0 1.125rem}
.kbadge{display:inline-block;font-size:0.8125rem;font-weight:600;letter-spacing:.01em;border-radius:999px;padding:0.1875rem 0.6875rem;margin:0 0 0.5rem;border:1px solid var(--line);color:var(--fg);background:var(--bg)}
.kstat[data-level="proven"] .kbadge{color:var(--ok);border-color:var(--ok)}
.kstat[data-level="proven in part"] .kbadge{color:var(--acc);border-color:var(--acc)}
.kstat p{margin:0 0 0.5rem}.kstat p:last-child{margin-bottom:0}
.kstat h2{font-size:1.0625rem;margin:0.875rem 0 0.25rem;letter-spacing:0}.kstat ul{margin:0}
.kgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.75rem;margin:0.75rem 0}
.kgrid .parts{margin:0}@media (max-width:46em){.kgrid{grid-template-columns:1fr}}
.ktext{font:0.875rem/1.55 ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere}
.kwith{font-size:0.9375rem;margin:0.625rem 0 0}.kpt{white-space:nowrap}
.kh3{margin:1.125rem 0 0.375rem;font-size:1.0625rem}.kafter{margin-top:0.875rem}
@media (min-width:40.01em){table.r.kv th:not(:last-child),table.r.kv td:not(:last-child){white-space:nowrap;overflow-wrap:normal;padding-right:1rem}}
"""

_MATH = re.compile(r"^\s*<math\b[^>]*>(.*)</math>\s*$", re.S)


def _inner(mathml, where: str) -> str:
    """The inside of one typeset expression of the pure form, cleaned: what goes between <math> and </math>."""
    import library
    m = _MATH.match(library._unify_mathml(sanitize_mathml(mathml or "", where)))
    return m.group(1) if m else ""


def _mi(name: str) -> str:
    """A symbol's name as MathML, as the formula pages typeset names (Greek letters, subscripts)."""
    import library
    return library._ast_to_mml(ast.Name(id=str(name), ctx=ast.Load()), set(), {})


def _eq(inner: str, label: str, text: str = "") -> str:
    """One typeset line (wide ones scroll sideways, as on formula pages), or the text form where there is no pure form."""
    if inner:
        return f'<div class="eq"><math display="block" aria-label="{E(label)}"><mrow>{inner}</mrow></math></div>'
    return f'<p class="ktext">{E(text or label)}</p>'


def statement_lines(v: dict) -> list[dict]:
    """The statement as lines to show and to copy: {"key", "label", "mathml" (inner, or ""), "text", "latex"}."""
    st = v["statement"]
    kind, parts = v["kind"], st["parts"]
    ps = ((v.get("pure") or {}).get("statement") or {})
    mm, tx, lx = ps.get("mathml") or {}, ps.get("text") or {}, ps.get("latex") or {}
    import library
    t = lambda k: tx.get(k) or parts[k]["text"]              # noqa: E731 - the canonical text, else as written
    inner = lambda k: _inner(mm.get(k), v["id"])             # noqa: E731
    out = []
    if kind in ("identity", "inequality"):
        rel = st["relation"]
        both = inner("lhs") and inner("rhs")
        out.append({"key": "statement", "label": "", "text": f"{t('lhs')} {rel} {t('rhs')}",
                    "mathml": f"{inner('lhs')}<mo>{REL_MO[rel]}</mo>{inner('rhs')}" if both else "",
                    "latex": f"{lx['lhs']} {REL_LATEX[rel]} {lx['rhs']}" if lx.get("lhs") and lx.get("rhs") else ""})
    elif kind == "closed-form":
        name = (v.get("_target") or v.get("target") or {}).get("name") or ""
        for k in ("definition", "closed_form"):
            out.append({"key": k, "label": parts[k]["label"], "text": f"{name} = {t(k)}",
                        "mathml": f"{_mi(name)}<mo>=</mo>{inner(k)}" if inner(k) else "",
                        "latex": f"{library._latex_sym(name)} = {lx[k]}" if lx.get(k) else ""})
    elif kind == "distribution":
        x = st["variate"]["symbol"]
        xm, xl = _mi(x), library._latex_sym(x)
        head = {"pmf": (f"<mi>P</mi><mo>(</mo><mi>X</mi><mo>=</mo>{xm}<mo>)</mo>", f"P(X = {xl})", f"pmf({x})"),
                "pdf": (f"<mi>f</mi><mo>(</mo>{xm}<mo>)</mo>", f"f({xl})", f"pdf({x})"),
                "cdf": (f"<mi>F</mi><mo>(</mo>{xm}<mo>)</mo>", f"F({xl})", f"cdf({x})"),
                "mean": ('<mi mathvariant="normal">E</mi><mo>[</mo><mi>X</mi><mo>]</mo>', "\\operatorname{E}[X]", "mean"),
                "variance": ('<mi mathvariant="normal">Var</mi><mo>[</mo><mi>X</mi><mo>]</mo>', "\\operatorname{Var}[X]",
                             "variance")}
        for k in (st["density"], "cdf", "mean", "variance"):
            if k not in parts:
                continue
            hm, hl, ht = head[k]
            if parts[k].get("undefined"):
                out.append({"key": k, "label": parts[k]["label"], "text": f"{ht} is undefined", "mathml": "",
                            "latex": "", "undefined": True})
                continue
            out.append({"key": k, "label": parts[k]["label"], "text": f"{ht} = {t(k)}",
                        "mathml": f"{hm}<mo>=</mo>{inner(k)}" if inner(k) else "",
                        "latex": f"{hl} = {lx[k]}" if lx.get(k) else ""})
    else:                                                    # statistic
        name = (v.get("_target") or v.get("target") or {}).get("name") or ""
        out.append({"key": "statistic", "label": "", "text": f"{name} = {t('statistic')}",
                    "mathml": f"{_mi(name)}<mo>=</mo>{inner('statistic')}" if inner("statistic") else "",
                    "latex": f"{library._latex_sym(name)} = {lx['statistic']}" if lx.get("statistic") else ""})
    return out


def _copies(v: dict, lines: list[dict]) -> str:
    """Copy the statement as LaTeX, Python or text, as on formula pages: every line shown, in the order shown."""
    import library
    ps = ((v.get("pure") or {}).get("statement") or {})
    what = f"the {LABEL[v['kind']].lower()}"
    latex = "\n".join(l["latex"] for l in lines if l.get("latex"))
    text = "\n".join(l["text"] for l in lines if l.get("text"))
    code = []
    for k, src in (ps.get("python") or {}).items():
        if not isinstance(src, str) or not src.strip() or k.startswith("parameter:"):
            continue
        name = library._py_ident(k)
        label = (v["statement"]["parts"].get(k) or {}).get("label") or k
        code.append(f"# {v['title']}: {label[:1].lower() + label[1:]}\n"
                    + re.sub(r"^def f\(", f"def {name}(", src.rstrip(), count=1, flags=re.M))
    python = "\n\n".join(code)
    if "mp." in python:
        python = "import mpmath as mp\n\n" + python
    btns = [(f"Copy {what} as LaTeX", latex, "Copy LaTeX"), (f"Copy {what} as Python", python, "Copy Python"),
            (f"Copy {what} as text", text, "Copy text")]
    return '<div class="copies">' + "".join(library._copy(a, b, c) for a, b, c in btns if b) + '</div>'


def status_block(v: dict) -> str:
    """The status near the top of the page: a badge for the level, the engine's sentence word for word, and what the
    engine did not check, in its own words."""
    st = v["status"]
    site_status(v)
    nc = [x for x in st.get("not_checked") or [] if isinstance(x, str) and x.strip()]
    not_checked = ('<h2>Not checked</h2><ul class="l">' + "".join(f"<li>{E(x)}</li>" for x in nc) + "</ul>") if nc else ""
    return (f'<div class="kstat" id="status" role="note" data-level="{E(st["level"])}">'
            f'<span class="kbadge">{E(BADGE[st["level"]])}</span>'
            f'<p class="ksum">{E(st["summary"])}</p>{not_checked}</div>')


def require_status(page: str, v: dict) -> str:
    """The page, unless it would misstate the entry: then the build stops. The engine's sentence must be on it word for
    word; the badge must be the level's own; and below level 'proven' no badge may say Proven."""
    st = v["status"]
    fid = str(v.get("id"))[:60]
    if E(st["summary"]) not in page or 'id="status"' not in page:
        raise SystemExit(f"refused: the page of {fid!r} was rendered without the engine's status sentence")
    if f'<span class="kbadge">{E(BADGE[st["level"]])}</span>' not in page:
        raise SystemExit(f"refused: the page of {fid!r} was rendered without the badge of its level")
    if st["level"] != "proven" and '<span class="kbadge">Proven</span>' in page:
        raise SystemExit(f"refused: the page of {fid!r} says Proven, and its level is {st['level']!r}")
    for x in st.get("not_checked") or []:
        if isinstance(x, str) and x.strip() and E(x) not in page:
            raise SystemExit(f"refused: the page of {fid!r} leaves out something the engine did not check")
    return page


def _domain_table(v: dict) -> str:
    """Each input (or parameter) with the set it ranges over, its meaning, and the constraints that tie inputs together."""
    st = v["statement"]
    rows = st.get("domain") or []
    if not rows and not st.get("constraints"):
        return ""
    import library
    units = any(r.get("unit") not in ("", "1") for r in rows)
    head = "Parameter" if v["kind"] == "distribution" else "Input"
    body = "".join(
        f'<tr><td class="sym" data-label="{head}">{library._sym_html(r["symbol"])}</td>'
        f'<td data-label="Set">{E(r["set"])}</td><td data-label="Meaning">{E(r["meaning"])}</td>'
        + (f'<td data-label="Unit (SI)">{library._unit_html(r["unit"])}</td>' if units else "") + '</tr>' for r in rows)
    table = (f'<table class="r stack"><thead><tr class="hd"><th>{head}</th><th>Set</th><th>Meaning</th>'
             + ("<th>Unit (SI)</th>" if units else "") + f'</tr></thead><tbody>{body}</tbody></table>') if rows else ""
    cons = st.get("constraints") or []
    with_ = (f'<p class="kwith"><b>With the constraint{"" if len(cons) == 1 else "s"}:</b> '
             + ", ".join(f'<span class="kpt">{E(rel_words(c))}</span>' for c in cons) + '</p>') if cons else ""
    return table + with_


def _domain_box(v: dict, title: str) -> str:
    inner = _domain_table(v)
    return f'<div class="box" id="domain"><h2>{E(title)}</h2>{inner}</div>' if inner else ""


def _value_table(title: str, rows: list[dict], first: str, value: str, note: str = "") -> str:
    """Published table values with their sources (quantiles, critical values), as the spec states them."""
    if not rows:
        return ""
    body = "".join(
        f'<tr><td data-label="{first}">{E(point(r.get("at") or {}))}</td>'
        f'<td data-label="p">{E(num(r["p"])) if "p" in r else ""}</td>'
        f'<td data-label="{value}"><b>{E(num(r["value"]))}</b></td>'
        f'<td data-label="Source">{E(r.get("source") or "")}</td></tr>' for r in rows)
    return (f'<h3 class="kh3">{E(title)}</h3>'
            + (f'<p class="note">{E(note)}</p>' if note else "")
            + f'<table class="r stack kv"><thead><tr class="hd"><th>{first}</th><th>p</th><th>{value}</th><th>Source</th>'
              f'</tr></thead><tbody>{body}</tbody></table>')


def _published(v: dict) -> str:
    vals = [k for k in v.get("published_values") or [] if isinstance(k, dict) and "value" in k]
    if not vals:
        return ""
    labels = {k: p["label"] for k, p in v["statement"]["parts"].items()}
    items = ""
    for k in vals:
        of = labels.get(k.get("of") or "", "")
        at = point(k["at"]) if isinstance(k.get("at"), dict) and k["at"] else ""
        items += (f'<li><b>{E(num(k["value"]))}</b>' + (f' ({E(of[:1].lower() + of[1:])})' if of else "")
                  + (f' at {E(at)}' if at else "")
                  + f' &mdash; {E(k.get("source") or "")}</li>')
    return f'<p class="kafter">Published values it reproduces:</p><ul class="l">{items}</ul>'


def _test_values(v: dict) -> str:
    ps = ((v.get("pure") or {}).get("statement") or {})
    tv = [t for t in ps.get("test_values") or [] if isinstance(t, dict) and isinstance(t.get("values"), dict)]
    if not tv:
        return ""
    keys = [k for k in v["statement"]["parts"] if any(k in t["values"] for t in tv)]
    name = lambda k: (k.split(":", 1)[1] if k.startswith("parameter:") else k).replace("_", " ")   # noqa: E731

    import library
    hows = set()

    def cell(x):
        if not isinstance(x, dict):
            return ""
        if "exact" in x:
            return f'<code>{E(x["exact"])}</code> <span class="plain">exact</span>'
        if "digits" in x:
            hows.add(x.get("certainty"))
            return f'<code>{E(x["digits"])}</code>{library.known_html(x, "digits_known")}'
        return '<span class="plain">no value here</span>'
    rows = "".join(
        f'<tr><td data-label="At"><code>{E(", ".join(f"{a}={b}" for a, b in (t.get("at") or {}).items()))}</code></td>'
        + "".join(f'<td{" class=ex" * ("exact" in (t["values"].get(k) or {}))} data-label="{E(name(k))}">'
                  f'{cell(t["values"].get(k))}</td>' for k in keys) + '</tr>'
        for t in tv[:5])
    return (f'<details><summary>Test values to check any copy against</summary><table class="r stack tvk"><thead>'
            f'<tr class="hd"><th>at</th>' + "".join(f"<th>{E(name(k))}</th>" for k in keys)
            + f'</tr></thead><tbody>{rows}</tbody></table><p class="note">{min(5, len(tv))} shown; all {len(tv)}, '
              'exact fractions where the expression is exact; elsewhere each value says how many digits are known: '
              f'<a href="pure/{E(v["id"])}.json">pure/{E(v["id"])}.json</a></p>'
              f'<p class="note">Each input is the exact number shown. {E(library.means(hows))}</p></details>')


def _master_note(v: dict) -> str:
    import library
    ps = ((v.get("pure") or {}).get("statement") or {})
    if not ps.get("fingerprint"):
        return ""
    return library.master_note(ps, v["id"], "to agree with it")


def _symbols_box(v: dict) -> str:
    """The constants and functions the statement uses, from its pure form (its inputs are in the domain table)."""
    import library
    ps = ((v.get("pure") or {}).get("statement") or {})
    rows = ""
    for k in ps.get("constants") or []:
        info = library.CONSTANT_INFO.get(k)
        csym, cmean, cunit = info if info else (library._sym_html(k), "named constant", "dimensionless")
        rows += (f'<tr><td class="sym" data-label="Symbol">{csym}</td><td data-label="Meaning">{cmean}</td>'
                 f'<td data-label="Unit (SI)">{cunit}</td></tr>')
    for k, d in (ps.get("functions") or {}).items():
        rows += library._fn_row(k, d)
    if not rows:
        return ""
    return ('<h3 class="kh3">Constants and functions</h3>'
            '<table class="r stack"><thead><tr class="hd"><th>Symbol</th><th>Meaning</th><th>Unit (SI)</th></tr></thead>'
            f'<tbody>{rows}</tbody></table>')


def _statement_box(v: dict) -> str:
    """The statement itself, typeset: one box, laid out for its kind. The lines, the copy buttons, what is published
    for it, then the master it is generated from, test values, and the constants and functions it uses."""
    import library
    st, kind = v["statement"], v["kind"]
    lines = statement_lines(v)
    says = f'<p><b>What it {SAYS[kind]}:</b> {E(library.cap(one_line(v["computes"])))}.</p>' if v.get("computes") else ""
    src = f'<p class="note">Stated in: {E(st["source"])}</p>' if st.get("source") else ""
    plain = (f'<details><summary>As plain text</summary><p class="ktext">'
             + "<br>".join(E(l["text"]) for l in lines) + '</p></details>') if any(l["mathml"] for l in lines) else ""
    copies = _copies(v, lines) + plain
    spec_url = (v.get("checked") or {}).get("spec")
    tail = (_master_note(v) + _test_values(v) + _symbols_box(v)
            + (f'<p class="kafter">{link(spec_url, "The entry as checked (its spec) &#x203A;")}</p>' if spec_url else ""))
    if kind in ("identity", "inequality"):
        l = lines[0]
        eq = ""
        if kind == "inequality" and st.get("equality"):
            pts = "; ".join(f'<span class="kpt">{E(point(e["at"]))}</span>' for e in st["equality"])
            eq = (f'<p><b>Equality holds at:</b> {pts} '
                  '<span class="plain">(each stated point is checked: the two sides are equal there)</span></p>')
        return (f'<div class="box" id="statement"><h2>The {LABEL[kind].lower()}</h2>{says}'
                f'{_eq(l["mathml"], l["text"], l["text"])}{eq}{src}{copies}{_published(v)}{tail}</div>')
    if kind == "closed-form":
        cards = "".join(f'<div class="parts"><p class="part-lbl">{E(l["label"])}</p>'
                        f'{_eq(l["mathml"], l["text"], l["text"])}</div>' for l in lines)
        return (f'<div class="box" id="statement"><h2>{E(lines[0]["label"])} and its closed form</h2>{says}'
                f'<div class="kgrid">{cards}</div>{src}{copies}{_published(v)}{tail}</div>')
    if kind == "distribution":
        var = st["variate"]
        params = _domain_table(v)
        params = f'<h3 class="kh3">Parameters</h3>{params}' if params else ""
        sup = (f'<p class="kafter"><b>Support:</b> {E(var["set"])}'
               + (f' <span class="plain">({E(var["meaning"])})</span>' if var.get("meaning") else "") + '</p>')
        rows = ""
        for l in lines:
            note = (' <span class="plain">P(X &le; ' + E(var["symbol"]) + '), for ' + E(var["symbol"])
                    + ' in the support below its top end, where it is 1</span>') if l["key"] == "cdf" else ""
            body = ('<p>Undefined <span class="plain">(stated in the entry)</span></p>' if l.get("undefined")
                    else _eq(l["mathml"], l["text"], l["text"]))
            rows += f'<div class="part"><p class="part-lbl">{E(l["label"])}{note}</p>{body}</div>'
        return (f'<div class="box" id="statement"><h2>The distribution</h2>{says}{params}{sup}'
                f'<div class="parts">{rows}</div>{copies}'
                + _value_table("Published quantiles", st.get("quantiles") or [], "Parameters", "Quantile",
                               "The value below which the distribution puts probability p, from published tables.")
                + _published(v) + tail + '</div>')
    l = lines[0]                                             # statistic
    return (f'<div class="box" id="statement"><h2>The statistic</h2>{says}{_eq(l["mathml"], l["text"], l["text"])}'
            f'{copies}{_published(v)}{tail}</div>')


def _follows_box(v: dict) -> str:
    """For a statistic: the distribution it is stated to follow, with a link to that distribution's entry."""
    if v["kind"] != "statistic":
        return ""
    st = v["statement"]
    d = st["distribution"]
    ps = ((v.get("pure") or {}).get("statement") or {})
    name = E(d["name"])
    named = f'<a href="{E(d["ref"])}.html">{E(d.get("title") or d["name"])}</a>' if d.get("in_library") else f'<b>{name}</b>'
    params = ""
    for k, e in (d.get("parameters") or {}).items():
        inner = _inner((ps.get("mathml") or {}).get(f"parameter:{k}"), v["id"])
        params += _eq(f"{_mi(k)}<mo>=</mo>{inner}" if inner else "", f"{k} = {e}", f"{k} = {e}")
    return (f'<div class="box" id="follows"><h2>The distribution it follows</h2>'
            f'<p>{named}' + (f' <span class="plain">({name})</span>' if d.get("in_library") and d.get("title") else "")
            + (', with:' if params else '') + f'</p>{params}'
            + (f'<p><b>Under:</b> {E(d["under"])}.</p>' if d.get("under") else "")
            + (f'<p class="note">Stated in: {E(d["source"])}</p>' if d.get("source") else "")
            + _value_table("Published critical values", st.get("critical_values") or [], "At", "Critical value")
            + '</div>')


def _checked_box(v: dict) -> str:
    import library
    chk = v.get("checked") or {}
    checks = [c for c in v.get("checks") or [] if c.get("passed")]
    if not checks and not chk.get("author"):
        return ""
    who = ""
    if chk.get("author"):
        who = (f'<p>Drafted with {E(library._human_agent(chk["author"]))}; checked by Nullius (every check is listed '
               'below)' + (f'; independently reviewed with {E(library._human_agent(chk.get("reviewer") or ""))}, verdict: '
                           f'{E(chk.get("review") or "")}' if chk.get("reviewer") else "") + '.'
               + (f' Standard reference: {E(str(chk["reference"]).rstrip("."))}.' if chk.get("reference") else "") + '</p>')
    rows = "".join(f'<tr><td data-label="Check">{E(c["check"])}</td><td data-label="What Nullius found">{E(c["note"])}</td></tr>'
                   for c in checks)
    listed = (f'<details><summary>Every check Nullius ran ({len(checks)})</summary><table class="r stack"><thead>'
              '<tr class="hd"><th>Check</th><th>What Nullius found</th></tr></thead>'
              f'<tbody>{rows}</tbody></table></details>') if rows else ""
    return f'<div class="box" id="checked"><h2>How this entry was checked</h2>{who}{listed}</div>'


def _sources_box(v: dict) -> str:
    import library
    lineage = "".join(f'<li><b>{E(library.cap(str(s.get("stage") or "")))}:</b> {E(readable(s.get("what") or ""))}. '
                      f'<span class="plain">{E(s.get("source") or "")}</span></li>'
                      for s in v.get("lineage") or [] if isinstance(s, dict))
    sources = "".join(f"<li>{E(s)}</li>" for s in v.get("sources") or [] if isinstance(s, str))
    if not lineage and not sources:
        return ""
    return ('<div class="box" id="sources"><h2>Where it comes from</h2>'
            + (f'<ul class="l">{lineage}</ul>' if lineage else "")
            + (f'<ul class="l">{sources}</ul>' if sources else "") + '</div>')


def _links_box(v: dict) -> str:
    import library
    links = ""
    for l_ in v.get("links") or []:
        target = (f'<a href="{E(l_["to"])}.html">{E(pretty_math_prose(l_["to_title"]))}</a>' if l_["kind"] == "formula"
                  else f'<a href="map.html#{E(l_["to"])}">{E(pretty_math_prose(l_["to_title"]))}</a>')
        verb = l_["type"] if l_["direction"] == "out" else library.REVERSE.get(l_["type"], l_["type"])
        note = pretty_math_prose(l_["note"]) if l_.get("note") else ""
        links += f'<li><b>{E(library.cap(verb))}</b> {target}{(": " + E(note)) if note else ""}</li>'
    return (f'<div class="box"><h2>Connected to</h2><ul class="l">{links}</ul><p><a href="map.html">The relationship '
            'map &#x203A;</a></p></div>') if links else ""


def page(lib: dict, v: dict, css: str) -> str:
    """The page of an identity, an inequality, a closed form, a distribution or a statistic."""
    import findable                      # here, not at the top: findable imports library, which imports this module
    import library
    from map_page import map_back
    kind = v["kind"]
    chips = f'<span class="chip kchip">{E(LABEL[kind])}</span>' + "".join(
        f'<span class="chip">{E(lib["fields"][f])}</span>' for f in v["fields"])
    where = "Its inputs" if kind == "statistic" else "Where it holds"
    body = (f'<p class="crumbs"><a href="index.html">&#x2039; Formula library</a></p>{map_back(v["id"])}'
            f'<h1>{E(v["title"])}</h1><p class="sub">{E(v.get("plain") or library.cap(v["computes"]))}</p>'
            f'{library.claim_banner(v)}<div class="chips">{chips}</div>{status_block(v)}'
            f'{_statement_box(v)}{"" if kind == "distribution" else _domain_box(v, where)}{_follows_box(v)}{library._lean_box(v)}{_checked_box(v)}'
            f'{_sources_box(v)}{_links_box(v)}{findable.cite_box(v)}'
            f'<p class="note">For agents: <a href="{E(v["id"])}.json">{E(v["id"])}.json</a> &middot; its kind is '
            f'<code>{E(kind)}</code>, its status <code>{E(site_status(v))}</code></p>{library.EQ_SCRIPT}')
    alt = f'<link rel="alternate" type="application/json" href="{E(v["id"])}.json"><style>{CSS}</style>'
    html_ = library._shell(findable.page_title(lib, v), body, css, findable.page_description(lib, v), alt)
    return library.require_banner(require_status(html_, v), v)


# ---- verify: the guarantees above, checked on a built site (findable.verify runs this) ----------------------------------

_DROP = re.compile(r"<(script|style)\b.*?</\1>", re.S)
_TAG = re.compile(r"<[^>]+>")


def visible(page: str) -> str:
    """The words a reader sees on a page: scripts and styles dropped, tags dropped, entities decoded."""
    import html as _html
    return re.sub(r"\s+", " ", _html.unescape(_TAG.sub(" ", _DROP.sub(" ", page))))


def verify(out, formulas: dict) -> list[str]:
    """Every problem found in a built site with what this module guarantees about entries of mathematics and
    statistics; an empty list means all hold. out: the built site (a Path); formulas: all.json's formulas."""
    import json
    bad = []
    for fid, v in formulas.items():
        acc = v.get("accuracy") or {}
        if not is_kind(v):
            if v.get("kind") not in (None, "formula"):
                bad.append(f"formulas/{fid}.json: its kind {v.get('kind')!r} is not one the site knows")
            if acc.get("status") in STATUSES:
                bad.append(f"formulas/{fid}.json: a formula carries the status of a statement, {acc.get('status')!r}")
            continue
        st = v.get("status") if isinstance(v.get("status"), dict) else {}
        level = st.get("level")
        if level not in LEVELS:                              # refuted, not established, or none: never an entry
            bad.append(f"formulas/{fid}.json: published at level {level!r}; only {', '.join(LEVELS)} are entries")
            continue
        lab = acc.get("status") not in STATUSES              # a lab's report keeps the lab's status
        want = {"proven": (PROVEN_IDENTITY, PROVEN_INEQUALITY), "proven in part": (PROVEN_IN_PART,),
                "checked": (CHECKED,)}[level]
        if not lab and acc.get("status") not in want:
            bad.append(f"formulas/{fid}.json: accuracy status {acc.get('status')!r} is not the status of level {level!r}")
        if acc.get("level") != level or (not lab and acc.get("method") != st.get("summary")):
            bad.append(f"formulas/{fid}.json: accuracy does not carry the engine's level and sentence")
        if acc.get("value") is not None or acc.get("percent_text") is not None:
            bad.append(f"formulas/{fid}.json: a statement has no error, and its accuracy gives one")
        stt = v.get("statement") if isinstance(v.get("statement"), dict) else {}
        if stt.get("kind") != v["kind"] or not stt.get("parts") or not isinstance(stt.get("domain"), list):
            bad.append(f"formulas/{fid}.json: no statement with its parts and its domain")
        if any(c.get("passed") is not True for c in v.get("checks") or []):
            bad.append(f"formulas/{fid}.json: lists a check that did not pass")
        for key in ("exact_definition", "most_exact_formula", "proven_error_bound"):
            if key in v:
                bad.append(f"formulas/{fid}.json: a statement carries {key}, which only a formula has")
        try:
            page = (out / "formulas" / f"{fid}.html").read_text()
            raw = (out / "formulas" / f"{fid}.json").read_text()
        except OSError as e:
            bad.append(f"formulas/{fid}: {e}")
            continue
        text = visible(page)
        if E(st.get("summary") or "") not in page:
            bad.append(f"formulas/{fid}.html: the engine's status sentence is not on the page word for word")
        if f'<span class="kbadge">{E(BADGE[level])}</span>' not in page or f'data-level="{E(level)}"' not in page:
            bad.append(f"formulas/{fid}.html: no badge for its level, {level!r}")
        if page.find('id="status"') < 0 or page.find('id="status"') > page.find('id="statement"') > 0:
            bad.append(f"formulas/{fid}.html: the status is not above the statement")
        if level == "checked" and "Checked, not a proof" not in text[:text.find(st["summary"][:40]) + 1 or None]:
            bad.append(f"formulas/{fid}.html: does not say 'Checked, not a proof' before its status sentence")
        nc = [x for x in st.get("not_checked") or [] if isinstance(x, str) and x.strip()]
        if nc and ("<h2>Not checked</h2>" not in page or any(E(x) not in page for x in nc)):
            bad.append(f"formulas/{fid}.html: what the engine did not check is not all listed under 'Not checked'")
        if not nc and "<h2>Not checked</h2>" in page:
            bad.append(f"formulas/{fid}.html: has a 'Not checked' list, and the engine reports nothing unchecked")
        for where, body in ((f"formulas/{fid}.html", text), (f"formulas/{fid}.json", raw)):
            said = says_proven(body, level)
            if said:
                bad.append(f"{where}: says proven or proved at level {level!r}: {said[0]!r}")
        if f"<code>{E(v['kind'])}</code>" not in page or f'<span class="chip kchip">{E(LABEL[v["kind"]])}</span>' not in page:
            bad.append(f"formulas/{fid}.html: does not say its kind")
        if json.loads(raw).get("status") != st:
            bad.append(f"formulas/{fid}.json differs from its entry in all.json")
    return bad
