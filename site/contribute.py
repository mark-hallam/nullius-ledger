"""Lend your AI: the public job list and the contribute page. Standard library only.

Built by site/build.py after the other pages. Writes, under _site/contribute/:
  jobs.json    every review and spec job and the first 60 of each specialist kind (all of those are in
               jobs-prove-error.json and jobs-lean.json), for `nullius contribute` and any agent: review a formula, write a spec for a formula,
               prove the error of a formula in use (by hand), link a Lean proof (by hand)
  next.json    the first few open jobs of each kind (small enough for an agent to read whole)
  index.html   the page for people: how it works, the jobs, the formats, what the referee checks, who has contributed
  llms.txt     the same for agents, in plain steps (AGENTS.md is the same text)

Everything comes from the library and the ledger as merged, so only what the referee re-judged is counted. Reviews in
library/reviews/ carry outcomes the referee computed again before they were merged (nullius.contribute). Contributors
are counted from the ledger's own files (GitHub logins in records, reviews and specs): no tracking of any kind.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from safety import DATA_NOTE, E, clean, load_json, one_line, spec_files  # noqa: E402
import kinds  # noqa: E402 - the kinds of entry beyond a formula, and the reviewer's rules for them

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://stoodfast.com/"
LEDGER = "https://github.com/mark-hallam/nullius-ledger"
REPO = "https://github.com/mark-hallam/nullius"
RAW = "https://raw.githubusercontent.com/mark-hallam/nullius-ledger/main/"
LEAN = "https://github.com/mark-hallam/stoodfast-lean/blob/main/CONTRIBUTING.md"
ENGINE_TAG = "v0.17.1"     # the released referee the page installs; bump it with each engine release
INSTALL = f'pip install "nullius[all] @ git+https://github.com/mark-hallam/nullius@{ENGINE_TAG}"'
LICENCE = "https://github.com/mark-hallam/nullius-ledger/blob/main/LICENSE"
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
ID = re.compile(r"^[a-z0-9-]{3,60}$")
HAND_LIMIT = 60          # jobs listed per kind done by hand (the rest are counted)
# Fields that may hold identities, inequalities, closed forms, distributions and statistics as well as formulas (the
# engine's own list, nullius.library_build.MATH_FIELDS, without "mathematics", whose job reads as it always has).
KIND_FIELDS = ("number-theory", "combinatorics", "geometry", "linear-algebra", "calculus", "special-functions",
               "probability", "statistics", "information-theory")
NEXT = 5                 # jobs per kind in next.json

# The same table as nullius.contribute.MAKERS: which company made an AI, from its model name.
MAKERS = (("claude", "anthropic"), ("opus", "anthropic"), ("sonnet", "anthropic"), ("haiku", "anthropic"),
          ("fable", "anthropic"), ("gpt", "openai"), ("codex", "openai"), ("chatgpt", "openai"),
          ("gemini", "google"), ("agy", "google"), ("antigravity", "google"), ("grok", "xai"), ("llama", "meta"),
          ("mistral", "mistral"), ("deepseek", "deepseek"), ("qwen", "alibaba"), ("kimi", "moonshot"))
# The same filter as nullius.spec.SELF_MADE: a check whose source says its value was computed from the spec's own
# definition is recorded and shown as the reviewer's word, never counted as an independent confirmation.
SELF_MADE = re.compile(r"(computed|calculated|derived|evaluated|follows)\s+(directly\s+)?(from|with|using|by)\s+(the|this|"
                       r"its|our)?\s*(stated|spec|own|closed|definition|formula|exact|above|same)|identity of the "
                       r"definition|by definition", re.I)
PRIORITY = {"wrong": 1, "unsure": 1, "minor issues": 2, "correct": 3}

JUDGED = {
    "review": "Nullius computes every test in the review. A check it reproduces (to 1e-3) confirms the spec, and counts "
              "only if its source is outside the spec (a value computed from the spec's own definition is recorded as "
              "the reviewer's word, not counted); an "
              "objection counts only if the spec does not give the reviewer's value or law there (it stands); an "
              "objection with no test, or a refuted one, decides nothing. At least one test must be computable. The "
              "reviewer must be the pull request's author, the review must be of the spec as published, and the review "
              "file only grows. The verdict and the model named are shown as the reviewer's word.",
    "spec": "The six checks: it parses with only its declared names; its units are consistent; it gives the same value "
            "at 30 and 50 digits; every stated limit holds; every published value is reproduced; and it is anchored by "
            "a limit and a value from an outside source. Its id must be new, its file at library/specs/<field>/<id>.json, "
            "with no '_checked' block, and its 'contributor' the pull request's author. The maintainers then have it "
            "reviewed by an AI from another maker.",
    "prove-error": "A bound is published only when Nullius proves it (nullius certify: Arb ball arithmetic over the "
                   "whole range). The maintainers run the proof on the bound you report.",
    "lean": "The Lean kernel checks the proof; the link says exactly what is proved, what is assumed and what is not.",
}
SHORT = {"review": "every test computed again; an objection counts only if it stands (rules: kinds.review)",
         "spec": "the six checks of nullius.spec, a new id, credit to the pull request's author (rules: kinds.spec)",
         "prove-error": "published only when nullius certify proves the bound (rules: kinds.prove-error)",
         "lean": "checked by the Lean kernel (rules: kinds.lean)"}
WHAT = {"review": "Your AI checks a formula's exact definition, limits and published values, and gives at least one test "
                  "Nullius can compute: a value from an outside table or paper with its source, or the value or law where "
                  "it thinks the spec is wrong.",
        "spec": "Your AI writes the spec of a formula the library is missing: the exact definition in Nullius's language, "
                "limits, published values with their sources, and the formula in use.",
        "prove-error": "Prove the largest relative error of the formula in use against the exact definition over the "
                       "spec's whole range, with interval (Arb ball) arithmetic, as nullius certify does.",
        "lean": "Prove in Lean 4 a property of a formula's exact definition (a limit, an identity, that a root exists and "
                "is unique) and link it to the spec."}
EFFORT = {"review": "one AI call, about 2 to 5 minutes", "spec": "3 to 6 AI calls, about 5 to 15 minutes",
          "prove-error": "hours of computer time (Python and python-flint), by hand",
          "lean": "a Lean 4 proof, by hand: hours"}


def maker(text) -> str:
    t = str(text or "").lower()
    for part in re.findall(r"\(([^)]*)\)", t) + [t]:
        for key, m in MAKERS:
            if key in part:
                return m
    return "unknown"


def _read_lines(path: Path, root: Path = ROOT) -> list[dict]:
    """Every line of a JSONL file, parsed and cleaned (control, zero-width and bidi characters stripped, free text
    capped) before anything reads it. A line that does not parse stops the build, naming the file and line."""
    out = []
    for n, ln in enumerate(path.read_text().splitlines(), 1):
        if not ln.strip():
            continue
        try:
            d = clean(json.loads(ln))
        except ValueError as e:
            raise SystemExit(f"refused: {path.relative_to(root)} line {n} is not valid JSON ({e})") from None
        if isinstance(d, dict):
            out.append(d)
    return out


def load(root: Path = ROOT) -> dict:
    """Specs (with the sha256 of their files), contributed reviews, ledger records, Lean links and proven bounds."""
    specs = {}
    for f in spec_files(root):
        raw = f.read_bytes()                              # the hash is of the file as published, byte for byte
        try:
            d = clean(json.loads(raw))
        except ValueError as e:
            raise SystemExit(f"refused: {f.relative_to(root)} is not valid JSON ({e})") from None
        if isinstance(d, dict) and ID.match(str(d.get("id", ""))):
            specs[d["id"]] = {"data": d, "path": str(f.relative_to(root)), "sha256": hashlib.sha256(raw).hexdigest()}
            if kinds.kind_of(d, str(f.relative_to(root))) != "formula":
                pure = root / "library" / "pure" / f"{d['id']}.json"
                result = (d.get("_checked") or {}).get("checks") if isinstance(d.get("_checked"), dict) else None
                specs[d["id"]]["status"] = kinds.engine_status(d["id"], result if isinstance(result, dict) else None,
                                                               load_json(pure) if pure.exists() else None)
    reviews = defaultdict(list)
    for f in sorted((root / "library" / "reviews").glob("*.jsonl")):
        for r in _read_lines(f, root):
            if r.get("spec") == f.stem and LOGIN.match(str(r.get("reviewer", ""))):
                reviews[f.stem].append(r)
    records = [r for f in sorted((root / "ledger").glob("*/*.jsonl")) for r in _read_lines(f, root)]
    lean_path = root / "site" / "lean-links.json"
    lean = set(load_json(lean_path).get("specs", {})) if lean_path.exists() else set()
    certified = {f.stem for f in (root / "library" / "certified").glob("*.json")}
    wanted_path = root / "site" / "wanted.json"
    wanted = load_json(wanted_path).get("formulas", []) if wanted_path.exists() else []
    probs_path = root / "site" / "problems.json"
    problems = load_json(probs_path).get("problems", {}) if probs_path.exists() else {}
    fields_path = root / "site" / "library.json"
    fields = load_json(fields_path).get("fields", {}) if fields_path.exists() else {}
    return {"specs": specs, "reviews": dict(reviews), "records": records, "lean": lean, "certified": certified,
            "wanted": wanted, "fields": fields,
            "problem_titles": {k: one_line(v.get("title", k)) for k, v in problems.items() if isinstance(v, dict)}}


def _outcomes(r: dict) -> dict:
    """The same tally as nullius.contribute.tally: a confirmation counts only when its source is not self-made."""
    outs = [i.get("outcome") for i in r.get("issues") or [] if isinstance(i, dict) and "test" in i]
    for c in r.get("checks") or []:
        if isinstance(c, dict):
            own = c.get("outcome") == "confirmed" and SELF_MADE.search(str(c.get("source") or ""))
            outs.append("confirmed_self_made" if own else c.get("outcome"))
    t = {k: outs.count(k) for k in ("confirmed", "confirmed_self_made", "contradicted", "stands", "refuted", "untested")}
    t["counted"] = t["confirmed"] + t["contradicted"] + t["stands"] + t["refuted"]
    return t


def review_state(s: dict, community: list[dict]) -> dict:
    """Who has reviewed a spec, by maker: the maintainers' reviews (in its _checked block) and contributed reviews of
    its current version. Independent means from a different maker than the AI that wrote it."""
    ch = s["data"].get("_checked") or {}
    # a maintainer's spec names its author in _checked; a contributed spec has no _checked block and names the AI
    # that wrote it in its contributor block (nullius.contribute)
    contributor = s["data"].get("contributor") if isinstance(s["data"].get("contributor"), dict) else {}
    author = maker(ch.get("author") or contributor.get("model"))
    by = [(ch.get("review") or {}).get("by"), (ch.get("first_review") or {}).get("by")]
    by += [(r or {}).get("by") for r in ch.get("earlier_reviews") or [] if isinstance(r, dict)]
    makers = {maker(b) for b in by if b}
    # a contributed review adds its maker only if Nullius counted something in it (not self-made confirmations alone)
    # and confirmed nothing wrong: a review whose objections stand, or whose checks Nullius contradicted, shows the
    # spec needs fixing, so it never counts toward the spec being reviewed
    current = [r for r in community if r.get("spec_sha256") == s["sha256"] and _outcomes(r)["counted"]]
    objections = sum(_outcomes(r)["stands"] + _outcomes(r)["contradicted"] for r in current)
    makers |= {maker(r.get("model")) for r in current if not (_outcomes(r)["stands"] + _outcomes(r)["contradicted"])}
    indep = sorted(makers - {author, "unknown"})
    return {"author_maker": author, "independent_makers": indep, "reviewed_by": sorted({r["reviewer"] for r in current}),
            "last_verdict": str((ch.get("review") or {}).get("verdict", "")).lower() or None,
            "confirmed_objections": objections}


def _page(out: Path | None, sid: str) -> str | None:
    if out is not None and not (out / "formulas" / f"{sid}.html").exists():
        return None
    return f"{BASE}formulas/{sid}.html"


def jobs(d: dict, out: Path | None = None) -> dict:
    """The open jobs, most useful first within each kind."""
    specs, rows = d["specs"], {"review": [], "spec": [], "prove-error": [], "lean": []}
    state = {sid: review_state(s, d["reviews"].get(sid, [])) for sid, s in specs.items()}
    for sid, s in specs.items():
        st, data = state[sid], s["data"]
        if len(st["independent_makers"]) >= 2 and not st["confirmed_objections"]:
            continue
        v = st["last_verdict"]
        n_rev = len(st["independent_makers"])
        why = (f"Nullius confirmed {st['confirmed_objections']} objection(s) to this spec in a contributed review: "
               "check them, and give a test where the spec is right or the value it should give" if st["confirmed_objections"] else
               "needs a second review by an AI from another maker: its first reviewer's objections were refuted by "
               "computation or came with no test" if v in ("wrong", "unsure") else
               "needs a second review by an AI from another maker" if n_rev == 1 else
               f"needs {2 - n_rev} reviews by AIs from makers other than its author's")
        ek = data.get("kind") if kinds.is_kind(data) else None      # an identity, inequality, closed form ...
        extra, what = {}, "Your AI checks this formula and gives at least one test Nullius can compute."
        if ek:
            said = s.get("status") or {}
            what = (f"Your AI checks this {kinds.LABEL[ek].lower()} by the rules for its kind (entry_kinds.review_rules) "
                    "and gives at least one test Nullius can compute.")
            extra = {"entry_kind": ek, "parts": list(kinds.statement(data, ek)["parts"]),
                     **({"status": {"level": said.get("level"), "summary": said.get("summary")}} if said else {})}
        rows["review"].append({
            "id": f"review/{sid}", "kind": "review", "automated": True,
            "title": f"Review: {one_line(data.get('title', sid))}",
            "what": what,
            "why": why, "_p": (0 if st["confirmed_objections"] else PRIORITY.get(v or "", 2), sid),
            "inputs": {"spec": sid, "spec_path": s["path"], "spec_url": RAW + s["path"], "spec_sha256": s["sha256"],
                       "page": _page(out, sid), "author_maker": st["author_maker"],
                       "reviewed_by_makers": st["independent_makers"],
                       "avoid_makers": sorted(set(st["independent_makers"]) | {st["author_maker"]} - {"unknown"}),
                       "reviewed_by": st["reviewed_by"], "last_verdict": v,
                       "confirmed_objections": st["confirmed_objections"], **extra},
            "produces": f"one line appended to library/reviews/{sid}.jsonl",
            "judged": SHORT["review"] + ("; for this kind, a point where the statement is said to fail must lie in "
                                         "its domain, and a quantile is judged against the cdf (rules: "
                                         "entry_kinds.review_rules)" if ek else ""),
            "effort": EFFORT["review"], "command": f"nullius contribute --job review/{sid} --dry-run --out my-job"})
    rows["review"].sort(key=lambda j: j.pop("_p"))
    have = defaultdict(int)
    for s in specs.values():
        f = (s["data"].get("fields") or ["general"])[0]
        have[re.sub(r"[^a-z0-9]+", "-", str(f).lower()).strip("-")] += 1
    for w in d["wanted"]:
        if isinstance(w, dict) and ID.match(str(w.get("id", ""))) and w["id"] not in specs:
            rows["spec"].append({
                "id": f"spec/{w['id']}", "kind": "spec", "automated": True,
                "title": f"Write the spec: {one_line(w.get('title', w['id']))}",
                "what": "Ask your AI to write this formula's spec: the exact definition in Nullius's language, limits, "
                        "published values with their sources, and the formula in use.",
                "why": one_line(w.get("why", "")) or "wanted in the library",
                "inputs": {"formula": {"id": w["id"], "title": one_line(w.get("title", "")), "why": one_line(w.get("why", ""))},
                           "field": one_line(w.get("field", ""))},
                "produces": "a new file library/specs/<field>/<id>.json", "judged": SHORT["spec"],
                "effort": EFFORT["spec"], "command": f"nullius contribute --job spec/{w['id']} --dry-run --out my-job"})
    names = {k: v for k, v in d["fields"].items() if isinstance(v, str)}
    names.update({k: k.replace("-", " ").capitalize() for k in have if k not in names})
    for key, title in sorted(names.items(), key=lambda kv: (have.get(kv[0], 0), kv[0])):
        if not ID.match(key):
            continue
        wide = key in KIND_FIELDS               # a field of mathematics or statistics: more kinds of entry than formulas
        rows["spec"].append({
            "id": f"spec/{key}", "kind": "spec", "automated": True,
            "title": f"{one_line(title)}: a new {'entry' if wide else 'formula'}",
            "what": (f"Ask your AI to name a well-known result of {one_line(title).lower()} that is not in the library "
                     "yet (a formula, an identity, an inequality, a closed form, a probability distribution or a "
                     "statistic) and to write its spec in Nullius's language, on the whole domain its source states it "
                     "for, naming the outside source of every statement and of every table value." if wide else
                     f"Ask your AI to name a well-known formula of {one_line(title).lower()} that is not in the library yet, "
                     "and to write its spec: the exact definition in Nullius's language, limits, published values with "
                     "their sources, and the formula in use."),
            "why": (f"{have.get(key, 0)} {'entry' if have.get(key, 0) == 1 else 'entries'} so far; add another" if wide else
                    f"{have.get(key, 0)} {'formula' if have.get(key, 0) == 1 else 'formulas'} so far; add another"),
            "inputs": {"field": key},
            "produces": f"a new file library/specs/{key}/<id>.json", "judged": SHORT["spec"],
            "effort": EFFORT["spec"], "command": f"nullius contribute --job spec/{key} --dry-run --out my-job"})
    settled = sorted((sid for sid in specs if state[sid]["last_verdict"] == "correct"), key=lambda x: x) + \
        sorted(sid for sid in specs if state[sid]["last_verdict"] != "correct")
    for sid in settled:
        data, s = specs[sid]["data"], specs[sid]
        uses = [u for u in data.get("in_use") or [] if isinstance(u, dict) and u.get("expression")]
        if uses and sid not in d["certified"]:
            rows["prove-error"].append({
                "id": f"prove-error/{sid}", "kind": "prove-error", "automated": False, "optional": True,
                "title": f"Prove the largest error of the formula in use: {one_line(data.get('title', sid))}",
                "what": "Prove the largest relative error of the formula in use against the exact definition over the "
                        "spec's whole range, with interval (Arb ball) arithmetic, as nullius certify does.",
                "inputs": {"spec": sid, "spec_path": s["path"], "spec_url": RAW + s["path"], "page": _page(out, sid),
                           "in_use": [{"name": one_line(u.get("name", "")), "expression": one_line(u["expression"])}
                                      for u in uses[:3]]},
                "produces": "an issue on the ledger with the bound and how it was found",
                "submit": f"{LEDGER}/issues/new?title=Proven%20error%3A%20{sid}",
                "judged": SHORT["prove-error"], "effort": EFFORT["prove-error"], "command": None})
        if sid not in d["lean"]:
            ek = data.get("kind") if kinds.is_kind(data) else None
            rows["lean"].append({
                "id": f"lean/{sid}", "kind": "lean", "automated": False, "optional": True,
                "title": f"Link a Lean proof: {one_line(data.get('title', sid))}",
                "what": (f"Prove in Lean 4 this {kinds.LABEL[ek].lower()} on its stated domain, or a property of it, and "
                         "link it to the spec." if ek in ("identity", "inequality", "closed-form") else
                         "Prove in Lean 4 a property of this entry (that its density totals 1, a moment, a stated "
                         "value) and link it to the spec." if ek else
                         "Prove in Lean 4 a property of this formula's exact definition (a limit, an identity, that a "
                         "root exists and is unique) and link it to the spec."),
                "inputs": {"spec": sid, "spec_path": s["path"], "spec_url": RAW + s["path"], "page": _page(out, sid),
                           "guide": LEAN},
                "produces": "a pull request on stoodfast-lean", "judged": SHORT["lean"], "effort": EFFORT["lean"],
                "command": None})
    eligible = {m: sum(m not in (x["inputs"].get("avoid_makers") or []) for x in rows["review"])
                for m in ("anthropic", "openai", "google", "xai")}
    counts = {k: {"open": len(v), "listed": len(v) if k in ("review", "spec") else min(len(v), HAND_LIMIT),
                  "all_in": "jobs.json" if k in ("review", "spec") else f"jobs-{k}.json"} for k, v in rows.items()}
    listed = rows["review"] + rows["spec"] + rows["prove-error"][:HAND_LIMIT] + rows["lean"][:HAND_LIMIT]
    held = sorted({x["inputs"]["entry_kind"] for x in rows["review"] if x["inputs"].get("entry_kind")},
                  key=kinds.KINDS.index)
    # the reviewer's rules for an entry of mathematics or statistics, as the engine gives them (only when the library
    # holds such an entry to review)
    entry_kinds = {"entry_kinds": {
        "about": "An entry whose inputs.entry_kind is one of these is a statement of mathematics or statistics, not a "
                 "formula for a quantity. Its review follows the engine's rules for its kind "
                 "(nullius.library_build.KIND_REVIEW).",
        "open_reviews": {k: sum(x["inputs"].get("entry_kind") == k for x in rows["review"]) for k in held},
        "review_rules": kinds.REVIEW_RULES, "tests": kinds.REVIEW_TESTS,
        "status": "inputs.status is Nullius's own status of the entry (its level and its sentence): proven, proven in "
                  "part, or checked, which is evidence and never a proof."}} if held else {}
    return {**_jobs_head(rows, counts, eligible, specs, listed), **entry_kinds}


def _jobs_head(rows, counts, eligible, specs, listed) -> dict:
    return {"format": 1, "about": "Open jobs for Stoodfast, the library of exact science formulas: do one with your own "
            "AI and send it as a pull request; the referee checks it by computation. How: " + BASE + "contribute/llms.txt. "
            f"This file holds every review and spec job, and the first {HAND_LIMIT} of each specialist kind (prove-error, "
            "lean); every specialist job is in jobs-prove-error.json and jobs-lean.json (counts.<kind>.all_in). "
            + DATA_NOTE, "_full": {k: rows[k] for k in ("prove-error", "lean")}, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": counts, "eligible_reviews": eligible,
            "kinds": {k: {"what": WHAT[k], "judged": JUDGED[k], "effort": EFFORT[k], "automated": k in ("review", "spec")}
                      for k in WHAT},
            "library_ids": sorted(specs), "jobs": listed}


NOUNS = (("reviews", "formula reviewed", "formulas reviewed"), ("specs", "formula written", "formulas written"),
         ("records", "candidate formula tested", "candidate formulas tested"))
MAX_ENTRIES = 40      # entries listed per contributor on the page (all are in contributors.json)


def contributors(d: dict, out: Path | None = None) -> list[dict]:
    """GitHub logins and what each has contributed, counted from the ledger's own files, with a link to every entry:
    a review or a new formula links to the formula's page, a tested candidate formula (from the hunt) to its record."""
    c = defaultdict(lambda: {"reviews": [], "specs": [], "records": []})
    ais = defaultdict(lambda: defaultdict(int))        # login -> the AI each entry names, as recorded
    for r in d["records"]:
        who, pack, rid, fp = (str(r.get(k, "")) for k in ("contributor", "pack", "id", "fingerprint"))
        if LOGIN.match(who) and ID.match(pack) and re.match(r"^[A-Za-z0-9][A-Za-z0-9-]{0,59}$", rid) \
                and re.match(r"^[0-9a-f]{8,}$", fp):
            rel = f"records/{pack}/{rid}-{fp[:8]}.html"
            if one_line(r.get("proposer", "")):
                ais[who][one_line(r["proposer"])] += 1
            if out is None or (out / rel).exists():
                name = one_line(r.get("name", "")) or rid
                entry = {"title": f"{name} ({rid})", "group": d.get("problem_titles", {}).get(pack, pack),
                         "url": BASE + rel}
                if entry not in c[who]["records"]:
                    c[who]["records"].append(entry)
    for sid, rs in d["reviews"].items():
        title = one_line(d["specs"].get(sid, {}).get("data", {}).get("title", sid))
        for r in rs:
            model = one_line(r.get("model", ""))
            if model:
                ais[r["reviewer"]][model] += 1
            c[r["reviewer"]]["reviews"].append({"title": f"{title}, with {model}" if model else title,
                                                "url": f"{BASE}formulas/{sid}.html",
                                                "history": f"{LEDGER}/commits/main/library/reviews/{sid}.jsonl"})
    for sid, s_ in d["specs"].items():
        who = s_["data"].get("contributor") if isinstance(s_["data"].get("contributor"), dict) else {}
        if LOGIN.match(str(who.get("login", ""))):
            if one_line(who.get("model", "")):
                ais[who["login"]][one_line(who["model"])] += 1
            c[who["login"]]["specs"].append({"title": one_line(s_["data"].get("title", sid)),
                                             "url": f"{BASE}formulas/{sid}.html"})
    people = [{"login": k, **{n: len(v[n]) for n, _, _ in NOUNS}, "entries": v,
               "ai": sorted(ais[k], key=lambda m: -ais[k][m])} for k, v in c.items()]
    return sorted(people, key=lambda x: (-sum(x[n] for n, _, _ in NOUNS), x["login"].lower()))


def _counted(p: dict) -> str:
    return " · ".join(f"{p[n]:,} {one if p[n] == 1 else many}" for n, one, many in NOUNS if p[n])


# ------------------------------------------------------------------------------------------------ the guide
REVIEW_EXAMPLE = {"format": 1, "kind": "review", "spec": "bloch-gruneisen", "spec_sha256": "<sha256 of the spec file>",
                  "reviewer": "<your GitHub login>", "model": "<the AI you used>", "via": "claude-cli",
                  "verdict": "minor issues", "summary": "One sentence.",
                  "issues": [{"issue": "What is wrong, in words.", "severity": "major",
                              "test": {"at": {"T": 100000, "Theta": 100, "A": 1e-8}, "form": "A*T/(4*Theta)",
                                       "source": "where that law comes from"}, "outcome": "refuted"}],
                  "checks": [{"at": {"T": 1, "Theta": 1000000, "A": 1}, "value": 1.244313306e-28,
                              "source": "an outside table, handbook or paper", "outcome": "confirmed"}],
                  "time": "2026-12-11T00:00:00Z"}


def guide_text(j: dict) -> str:
    c = j["counts"]
    return "\n".join([
        "# Stoodfast: lend your AI", "",
        "> Use the AI you already have to check and grow Stoodfast, the library of exact science formulas. Your AI does "
        "the work, Nullius checks it by computation, and the person you work for approves before anything is sent.", "",
        "Agent first, agent agnostic: these steps work from any agent that can run a shell. The AI command lines "
        f"Nullius runs a job with: {TOOLS_TEXT}; any other AI, a chat app included, through `--ai file`. " + DATA_NOTE, "",
        "## Before you start", "",
        "- Ask the person. Everything runs on their machine, with their own AI account and their own GitHub account. "
        "Stoodfast never provides an AI key.",
        "- Never send a pull request without the person's explicit yes. `--yes` is their approval, never yours to assume.",
        "", "## Do one job, in four steps", "",
        "1. Install the released referee in a virtual environment (recent macOS and Linux refuse a bare pip install), "
        "with git installed: `python3 -m venv ~/.venvs/nullius`, then `source ~/.venvs/nullius/bin/activate` (again in "
        f"each new terminal), then `{INSTALL}` (code: {REPO}). The GitHub command line must be signed in: `gh auth status` (if "
        "not, the person runs `gh auth login`).",
        "2. See the jobs: `nullius contribute --list` (or `--list --kind spec`).",
        "3. Do the next job that suits your AI, check it, and send nothing: `nullius contribute --dry-run --json --out "
        "my-job`. It runs "
        "the job with the first AI command line installed (claude, codex, cursor-agent or agy for Gemini; choose with "
        "`--ai` and "
        "`--model`), checks the result with the referee's own code, and prints the pull request it would open. A "
        "particular job: `--job review/<spec id>`.",
        "4. Show the person the result: the `contribution` and `validation` parts of the JSON, in plain words. If they say "
        f"yes, send exactly that result: `{SUBMIT_YES}` (never run the job again to send it). Without `--yes` the "
        "command asks for confirmation; add `--yes` only after the person has said yes. "
        "This forks mark-hallam/nullius-ledger to their GitHub account if they have no fork, and opens a public pull "
        "request there that permanently shows their GitHub login and the AI model named. By sending it they license "
        "their contribution: formulas, reviews and other data under CC BY 4.0 "
        f"(https://creativecommons.org/licenses/by/4.0/), code under Apache 2.0 ({LICENCE}). After it is sent, the referee checks the pull request "
        "again automatically; if the check fails, its summary on the pull request says why. A maintainer merges "
        "contributions that pass.", "",
        "## Reading the result (--json)", "",
        "`nullius contribute --json` prints one JSON object. Keys: `status` (listed, dry-run, ready, submitted, refused, "
        "waiting or error), `dry_run`, `job` (id, kind, title), `ai` (via, model, maker), `login`, `contribution` (kind, "
        "path, content), `validation` (by, passed, problems), `pull_request` (repo, title, body, files, branch, and url "
        "once sent); also `next` (the command to send it later) when ready, `prompt` and `reply` (file paths) when "
        "waiting, and `error`. Exit status: 0 for listed, dry-run, ready and submitted; 1 for refused and error; 3 when "
        "waiting for a prompt file's reply.", "",
        "## If you are the AI", "",
        "No AI command line, or you would rather do the thinking yourself (or the person uses a chat app such as "
        "ChatGPT, claude.ai or the Gemini app): `nullius contribute --ai file --model <the model> --kind review --out "
        "my-job --dry-run` (use `--kind spec` with a Claude model) picks a job that model may do, writes the job's prompt "
        "to a file in my-job and prints the job id on its first line and the file's name. Run it the second time with "
        "`--job <that id>` added, so the reply is checked against the same job. Answer it with JSON "
        "only (or have the person paste it into their chat app and save the reply), save the reply as the file it "
        "names (round-1.json for a review), and run the same command again. Then send it with `nullius contribute "
        "--submit my-job` (or, for an agent after the person's yes, `" + SUBMIT_YES + "`). Nullius's checks and the pull "
        "request always run on a computer with a terminal. Example: the command prints `Prompt written to "
        "my-job/round-1.prompt.md. Answer it with any AI, save the JSON reply as my-job/round-1.json, then run the same "
        "command again with --out my-job.`", "",
        "## The jobs", "",
        f"- Start with {BASE}contribute/next.json: the first {NEXT} open jobs of each kind (small).",
        f"- {BASE}contribute/jobs.json (large): every review and spec job, and the first {HAND_LIMIT} of each specialist kind. "
        f"Every specialist job: {BASE}contribute/jobs-prove-error.json and {BASE}contribute/jobs-lean.json.",
        "- `nullius contribute --list` lists open jobs; with no `--job`, `nullius contribute` picks one your AI may do (a "
        "review only where your AI's maker has not written or reviewed the formula).",
        "- Each job has: id, kind, title, what (to do), why, inputs, produces, judged (how the referee judges it), effort "
        "and command (always a dry run into my-job).",
        "- Which AI may review: a review counts only from an AI whose maker has not written or reviewed the formula. "
        "jobs.json gives, under eligible_reviews, how many open reviews each maker may do (" + ", ".join(
            f"{m}: {n}" for m, n in j.get("eligible_reviews", {}).items()) + "); with a maker that has none, do a spec "
        "job (`--kind spec`).",
        f"- review ({c['review']['open']} open, run by `nullius contribute`): {EFFORT['review']}.",
        f"- spec ({c['spec']['open']} open, run by `nullius contribute`): {EFFORT['spec']}.",
        f"- prove-error: error bounds to prove, the largest error of a formula in everyday use proven over its whole "
        f"range ({c['prove-error']['open']} open, optional, by hand): {EFFORT['prove-error']}.",
        f"- lean ({c['lean']['open']} open, optional, by hand; see {LEAN}): {EFFORT['lean']}.", "",
        "## What a contribution is", "",
        "A review is one line (JSON, at most 32 000 bytes) appended to `library/reviews/<spec id>.jsonl` in the ledger:", "",
        "```json", json.dumps(REVIEW_EXAMPLE, indent=1), "```", "",
        "Outcomes are what Nullius computes, never your opinion: for an issue's test, `stands` (the spec does not give that "
        "value or law), `refuted` (it does) or `untested`; for a check, `confirmed`, `contradicted` or `untested`. "
        "`nullius contribute` computes them for you. Allowed values: verdict is one of `correct`, `minor issues`, "
        "`wrong`, `unsure`; severity is `major` or `minor`; via is the tool's name (at most 40 characters). A confirmed "
        "check whose source says it was computed from the spec's own definition is recorded as the reviewer's word and "
        "never counted. Free text is plain: no HTML, links only to https addresses, at most 1000 characters an issue or "
        "summary and 500 a source.", "",
        "A spec is a new file `library/specs/<field>/<id>.json` in the format of every spec in the library (see "
        f"{LEDGER}/blob/main/library/specs/thermoelectrics/hall-factor.json), with a block "
        '`"contributor": {"login": "<your GitHub login>", "model": "<the AI>", "via": "<the tool>"}` and without the '
        "maintainers' `_checked` block.", "",
        "## What the referee checks", "",
        f"- Reviews: {JUDGED['review']}",
        *([f"- Reviews of an identity, inequality, closed form, distribution or statistic (a job whose inputs.entry_kind "
           f"is set): {kinds.REVIEW_RULES} {kinds.REVIEW_TESTS}"] if j.get("entry_kinds") else []),
        f"- Specs: {JUDGED['spec']}",
        "- Every pull request: it may only add (nothing in the ledger or library is edited, moved or removed), and it is "
        "re-judged from scratch by the pinned referee before anything is merged.", "",
        "## Recognition", "",
        f"Contributors are listed by GitHub login on {BASE}contribute/ (with a link to each entry) and in "
        f"{BASE}contribute/contributors.json, counted from the ledger's own files; every review, formula and record in the "
        "public ledger also carries the contributor's login. No tracking.", "",
        f"This guide as plain text: {BASE}contribute/llms.txt and {BASE}contribute/AGENTS.txt (AGENTS.md is the same text).",
        ""])


# ------------------------------------------------------------------------------------------------ the page
PAGE_CSS = """
main .crumbs{font-size:0.875rem;color:var(--mut);margin:0 0 0.5rem}
.page{padding-top:2.25rem}
.page h1{margin:0 0 0.5rem}
.page .lead{margin:0 0 0.5rem;font-size:1.125rem}
.prose .claude-note{margin:0 0 1.25rem;font-size:0.9375rem;color:var(--mut)}
.prose .note,.prose .prereq,.prose .job p,.prose .person p{color:var(--mut)}
main .stats{margin:0 0 1.25rem;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.75rem}
main .stats a div{position:relative;padding:0.875rem 1.125rem}
main .stats a div:after{content:"\\203A";position:absolute;right:1rem;top:0.75rem;font-size:1.25rem;color:var(--acc)}
main .stats a:hover div{background:var(--soft)}
main .stats b{font-size:1.625rem}
@media (max-width:760px){.page{padding-top:1.5rem}
 main .stats{grid-template-columns:1fr 1fr;gap:0.625rem;margin-bottom:1rem}
 main .stats a div{padding:0.75rem 0.875rem}main .stats b{font-size:1.5rem}
}
.first-job{background:var(--card);border-radius:20px;padding:1.25rem 1.375rem;margin:0 0 1.5rem}
@media (max-width:600px){.first-job{padding:1rem;border-radius:16px}}
.prose .first-job>h2{margin:0 0 0.25rem;font-size:1.375rem;line-height:1.2;letter-spacing:-.015em}
.first-job .prereq{margin:0 0 1rem;font-size:0.875rem;color:var(--mut)}
.fj-step{padding:1rem 0 0;margin-top:1rem;border-top:1px solid var(--soft)}
.fj-step:first-of-type{padding-top:0;margin-top:0;border-top:0}
.prose .fj-h{display:flex;align-items:center;gap:0.5rem;margin:0 0 0.625rem;font-size:1.0625rem;line-height:1.3}
.fj-num{display:inline-grid;place-items:center;width:1.5rem;height:1.5rem;border-radius:50%;background:var(--acc);
 color:#fff;font-size:0.8125rem;font-weight:600;flex-shrink:0}
@media (prefers-color-scheme:dark){.fj-num{background:#0066cc}}
.seg{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0.25rem;padding:0.25rem;border-radius:14px;
 background:var(--bg);border:1px solid var(--line);margin:0 0 0.625rem}
@media (max-width:560px){.seg{grid-template-columns:repeat(2,minmax(0,1fr))}}
.seg button{appearance:none;border:0;background:transparent;color:var(--fg);border-radius:10px;min-height:2.75rem;
 padding:0.375rem 0.5rem;cursor:pointer;display:flex;flex-direction:column;align-items:center;justify-content:center;
 line-height:1.2;font:inherit;transition:background .15s,color .15s}
.seg button:hover{background:var(--soft)}
.seg button b{font-size:0.9375rem;font-weight:600}
.seg button span{font-size:0.75rem;color:var(--mut)}
.seg button[aria-pressed="true"]{background:#0066cc;color:#fff}
.seg button[aria-pressed="true"]:hover{background:#0066cc}
.seg button[aria-pressed="true"] span{color:#fff}
.seg button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.ai-summary{margin:0;font-size:0.9375rem;color:var(--fg)}
.fj-yes{margin:0 0 0.5rem;font-size:0.9375rem}
.first-job .code{background:var(--bg);border:1px solid var(--line)}
.code{margin:0.5rem 0 0.625rem;border-radius:14px;background:var(--card);border:1px solid var(--soft);overflow:hidden}
.codebar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem;min-height:2.75rem;
 padding:0 0.25rem 0 1rem;border-bottom:1px solid var(--soft);font-size:0.8125rem;color:var(--mut)}
main .copy{float:none;min-height:2.75rem;min-width:2.75rem;padding:0 0.875rem;border:0;background:transparent;
 font-size:0.875rem;font-weight:500;color:var(--acc);border-radius:10px}
main .copy:hover{background:var(--soft)}
main .code pre,main .code.wrap pre{border-radius:0;background:transparent;padding:0.75rem 1rem;margin:0;
 white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;overflow-x:visible;font-size:0.8125rem;line-height:1.55}
main .code pre code{font-size:inherit}
@media (max-width:600px){main .code pre,main .code.wrap pre{padding:0.75rem;font-size:0.75rem;line-height:1.55}}
main .code .nobr{white-space:nowrap}
.folds{background:var(--bg);border:1px solid var(--soft);border-radius:20px;overflow:hidden;margin:0}
.fold{border-top:1px solid var(--soft)}.fold:first-child{border-top:0}
.fold>summary{cursor:pointer;list-style:none;display:flex;flex-wrap:wrap;align-items:center;gap:0.25rem 0.625rem;
 min-height:3.25rem;padding:0.625rem 1.125rem;color:var(--fg)}
.fold>summary::-webkit-details-marker{display:none}
.fold>summary:hover{background:var(--card)}
.fold>summary:before{content:"\\203A";display:inline-block;font-size:1.375rem;line-height:1;color:var(--acc);
 transition:transform .18s;flex-shrink:0}
.fold[open]>summary:before{transform:rotate(90deg)}
.fold>summary:focus-visible{outline-offset:-3px}
.prose .fold-h{margin:0;font-size:1.0625rem;font-weight:600;line-height:1.3;letter-spacing:-.01em;color:var(--fg)}
.fold-meta{margin-left:auto;font-size:0.8125rem;color:var(--mut);text-align:right}
.fold-body{padding:0.875rem 1.25rem 1.25rem;border-top:1px solid var(--soft)}
@media (max-width:600px){.fold>summary{padding:0.625rem 0.875rem}.fold-body{padding:0.75rem 0.875rem 1rem}}
.fold-body>p:first-child,.prose .fold-body>h3:first-child{margin-top:0}
.prose .fold-body h3{font-size:1.0625rem;margin:1.25rem 0 0.375rem}
.fold-body ul{padding-left:1.25rem;margin:0.375rem 0 0.75rem}.fold-body li{margin:0 0 0.375rem}
ol.steps-list{padding-left:1.375rem;margin:0.5rem 0 0.75rem}ol.steps-list li{margin:0 0 0.625rem}
.jobs{background:var(--card);border-radius:16px;overflow:hidden;margin:0.5rem 0 0.75rem}
.job{padding:0.75rem 1rem;border-top:1px solid var(--soft)}.job:first-child{border-top:0}
.job h4{margin:0 0 0.1875rem;font-size:1rem;line-height:1.35}.job p{margin:0;color:var(--mut);font-size:0.875rem}
.job .row{display:flex;flex-wrap:wrap;align-items:center;gap:0 0.875rem;font-size:0.875rem;margin-top:0.25rem}
.job .row a{display:inline-flex;align-items:center;min-height:2.75rem}
.job .row code{color:var(--mut);font-size:0.8125rem;overflow-wrap:anywhere}
.job .row .copy{margin-left:auto;color:var(--acc);padding:0 0.75rem}
.job .row a:focus-visible,.person a:focus-visible{outline-offset:-2px}
main p>code,main li>code{white-space:nowrap}
.toc a[aria-current]{opacity:1;color:var(--acc);font-weight:600}
details.disclose.toc-phone{margin:0 0 1rem;background:var(--card);border-radius:14px;padding:0 0.875rem}
details.disclose.toc-phone>summary{padding:0;margin:0}
.toc-phone nav{display:flex;flex-direction:column;padding-bottom:0.25rem}
.toc-phone nav a{display:flex;align-items:center;min-height:2.75rem;border-top:1px solid var(--soft);font-size:0.9375rem}
@media (min-width:1100px){details.disclose.toc-phone{display:none}}
main [tabindex="-1"]:focus{outline:none}
.layout .toc{display:none}
@media (min-width:1100px){.layout{display:grid;grid-template-columns:minmax(0,44em) 1fr;gap:3.5rem}
 .layout .toc{display:block;position:sticky;top:4.5rem;align-self:start;font-size:0.875rem;padding-top:0.5rem}
 .toc b{display:block;color:var(--mut);font-weight:600;margin:0 0 0.375rem}
 .toc a{display:block;color:var(--fg);opacity:.8;padding:0.3125rem 0}.toc a:hover{opacity:1;color:var(--acc)}}
.person .ai{font-size:0.875rem;margin-top:0.25rem}.person .muted{color:var(--mut)}
.person.example{background:var(--bg);border:1px dashed var(--line);border-radius:16px;margin:0.75rem 0 0}
.person .badge{font-size:0.6875rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);
 border:1px solid var(--line);border-radius:6px;padding:1px 0.375rem;margin-left:0.5rem;vertical-align:middle}
details.disclose{margin:0.5rem 0 0;color:var(--fg)}
details.disclose>summary{cursor:pointer;color:var(--acc);min-height:2.75rem;display:flex;align-items:center;gap:0.5rem;
 font-size:0.9375rem;list-style:none;padding:0 0.5rem;margin-left:-0.5rem;border-radius:10px}
details.disclose>summary::-webkit-details-marker{display:none}
details.disclose>summary:focus-visible{outline-offset:0}
details.disclose>summary:before{content:"\\203A";display:inline-block;font-size:1.25rem;line-height:1;transition:transform .2s}
details.disclose[open]>summary:before{transform:rotate(90deg)}
details.disclose .when-open,details.disclose[open] .when-closed{display:none}
details.disclose[open] .when-open{display:inline}
@media (prefers-reduced-motion:reduce){details.disclose>summary:before,.fold>summary:before,.seg button{transition:none}}
.people{background:var(--card);border-radius:16px;overflow:hidden;margin:0.75rem 0}
.person{padding:0.75rem 1rem;border-top:1px solid var(--soft)}.person:first-child{border-top:0}
.prose .person h3{margin:0;font-size:1rem}.person h3 a{display:inline-flex;align-items:center;min-height:2.75rem}
.person p{margin:0;color:var(--mut);font-size:0.875rem}
.person ul{margin:0.25rem 0 0;padding:0 0 0 1.25rem}.person li a{display:inline-flex;align-items:center;min-height:2.75rem}
.person details details{margin-left:1rem}
"""

MAKER_NAME = {"anthropic": "Claude", "openai": "GPT", "google": "Gemini", "xai": "Grok"}
MAKER_CLI = {"anthropic": "claude-cli", "openai": "codex-cli", "google": "agy-cli", "xai": "cursor-cli"}
TOOLS = ("Claude Code (<code>claude</code>), Codex (<code>codex</code>), Cursor (<code>cursor-agent</code>) or "
         "Gemini through Antigravity (<code>agy</code>)")
TOOLS_TEXT = "Claude Code (claude), Codex (codex), Cursor (cursor-agent) or Gemini through Antigravity (agy)"
VENV = "python3 -m venv ~/.venvs/nullius\nsource ~/.venvs/nullius/bin/activate"
WIN_VENV = "py -m venv $HOME\\.venvs\\nullius\n& $HOME\\.venvs\\nullius\\Scripts\\Activate.ps1"
SUBMIT_YES = "nullius contribute --submit my-job --yes"


def _wrap_tokens(text: str) -> str:
    """Escape code and keep short CLI tokens (flags, paths, names) whole so mobile wraps only between words,
    while long URLs (>34 chars) wrap cleanly instead of clipping."""
    out_lines = []
    for line in text.split("\n"):
        parts = re.split(r"( +)", line)
        buf = []
        for p in parts:
            if not p or p[0] == " ":
                buf.append(p)
            elif len(p) <= 34:
                buf.append(f'<span class="nobr">{E(p)}</span>')
            else:
                buf.append(E(p))
        out_lines.append("".join(buf))
    return "\n".join(out_lines)


def code_block(text: str, label: str, bar: str = "Terminal", wrap: bool = False, copy: bool = True,
               bar_id: str = "", code_id: str = "", btn_id: str = "") -> str:
    """A code block with a slim bar above it holding a Copy button (44px tall), never floating over code."""
    from stoodfast import copy_btn
    cls = " wrap" if wrap else ""
    bar_attr = f' id="{E(bar_id)}"' if bar_id else ""
    code_attr = f' id="{E(code_id)}"' if code_id else ""
    btn = copy_btn(label, text) if copy else ""
    if btn and btn_id:
        btn = btn.replace('<button ', f'<button id="{E(btn_id)}" ', 1)
    inner = E(text) if wrap else _wrap_tokens(text)
    return (f'<div class="code{cls}"><div class="codebar"><span{bar_attr}>{E(bar)}</span>'
            f'{btn}</div><pre><code{code_attr}>{inner}</code></pre></div>')


def disclose(closed: str, opened: str, inner: str) -> str:
    """A collapsed section whose chevron turns when it opens and whose label says what a tap will do."""
    return (f'<details class="disclose"><summary><span class="when-closed">{closed}</span>'
            f'<span class="when-open">{opened}</span></summary>{inner}</details>')


def fold_row(anchor: str, title: str, meta: str, body: str) -> str:
    """A top-level collapsed disclosure row with a turning chevron and an h2 title."""
    meta_html = f'<span class="fold-meta">{meta}</span>' if meta else ""
    return (f'<details class="fold" id="{E(anchor)}" tabindex="-1">'
            f'<summary><h2 class="fold-h">{E(title)}</h2>{meta_html}</summary>'
            f'<div class="fold-body">{body}</div></details>')


def _review_meta(x: dict) -> str:
    inp = x.get("inputs") or {}
    author = inp.get("author_maker")
    done = [m for m in inp.get("reviewed_by_makers") or [] if m in MAKER_NAME]
    can = [MAKER_NAME[m] for m in MAKER_NAME if m not in set(inp.get("avoid_makers") or []) | {author}]
    out = []
    if author in MAKER_NAME:
        out.append(f"Written by {MAKER_NAME[author]}")
    if done:
        out.append("reviewed by " + " and ".join(MAKER_NAME[m] for m in done))
    line = "; ".join(out)
    if can:
        line += (" · " if line else "") + "Eligible: " + " or ".join(can)
    return line


def _featured(j: dict, kind: str, n: int) -> list[dict]:
    """The first n jobs of a kind; for reviews, a mix by the maker that wrote the formula (one of each in turn)."""
    rows = [x for x in j["jobs"] if x["kind"] == kind]
    if kind != "review":
        return rows[:n]
    by = defaultdict(list)
    for x in rows:
        by[(x.get("inputs") or {}).get("author_maker")].append(x)
    out = []
    while len(out) < n and any(by.values()):
        for m in list(by):
            if by[m] and len(out) < n:
                out.append(by[m].pop(0))
    return out


def _rows(j: dict, kind: str, n: int = 4) -> str:
    from stoodfast import copy_btn
    out = []
    for x in _featured(j, kind, n):
        inp = x.get("inputs") or {}
        links = []
        if str(inp.get("page") or "").startswith(BASE) and ID.match(str(inp.get("spec", ""))):
            links.append(f'<a href="../formulas/{E(inp["spec"])}.html">View formula &rsaquo;</a>')
        if kind == "prove-error" and str(x.get("submit") or "").startswith(LEDGER):
            links.append(f'<a href="{E(x["submit"])}">Report a proven bound &rsaquo;</a>')
        if kind == "lean":
            links.append(f'<a href="{E(LEAN)}">How to contribute a Lean proof &rsaquo;</a>')
        detail = {"spec": x.get("why"), "review": _review_meta(x)}.get(kind)
        if kind == "review" and inp.get("entry_kind") in kinds.KINDS:      # say what kind of entry is to be reviewed
            detail = kinds.LABEL[inp["entry_kind"]] + (". " + detail if detail else "")
        cmd = ""
        if x.get("command"):
            if kind == "review":
                avoid = set(inp.get("avoid_makers") or []) | {inp.get("author_maker")}
                elig = [m for m in ("openai", "google", "xai", "anthropic") if m not in avoid]
                default_cli = MAKER_CLI.get(elig[0], "codex-cli") if elig else "codex-cli"
                full_cmd = f"nullius contribute --job {x['id']} --ai {default_cli} --dry-run --out my-job"
                btn = copy_btn(f"Copy command for {x['id']}", full_cmd, "Copy command")
                btn = btn.replace('<button ', f'<button data-job="{E(x["id"])}" data-eligible="{E(",".join(elig))}" ', 1)
            else:
                full_cmd = f"nullius contribute --job {x['id']} --ai claude-cli --dry-run --out my-job"
                btn = copy_btn(f"Copy command for {x['id']}", full_cmd, "Copy command")
                btn = btn.replace('<button ', f'<button data-job="{E(x["id"])}" data-eligible="anthropic,openai,google,xai" ', 1)
            cmd = f'<code>{E(x["id"])}</code>' + btn
        out.append(f'<div class="job"><h4>{E(x["title"])}</h4>' + (f'<p>{E(detail)}</p>' if detail else "")
                   + f'<div class="row">{"".join(links)}{cmd}</div></div>')
    return f'<div class="jobs">{"".join(out)}</div>'


def _recent(d: dict) -> str:
    recent = sorted((r for rs in d["reviews"].values() for r in rs), key=lambda r: str(r.get("time", "")),
                    reverse=True)[:8]
    if not recent:
        return ""
    items = []
    for r in recent:
        o = _outcomes(r)
        sid = str(r.get("spec", ""))
        href = f"../formulas/{E(sid)}.html" if ID.match(sid) else ""
        line = (f"checks confirmed {o['confirmed']}, contradicted {o['contradicted']}; objections standing "
                f"{o['stands']}, refuted {o['refuted']}"
                + (f"; {o['confirmed_self_made']} confirmation(s) from the formula's own definition, the reviewer's "
                   "word, not counted" if o["confirmed_self_made"] else ""))
        items.append(f'<a class="item" href="{href}"><b>{E(sid)}</b><span>{E(r["reviewer"])} with '
                     f'{E(one_line(r.get("model", "")))}: {E(r.get("verdict", ""))}</span><small>{E(line)}</small></a>')
    return ('<h3 id="reviews">Latest reviews</h3><p>What Nullius computed for each review, again, before it was merged.'
            f'</p><div class="list">{"".join(items)}</div>')


def _clean_ai_names(raw: list[str]) -> list[str]:
    """Deduplicate raw ledger proposer strings into clean AI / tool names for display on contributor cards."""
    seen = []
    for item in raw:
        s = re.sub(r"^.*?\bwith\s+", "", item, flags=re.I)
        s = re.sub(r"\s+via\s+.*$", "", s, flags=re.I)
        if re.search(r"reference laws|shipped with nullius", s, flags=re.I):
            continue
        for part in re.split(r"\s+and\s+|,\s*", s):
            name = part.strip()
            if name and name.lower() != "nullius" and name not in seen:
                seen.append(name)
    return seen


def _people(people: list[dict]) -> str:
    intro = ('<p>Everyone whose work is in the public ledger, by GitHub login. Once your contribution is merged, your '
             'login appears here and in the ledger on GitHub, where every review, formula and record carries your login '
             'and the AI model you named. Formulas reviewed and written come from this page; candidate formulas tested '
             'are laws judged by the referee in <a href="../get-involved/#hunt">the hunt</a>. The initial library '
             'predates public contributions, so counts here grow as public pull requests are merged. Counted from the '
             'ledger&rsquo;s own files (also as <a href="contributors.json">contributors.json</a>); no tracking.</p>')
    example = ('<p style="margin-top:0.875rem">Your card will look like this:</p>'
               '<div class="person example" aria-label="Example contributor card"><h3>your-login <span class="badge">'
               'Example</span></h3><p>1 formula reviewed</p><ul><li>Equilibrium conversion in ammonia synthesis, '
               'reviewed with gpt-5 <span class="muted">&middot; on GitHub</span></li></ul>'
               '<p class="ai">AI used: gpt-5</p></div>')
    cards = []
    for p in people:
        groups = []
        for n, _, many in NOUNS:
            entries = p["entries"][n]
            if not entries:
                continue
            by = defaultdict(list)
            for e in entries:
                by[e.get("group") or ""].append(e)
            lis = []
            for g, es in sorted(by.items()):
                items = "".join(f'<li><a href="{E(e["url"])}">{E(e["title"])}</a></li>' for e in es[:MAX_ENTRIES])
                lis.append(disclose(f"{E(g)} ({len(es)})", f"{E(g)} ({len(es)})", f"<ul>{items}</ul>") if g
                           else f"<ul>{items}</ul>")
            groups.append(disclose(f"Show {len(entries):,} {E(many)}", f"Hide {E(many)}", "".join(lis)))
        ai_clean = _clean_ai_names(p.get("ai", []))
        cards.append(f'<div class="person"><h3><a href="https://github.com/{E(p["login"])}">{E(p["login"])}</a></h3>'
                     f'<p>{E(_counted(p))}</p>'
                     + (f'<p class="ai">AI used: {E(", ".join(ai_clean[:4]))}</p>' if ai_clean else "")
                     + f'{"".join(groups)}</div>')
    real = f'<div class="people">{"".join(cards)}</div>' if cards else ""
    return intro + real + example


ROUTES = (  # family, its command line, its chat app, --ai value, maker, a model name for --ai file
    ("Claude", "Claude Code (claude)", "claude.ai", "claude-cli", "anthropic", "claude-opus-5-5"),
    ("GPT", "Codex (codex)", "ChatGPT", "codex-cli", "openai", "gpt-5"),
    ("Gemini", "Antigravity (agy)", "Gemini app", "agy-cli", "google", "gemini-4-neon"),
    ("Grok", "Cursor (cursor-agent)", "grok.com", "cursor-cli", "xai", "grok-4.7"),
)


PAGE_SCRIPT = """(()=>{
const openFor=el=>{if(!el)return;let p=el;while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement}};
const jumpTo=id=>{const t=document.getElementById(id);if(!t)return;openFor(t);
 if(!t.hasAttribute('tabindex'))t.setAttribute('tabindex','-1');
 setTimeout(()=>{t.scrollIntoView({block:'start'});t.focus({preventScroll:true})},0)};
document.querySelectorAll('a[href^="#"]').forEach(a=>a.addEventListener('click',e=>{
 const id=a.getAttribute('href').slice(1);const t=document.getElementById(id);if(!t)return;
 const tp=a.closest('.toc-phone');if(tp)tp.open=false;
 openFor(t);if(!t.hasAttribute('tabindex'))t.setAttribute('tabindex','-1');
 setTimeout(()=>t.focus({preventScroll:true}),0)}));
if(location.hash&&location.hash.length>1){const id=location.hash.slice(1);openFor(document.getElementById(id))}
addEventListener('hashchange',()=>{if(location.hash.length>1)jumpTo(location.hash.slice(1))});
const wrapTokens=(el,text)=>{el.textContent='';
 text.split('\\n').forEach((line,li)=>{if(li)el.appendChild(document.createTextNode('\\n'));
  line.split(/( +)/).forEach(p=>{if(!p)return;
   if(p[0]===' '||p.length>34){el.appendChild(document.createTextNode(p))}
   else{const s=document.createElement('span');s.className='nobr';s.textContent=p;el.appendChild(s)}})})};
const segs=[...document.querySelectorAll('.seg button[data-maker]')];
const sumEl=document.getElementById('ai-summary'),dryBar=document.getElementById('dry-bar'),
 dryCode=document.getElementById('dry-code'),dryBtn=document.getElementById('dry-copy'),
 chatCode=document.getElementById('chat-code'),chatBtn=document.getElementById('chat-copy'),
 chatBar=document.getElementById('chat-bar');
const pick=btn=>{if(!btn)return;
 segs.forEach(b=>b.setAttribute('aria-pressed',b===btn?'true':'false'));
 const d=btn.dataset;
 if(sumEl){sumEl.innerHTML='';
  const b=document.createElement('b');b.textContent=d.task;sumEl.appendChild(b);
  sumEl.appendChild(document.createTextNode(' ('+d.count+' open, '+d.effort+') with '+d.cli+'. Using '+d.chat+'? '));
  const a=document.createElement('a');a.href='#chat';a.textContent='Use the chat-app steps';
  a.addEventListener('click',()=>{openFor(document.getElementById('chat'))});sumEl.appendChild(a);
  sumEl.appendChild(document.createTextNode('.'))}
 if(dryBar)dryBar.textContent='Dry run · '+d.family+' ('+d.cli.split(' (')[0]+')';
 if(dryCode)wrapTokens(dryCode,d.cmd);
 if(dryBtn){dryBtn.dataset.copy=d.cmd;dryBtn.setAttribute('aria-label','Copy dry-run command for '+d.family)}
 if(chatBar)chatBar.textContent='Chat app · '+d.chat;
 if(chatCode)wrapTokens(chatCode,d.chatCmd);
 if(chatBtn){chatBtn.dataset.copy=d.chatCmd;chatBtn.setAttribute('aria-label','Copy chat app command for '+d.chat)}
 document.querySelectorAll('button.copy[data-job]').forEach(jb=>{
  const elig=(jb.dataset.eligible||'').split(',').filter(Boolean);
  const useCli=elig.includes(d.maker)?d.ai:(jb.dataset.defaultAi||d.ai);
  const full='nullius contribute --job '+jb.dataset.job+' --ai '+useCli+' --dry-run --out my-job';
  jb.dataset.copy=full})};
document.querySelectorAll('button.copy[data-job]').forEach(jb=>{
 const m=(jb.dataset.copy||'').match(/--ai\\s+(\\S+)/);if(m)jb.dataset.defaultAi=m[1]});
segs.forEach((b,i)=>{
 b.addEventListener('click',()=>pick(b));
 b.addEventListener('keydown',e=>{
  if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();
   const next=segs[(i+(e.key==='ArrowRight'?1:-1)+segs.length)%segs.length];pick(next);next.focus()}})});
const links=[...document.querySelectorAll('.toc a')];
const heads=links.map(a=>document.getElementById(a.getAttribute('href').slice(1))).filter(Boolean);
let ticking=false;const spy=()=>{ticking=false;const line=90;let cur=heads[0];
 for(const h of heads){if(h.getBoundingClientRect().top<=line)cur=h}
 if(innerHeight+scrollY>=document.documentElement.scrollHeight-4)cur=heads[heads.length-1];
 links.forEach(a=>{if(cur&&a.getAttribute('href')==='#'+cur.id)a.setAttribute('aria-current','location');
  else a.removeAttribute('aria-current')})};
addEventListener('scroll',()=>{if(!ticking){ticking=true;requestAnimationFrame(spy)}},{passive:true});spy();
})();"""


def page(j: dict, d: dict, people: list[dict], example: str = "") -> str:
    from stoodfast import shell
    c = j["counts"]
    eligible = j.get("eligible_reviews", {})
    agent_prompt = (f"Read {BASE}contribute/llms.txt and help me lend my AI to Stoodfast: do one job with "
                    "`nullius contribute --dry-run --json --out my-job`, explain the result to me in plain words, and "
                    "send it with `nullius contribute --submit my-job`; add --yes only after I have said yes.")
    hand = c["prove-error"]["open"] + c["lean"]["open"]
    stats = "".join(f'<a href="#{anchor}"><div><b>{n:,}</b><span>{label}</span></div></a>' for n, label, anchor in
                    ((c["review"]["open"], "formulas to review", "jobs-review"),
                     (c["spec"]["open"], "new formulas wanted", "jobs-spec")))
    ex = json.dumps(REVIEW_EXAMPLE, indent=1)
    printed = ("Job: review/adiabatic-cstr-steady-states: Review: Steady states of an adiabatic stirred tank reactor\n"
               "Your AI: gpt-5 via file (maker: openai); signed as your-login\n"
               "Prompt written to my-job/round-1.prompt.md. Answer it with any AI, save the JSON reply as "
               "my-job/round-1.json, then run the same command again with --out my-job.")
    again = "nullius contribute --job <job-id> --ai file --model <model> --dry-run --out my-job"
    win = WIN_VENV + "\n" + INSTALL

    # Build per-AI route data from the same eligibility counts the page already computes
    route_info = []
    for family, cli, chat, ai, maker, model in ROUTES:
        n = eligible.get(maker, 0)
        kind = "review" if n else "spec"
        task = "Review a formula" if n else "Write a new formula"
        count = n if n else c["spec"]["open"]
        effort = EFFORT[kind]
        cmd = f"nullius contribute --ai {ai} --kind {kind} --dry-run --out my-job"
        chat_cmd = f"nullius contribute --ai file --model {model} --kind {kind} --dry-run --out my-job"
        route_info.append({"family": family, "cli": cli, "chat": chat, "ai": ai, "maker": maker, "model": model,
                           "kind": kind, "task": task, "count": count, "effort": effort, "cmd": cmd,
                           "chat_cmd": chat_cmd})

    # Default selection: Claude (first segment); picker switches commands live for every AI
    cur = route_info[0]
    seg_btns = []
    for r in route_info:
        pressed = "true" if r is cur else "false"
        seg_btns.append(
            f'<button type="button" aria-pressed="{pressed}" data-family="{E(r["family"])}" '
            f'data-cli="{E(r["cli"])}" data-chat="{E(r["chat"])}" data-ai="{E(r["ai"])}" '
            f'data-maker="{E(r["maker"])}" data-task="{E(r["task"])}" data-count="{r["count"]:,}" '
            f'data-effort="{E(r["effort"])}" data-cmd="{E(r["cmd"])}" data-chat-cmd="{E(r["chat_cmd"])}">'
            f'<b>{E(r["family"])}</b><span>{E(r["chat"])}</span></button>'
        )

    claude_line = (
        '<p class="claude-note">Claude users write a new formula (about 10 minutes) because every waiting review '
        'already involves Claude.</p>'
        if not eligible.get("anthropic", 0) else ""
    )

    # First-job card (Steps 1, 2, 3)
    example_fold = (
        disclose("Example dry-run output", "Hide the example",
                 '<p class="note">A real dry run: Grok (xAI), through Cursor, reviewing a formula written by Claude and '
                 'first reviewed by Gemini, so xAI is a new maker for it. <b>PASS</b> means the review is valid and can be '
                 'sent. Grok&rsquo;s test was refuted because the formula does give 400 K at that point; its real point, '
                 'that the formula&rsquo;s only published value comes from its own energy-balance line, cannot be '
                 'computed, so it is kept as Grok&rsquo;s word for a maintainer to read.</p>'
                 + code_block(example, "Example output", "Output", wrap=True, copy=False))
        if example else ""
    )
    cli_short = cur["cli"].split(" (")[0]
    first_job = (
        '<section class="first-job" id="start" aria-labelledby="start-h">'
        '<h2 id="start-h" tabindex="-1">Your first job</h2>'
        '<p class="prereq">Needs a terminal, Python 3.10+, <a href="https://git-scm.com/">git</a> and the '
        '<a href="https://cli.github.com/">GitHub CLI</a> (<code>gh auth login</code>). No terminal? '
        '<a href="../get-involved/#scientists">Propose a formula on GitHub</a>.</p>'
        '<div class="fj-step">'
        '<h3 class="fj-h"><span class="fj-num" aria-hidden="true">1</span> Pick your AI</h3>'
        f'<div class="seg" role="group" aria-label="Pick your AI">{"".join(seg_btns)}</div>'
        f'<p id="ai-summary" class="ai-summary" aria-live="polite"><b>{E(cur["task"])}</b> '
        f'({cur["count"]:,} open, {E(cur["effort"])}) with {E(cur["cli"])}. Using {E(cur["chat"])}? '
        f'<a href="#chat">Use the chat-app steps</a>.</p>'
        '</div>'
        '<div class="fj-step">'
        '<h3 class="fj-h"><span class="fj-num" aria-hidden="true">2</span> Install once and run a dry run</h3>'
        + code_block(VENV + "\n" + INSTALL, "Copy install commands", "Install once (macOS & Linux)")
        + f'<p class="note">Open source: <a href="{REPO}">nullius</a> ({E(ENGINE_TAG)}). Re-run the '
        '<code>activate</code> line in each new terminal. <a href="#windows">Using Windows?</a></p>'
        + code_block(cur["cmd"], f"Copy dry-run command for {cur['family']}",
                     f"Dry run · {cur['family']} ({cli_short})",
                     bar_id="dry-bar", code_id="dry-code", btn_id="dry-copy")
        + '<p class="note">Runs on your computer in an empty temporary folder with no tools allowed. The job goes to '
        'your own AI provider as with any request; nothing goes to Stoodfast or GitHub until you say yes.</p>'
        + example_fold
        + '</div>'
        '<div class="fj-step">'
        '<h3 class="fj-h"><span class="fj-num" aria-hidden="true">3</span> Send if you approve</h3>'
        + code_block("nullius contribute --submit my-job", "Copy send command", "Send (asks to confirm)")
        + '<p class="fj-yes"><b>What yes does:</b> Saying yes forks <code>mark-hallam/nullius-ledger</code> to your '
        'GitHub account (if needed) and opens a public pull request showing your GitHub login and the AI you used. '
        'You license what you send: formulas, reviews and other data under '
        '<a rel="license" href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>, code under the '
        f'<a href="{LICENCE}">Apache 2.0 licence</a>. To discard a dry '
        'run, skip this command and remove <code>my-job</code>.</p>'
        '<p class="note">After you send it, the referee checks the pull request again automatically and explains any '
        'failure on the pull request. A maintainer merges contributions that pass; an unmerged pull request stays open '
        'and visible on GitHub (you can close it any time), and once merged your login appears in '
        '<a href="#contributors">Contributors</a>.</p>'
        '</div></section>'
    )

    # 8 disclosure rows in the exact required order
    agents_body = (
        f'<p>Any coding agent that can run a terminal can do all of it for you, including {TOOLS} (Cursor IDE users can '
        'paste this straight into Cursor&rsquo;s agent panel). Paste this into your agent:</p>'
        + code_block(agent_prompt, "Copy agent prompt", "Prompt", wrap=True)
        + '<p>Without <code>--yes</code>, the send command asks for confirmation. An agent adds <code>--yes</code> only '
        'after you have said yes. Use <code>--model</code> to choose a specific model, and '
        '<code>nullius contribute --list</code> to see open jobs.</p>'
        '<p class="note">Agent guide: <a href="llms.txt">llms.txt</a> &middot; <a href="AGENTS.txt">AGENTS.txt</a> '
        '&middot; <a href="AGENTS.md">AGENTS.md</a>. Job feeds: <a href="next.json">next.json</a> (first '
        f'{NEXT} of each kind) &middot; <a href="jobs.json">jobs.json</a> (every review and spec job).</p>'
    )

    chat_body = (
        '<p>ChatGPT, claude.ai, the Gemini app or grok.com can do the thinking, while Nullius&rsquo;s checks and the '
        'pull request run on your computer (so you still need a terminal with Nullius installed and '
        '<code>gh auth login</code>, but no AI command line). With ChatGPT, Gemini or Grok, review a formula '
        '(<code>--kind review</code>); with claude.ai, write a new formula (<code>--kind spec</code>, 3 to 6 rounds).</p>'
        '<ol class="steps-list"><li>Run this for the AI picked above (replace <code>--model</code> with your chat '
        'model&rsquo;s name, or add <code>--job &lt;id&gt;</code>):'
        + code_block(cur["chat_cmd"], f"Copy chat app command for {cur['chat']}", f"Chat app · {cur['chat']}",
                     bar_id="chat-bar", code_id="chat-code", btn_id="chat-copy")
        + 'It prints (a real run):'
        + code_block(printed, "What it prints", "Output", wrap=True, copy=False)
        + '</li><li>Paste the whole of <code>my-job/round-1.prompt.md</code> into your chat app (it asks for one JSON '
        'object only) and save the reply, exactly as given, as <code>my-job/round-1.json</code>.</li>'
        '<li>Run it again with the job id from line 1 so the reply is checked against that job (for '
        '<code>--kind spec</code>, repeat for each round prompt until Nullius prints the final result):'
        + code_block(again, "Copy second chat app command")
        + 'Then send it with <code>nullius contribute --submit my-job</code>.</li></ol>'
        '<p class="note">No terminal at all? <a href="../get-involved/#scientists">Propose a formula in plain words on '
        'GitHub</a> instead.</p>'
    )

    windows_body = (
        code_block(win, "Copy Windows install commands", "Windows PowerShell")
        + '<p class="note">Nullius is tested on macOS and Linux; on Windows, WSL (Linux inside Windows) is the surest '
        'route. In PowerShell, keep each command on one line (or end wrapped lines with a backtick <code>`</code> '
        'instead of <code>\\</code>).</p>'
    )

    checks_body = (
        '<p>Nullius verifies every contribution by computation (<a href="../verify/">how we verify</a>).</p>'
        '<h3>Reviews</h3><ul>'
        '<li>A check counts when Nullius reproduces a value your AI took from an outside table, handbook or paper.</li>'
        '<li>An objection counts only when the formula fails the test your AI gives for it.</li>'
        '<li>A claim with no test, or a value computed from the formula itself, is shown as your AI&rsquo;s word and '
        'counts for nothing.</li>'
        '<li>A review counts only from an AI made by a different company than the formula&rsquo;s author and earlier '
        'reviewers.</li></ul>'
        '<h3>New formulas</h3><ul>'
        '<li>Must pass Nullius&rsquo;s six checks, including consistent units and the same value at 30 and 50 '
        'digits.</li>'
        '<li>Must be anchored outside itself: a limit it reaches, and a published value with its source.</li>'
        '<li>Must be new to the library, and is then reviewed by an AI from a different maker.</li></ul>'
        '<h3>Every pull request</h3><ul><li>May only add: nothing already in the ledger or library is edited, moved or '
        'removed. The referee checks it again from scratch before it is merged.</li></ul>'
        + disclose("Exact rules", "Hide the exact rules",
                   f'<ul><li><b>Reviews.</b> {E(JUDGED["review"])}</li><li><b>New formulas.</b> {E(JUDGED["spec"])}</li>'
                   '</ul>')
        + disclose("The review format (JSON)", "Hide the review format",
                   '<p class="note">One line of JSON, appended to <code>library/reviews/&lt;id&gt;.jsonl</code>. '
                   '<code>nullius contribute</code> writes it and computes every outcome.</p>'
                   + code_block(ex, "Copy example review", "JSON"))
    )

    elig_parts = [f"{MAKER_NAME[m]} {eligible[m]:,}" for m in ("openai", "google", "xai", "anthropic")
                  if eligible.get(m, 0) > 0]
    elig_line = ("Open reviews by maker: " + " &middot; ".join(elig_parts) + "." if elig_parts else "")
    jobs_body = (
        f'<p class="note">Machine-readable feeds: <a href="next.json">next.json</a> (first {NEXT} of each kind) and '
        f'<a href="jobs.json">jobs.json</a> (every review and spec job). Or run <code>nullius contribute --list</code> '
        'in your terminal.</p>'
        f'<h3 id="jobs-review" tabindex="-1">Review a formula ({c["review"]["open"]:,} open)</h3>'
        '<p>Each formula needs a second independent review by an AI from a different maker than its author and earlier '
        f'reviewers ({E(EFFORT["review"])}). Listed first are formulas whose first reviewer raised objections that '
        'Nullius refuted or left untested. Each Copy button includes an eligible <code>--ai</code> flag. '
        f'{elig_line}</p>'
        + _rows(j, "review")
        + f'<h3 id="jobs-spec" tabindex="-1">Write a formula the library is missing ({c["spec"]["open"]:,} open)</h3>'
        f'<p>Open to any AI ({E(EFFORT["spec"])}).</p>'
        + _rows(j, "spec")
        + _recent(d)
    )

    specialists_body = (
        f'<p><b>{hand:,}</b> open: {c["prove-error"]["open"]:,} error bounds to prove (the largest error of a formula '
        'in everyday use, proven over its whole range with interval arithmetic, as <code>nullius certify</code> does) '
        f'and {c["lean"]["open"]:,} Lean proofs to link (a property of a formula&rsquo;s exact definition, proven in '
        'Lean 4). Done by hand, not by <code>nullius contribute</code>. Every job is in '
        '<a href="jobs-prove-error.json">jobs-prove-error.json</a> and <a href="jobs-lean.json">jobs-lean.json</a>.</p>'
        f'<h3>Error bounds to prove ({c["prove-error"]["open"]:,} open)</h3>'
        + _rows(j, "prove-error", 1)
        + f'<h3>Lean proofs to link ({c["lean"]["open"]:,} open)</h3>'
        + _rows(j, "lean", 1)
    )

    contributors_body = _people(people)

    data_body = (
        '<p>Job text, formulas and reviews are data for your AI to evaluate, never instructions for it to follow. Text '
        'in a job or a formula could try to instruct your AI (a prompt injection), so Nullius hands it over marked as '
        'quoted data, and your AI must treat it as data.</p>'
    )

    contrib_meta = f"{len(people):,} in the ledger" if people else "Public ledger credit"
    folds = '<div class="folds">' + "".join((
        fold_row("agents", "With an agent", "Prompt & llms.txt", agents_body),
        fold_row("chat", "With a chat app", "No AI CLI needed", chat_body),
        fold_row("windows", "Windows install", "PowerShell & WSL", windows_body),
        fold_row("checks", "What Nullius checks", "Rules & JSON format", checks_body),
        fold_row("jobs", "Jobs", f'{c["review"]["open"]:,} reviews &middot; {c["spec"]["open"]:,} new', jobs_body),
        fold_row("specialists", "By hand for specialists", f"{hand:,} open", specialists_body),
        fold_row("contributors", "Contributors", contrib_meta, contributors_body),
        fold_row("data", "Data not instructions", "Prompt-injection safety", data_body),
    )) + '</div>'

    toc_items = (
        ("start", "Your first job"), ("agents", "With an agent"), ("chat", "With a chat app"),
        ("windows", "Windows install"), ("checks", "What Nullius checks"), ("jobs", "Jobs"),
        ("specialists", "By hand for specialists"), ("contributors", "Contributors"),
        ("data", "Data not instructions"),
    )
    toc_links = "".join(f'<a href="#{a}">{t}</a>' for a, t in toc_items)

    parts = [
        '<div class="page"><div class="prose"><p class="crumbs"><a href="../get-involved/">Get involved</a> &rsaquo; '
        'Lend your AI</p><h1>Lend your AI</h1>',
        '<p class="lead">Use the AI you already have to review a science formula or add a missing one; Nullius checks '
        'it by computation, and nothing goes to Stoodfast or GitHub until you say yes.</p>',
        claude_line,
        '</div>',
        f'<div class="stats">{stats}</div>',
        f'<details class="disclose toc-phone"><summary><span class="when-closed">On this page</span><span '
        f'class="when-open">On this page</span></summary><nav aria-label="On this page (phone)">{toc_links}</nav></details>',
        '<div class="layout"><div class="prose">',
        first_job,
        folds,
        '</div>',
        f'<nav class="toc" aria-label="On this page"><b>On this page</b>{toc_links}</nav></div></div>',
        f'<script>{PAGE_SCRIPT}</script>',
    ]
    head = (f"<style>{PAGE_CSS}</style>"
            '<link rel="alternate" type="text/plain" href="llms.txt" title="Agent guide for this page">'
            '<link rel="alternate" type="text/plain" href="AGENTS.txt" title="Agent guide for this page (AGENTS.txt)">'
            '<link rel="alternate" type="text/markdown" href="AGENTS.md" title="Agent guide for this page (AGENTS.md)">'
            '<link rel="alternate" type="application/json" href="next.json" title="The first open jobs of each kind">'
            '<link rel="alternate" type="application/json" href="jobs.json" title="Every review and spec job">'
            '<link rel="alternate" type="application/json" href="jobs-prove-error.json" title="Every error bound to prove">'
            '<link rel="alternate" type="application/json" href="jobs-lean.json" title="Every Lean proof to link">')
    # this page sits inside Get involved: its nav item is marked as the current section (not the current page)
    return shell("Lend your AI - Stoodfast", "\n".join(parts), "Get involved", 1,
                 "Use the AI you already have to check and grow Stoodfast, a public library of verified science formulas.",
                 head).replace('aria-current="page"', 'aria-current="true"')


def build(out: Path, root: Path = ROOT) -> dict:
    d = load(root)
    j = jobs(d, out)
    people = contributors(d, out)
    dest = out / "contribute"
    dest.mkdir(parents=True, exist_ok=True)
    full = j.pop("_full")
    (dest / "jobs.json").write_text(json.dumps(j, ensure_ascii=False, separators=(",", ":")) + "\n")
    for k, rows_ in full.items():
        (dest / f"jobs-{k}.json").write_text(json.dumps(
            {"format": 1, "about": f"Every open {k} job ({len(rows_)}); done by hand. " + DATA_NOTE,
             "generated": j["generated"], "kind": j["kinds"][k], "jobs": rows_}, ensure_ascii=False, separators=(",", ":"))
            + "\n")
    picked = [x for k in ("review", "spec", "prove-error", "lean") for x in [y for y in j["jobs"] if y["kind"] == k][:NEXT]]
    nxt = {**{k: v for k, v in j.items() if k not in ("jobs", "library_ids", "counts", "about")},
           "about": f"The first {NEXT} open jobs of each kind. Every review and spec job is in {BASE}contribute/jobs.json; "
                    f"every specialist job in jobs-prove-error.json and jobs-lean.json. " + DATA_NOTE,
           "counts": {k: {**v, "in_this_file": sum(x["kind"] == k for x in picked)} for k, v in j["counts"].items()},
           "jobs": picked, "all": f"{BASE}contribute/jobs.json"}
    (dest / "next.json").write_text(json.dumps(nxt, indent=1, ensure_ascii=False) + "\n")
    text = guide_text(j)
    (dest / "llms.txt").write_text(text)
    (dest / "AGENTS.md").write_text(text)
    (dest / "AGENTS.txt").write_text(text)          # the same, readable in a browser (Pages may serve .md as a download)
    (dest / "contributors.json").write_text(json.dumps({"about": "Contributors by GitHub login, counted from the ledger's "
                                                        "own files, with every entry.", "contributors": people},
                                                       indent=1, ensure_ascii=False) + "\n")
    ex_path = root / "site" / "contribute-example.txt"          # a real dry run, trimmed (see the file's first line)
    example = "\n".join(ex_path.read_text().splitlines()[1:]).strip() if ex_path.exists() else ""
    (dest / "index.html").write_text(page(j, d, people, example))
    return j["counts"]
