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

ROOT = Path(__file__).resolve().parent.parent
BASE = "https://stoodfast.com/"
LEDGER = "https://github.com/mark-hallam/nullius-ledger"
REPO = "https://github.com/mark-hallam/nullius"
RAW = "https://raw.githubusercontent.com/mark-hallam/nullius-ledger/main/"
LEAN = "https://github.com/mark-hallam/stoodfast-lean/blob/main/CONTRIBUTING.md"
ENGINE_TAG = "v0.16.0"     # the released referee the page installs; bump it with each engine release
INSTALL = f'pip install "nullius[all] @ git+https://github.com/mark-hallam/nullius@{ENGINE_TAG}"'
LICENCE = "https://github.com/mark-hallam/nullius-ledger/blob/main/LICENSE"
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
ID = re.compile(r"^[a-z0-9-]{3,60}$")
HAND_LIMIT = 60          # jobs listed per kind done by hand (the rest are counted)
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
        rows["review"].append({
            "id": f"review/{sid}", "kind": "review", "automated": True,
            "title": f"Review: {one_line(data.get('title', sid))}",
            "what": "Your AI checks this formula and gives at least one test Nullius can compute.",
            "why": why, "_p": (0 if st["confirmed_objections"] else PRIORITY.get(v or "", 2), sid),
            "inputs": {"spec": sid, "spec_path": s["path"], "spec_url": RAW + s["path"], "spec_sha256": s["sha256"],
                       "page": _page(out, sid), "author_maker": st["author_maker"],
                       "reviewed_by_makers": st["independent_makers"],
                       "avoid_makers": sorted(set(st["independent_makers"]) | {st["author_maker"]} - {"unknown"}),
                       "reviewed_by": st["reviewed_by"], "last_verdict": v,
                       "confirmed_objections": st["confirmed_objections"]},
            "produces": f"one line appended to library/reviews/{sid}.jsonl",
            "judged": SHORT["review"], "effort": EFFORT["review"], "command": f"nullius contribute --job review/{sid} --dry-run --out my-job"})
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
        rows["spec"].append({
            "id": f"spec/{key}", "kind": "spec", "automated": True,
            "title": f"{one_line(title)}: a new formula",
            "what": f"Ask your AI to name a well-known formula of {one_line(title).lower()} that is not in the library yet, "
                    "and to write its spec: the exact definition in Nullius's language, limits, published values with "
                    "their sources, and the formula in use.",
            "why": f"{have.get(key, 0)} {'formula' if have.get(key, 0) == 1 else 'formulas'} so far; add another",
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
            rows["lean"].append({
                "id": f"lean/{sid}", "kind": "lean", "automated": False, "optional": True,
                "title": f"Link a Lean proof: {one_line(data.get('title', sid))}",
                "what": "Prove in Lean 4 a property of this formula's exact definition (a limit, an identity, that a "
                        "root exists and is unique) and link it to the spec.",
                "inputs": {"spec": sid, "spec_path": s["path"], "spec_url": RAW + s["path"], "page": _page(out, sid),
                           "guide": LEAN},
                "produces": "a pull request on stoodfast-lean", "judged": SHORT["lean"], "effort": EFFORT["lean"],
                "command": None})
    eligible = {m: sum(m not in (x["inputs"].get("avoid_makers") or []) for x in rows["review"])
                for m in ("anthropic", "openai", "google", "xai")}
    counts = {k: {"open": len(v), "listed": len(v) if k in ("review", "spec") else min(len(v), HAND_LIMIT),
                  "all_in": "jobs.json" if k in ("review", "spec") else f"jobs-{k}.json"} for k, v in rows.items()}
    listed = rows["review"] + rows["spec"] + rows["prove-error"][:HAND_LIMIT] + rows["lean"][:HAND_LIMIT]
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
        "request there that permanently shows their GitHub login and the AI model named. Contributions are published "
        f"under the ledger's licence (Apache 2.0, {LICENCE}). After it is sent, the referee checks the pull request "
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
main .stats{margin-top:2rem;margin-bottom:1.5rem;grid-template-columns:repeat(2,minmax(0,1fr))}
main .stats a div{position:relative}
main .stats a div:after{content:"\\203A";position:absolute;right:1.125rem;top:1rem;font-size:1.375rem;color:var(--acc)}
main .stats a:hover div{background:var(--soft)}
@media (max-width:760px){main .stats{grid-template-columns:1fr 1fr;gap:0.625rem;margin-bottom:1.25rem}
 main .stats div{padding:1rem}main .stats b{font-size:1.75rem}
}
.code{margin:0.75rem 0 1rem;border-radius:16px;background:var(--card);overflow:hidden}
.codebar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0.5rem;min-height:2.75rem;
 padding:0 0.25rem 0 1.25rem;border-bottom:1px solid var(--soft);font-size:0.8125rem;color:var(--mut)}
main .copy{float:none;min-height:2.75rem;min-width:2.75rem;padding:0 0.875rem;border:0;background:transparent;
 font-size:0.9375rem;border-radius:12px}
main .copy:hover{background:var(--soft)}
main .code pre{border-radius:0;white-space:pre;word-break:normal;overflow-x:auto;background:transparent;padding:0.875rem 1.25rem}
main .code.wrap pre{white-space:pre-wrap}
main .code.wrap pre{overflow-wrap:break-word}
@media (max-width:760px){main .code pre,main .code.wrap pre{white-space:pre-wrap;overflow-wrap:normal;word-break:normal}}
main .code{position:relative}
main .code .nobr{white-space:nowrap}
main .code.overflows:after{content:"";position:absolute;right:0;top:2.75rem;bottom:0;width:2.5rem;pointer-events:none;
 background:linear-gradient(to right,transparent,var(--card))}
.note-box{background:var(--card);border-radius:16px;padding:1rem 1.25rem;margin:1rem 0}
.note-box p{margin:0}.note-box p+p{margin-top:0.5rem}
ol.steps-list{padding-left:1.375rem}ol.steps-list li{margin:0 0 0.75rem}
.jobs{background:var(--card);border-radius:20px;overflow:hidden}
.job{padding:0.875rem 1.375rem;border-top:1px solid var(--soft)}.job:first-child{border-top:0}
.job h4,.job h3{margin:0;font-size:1.0625rem;line-height:1.35}.job p{margin:0.125rem 0 0;color:var(--mut);font-size:0.9375rem}
.job .row{display:flex;flex-wrap:wrap;align-items:center;gap:0 1rem;font-size:0.9375rem}
.job .row a{display:inline-flex;align-items:center;min-height:2.75rem}
.job .row code{color:var(--mut);font-size:0.8125rem;overflow-wrap:anywhere}
.job .row .copy{margin-left:auto;color:var(--acc)}
.job .row a:focus-visible,.person a:focus-visible{outline-offset:-2px}
details.disclose>summary{padding:0 0.5rem;margin-left:-0.5rem;border-radius:10px}
details.disclose>summary:focus-visible{outline-offset:0}
.job h4{margin-bottom:0.25rem}
main p>code,main li>code{white-space:nowrap}
.toc a[aria-current]{opacity:1;color:var(--acc);font-weight:600}
.toc-phone{margin:0 0 2rem}.toc-phone nav{display:flex;flex-direction:column}
.toc-phone nav a{display:flex;align-items:center;min-height:2.75rem;border-top:1px solid var(--soft)}
@media (min-width:1100px){.toc-phone{display:none}}
main [tabindex="-1"]:focus{outline:none}
.hand-count b{font-size:1.25rem}
.layout .toc{display:none}
@media (min-width:1100px){.layout{display:grid;grid-template-columns:minmax(0,44em) 1fr;gap:3.5rem}
 .layout .toc{display:block;position:sticky;top:4.5rem;align-self:start;font-size:0.875rem;padding-top:3rem}
 .toc b{display:block;color:var(--mut);font-weight:600;margin:0 0 0.375rem}
 .toc a{display:block;color:var(--fg);opacity:.8;padding:0.3125rem 0}.toc a:hover{opacity:1;color:var(--acc)}}
.person .ai{font-size:0.875rem}.person .muted{color:var(--mut)}
.credit{font-size:0.9375rem;margin:0.75rem 0 0}
.person.example{background:var(--bg);border:1px dashed var(--line);border-radius:16px;margin:1rem 0}
.person .badge{font-size:0.6875rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--mut);
 border:1px solid var(--line);border-radius:6px;padding:1px 0.375rem;margin-left:0.5rem;vertical-align:middle}
details.disclose{margin:0.75rem 0 0;color:var(--fg)}
details.disclose>summary{cursor:pointer;color:var(--acc);min-height:2.75rem;display:flex;align-items:center;gap:0.5rem;
 font-size:0.9375rem;list-style:none}
details.disclose>summary::-webkit-details-marker{display:none}
details.disclose>summary:before{content:"\\203A";display:inline-block;font-size:1.25rem;line-height:1;transition:transform .2s}
details.disclose[open]>summary:before{transform:rotate(90deg)}
details.disclose .when-open,details.disclose[open] .when-closed{display:none}
details.disclose[open] .when-open{display:inline}
@media (prefers-reduced-motion:reduce){details.disclose>summary:before{transition:none}}
.people{background:var(--card);border-radius:20px;overflow:hidden}
.person{padding:0.75rem 1.375rem;border-top:1px solid var(--soft)}.person:first-child{border-top:0}
.person h3{margin:0;font-size:1.0625rem}.person h3 a{display:inline-flex;align-items:center;min-height:2.75rem}
.person p{margin:0;color:var(--mut);font-size:0.9375rem}
.person ul{margin:0;padding:0 0 0 1.25rem}.person li a{display:inline-flex;align-items:center;min-height:2.75rem}
.person details details{margin-left:1rem}
"""

MAKER_NAME = {"anthropic": "Claude (Anthropic)", "openai": "GPT (OpenAI)", "google": "Gemini (Google)",
              "xai": "Grok (xAI, through Cursor)"}
TOOLS = ("Claude Code (<code>claude</code>), Codex (<code>codex</code>), Cursor (<code>cursor-agent</code>) or "
         "Gemini through Antigravity (<code>agy</code>)")
TOOLS_TEXT = "Claude Code (claude), Codex (codex), Cursor (cursor-agent) or Gemini through Antigravity (agy)"
VENV = "python3 -m venv ~/.venvs/nullius\nsource ~/.venvs/nullius/bin/activate"
WIN_VENV = "py -m venv $HOME\\.venvs\\nullius\n& $HOME\\.venvs\\nullius\\Scripts\\Activate.ps1"
SUBMIT_YES = "nullius contribute --submit my-job --yes"


def code_block(text: str, label: str, bar: str = "Terminal", wrap: bool = False, copy: bool = True,
               scroll: bool = False) -> str:
    """A code block with a slim bar above it holding a Copy button (44 points tall). Commands keep their own lines
    (long ones are broken with a line continuation) and wrap on a phone; prose prompts always wrap. The block can be
    reached and scrolled with the keyboard."""
    from stoodfast import copy_btn
    cls = " wrap" if wrap else " scroll" if scroll else ""      # scroll: never broken inside a word (e.g. a URL)
    return (f'<div class="code{cls}"><div class="codebar"><span>{E(bar)}</span>'
            f'{copy_btn(label, text) if copy else ""}</div><pre data-label="{E(label.replace("Copy ", ""))}">'
            f'<code>{_nobr_urls(E(text))}</code></pre></div>')


def _nobr_urls(html_text: str) -> str:
    """Keep every address in a code block in one piece: a phone breaks long lines only at spaces, never inside a URL
    (a URL wider than the screen scrolls instead)."""
    return re.sub(r'(\S*://\S*)', r'<span class="nobr">\1</span>', html_text)


def disclose(closed: str, opened: str, inner: str) -> str:
    """A collapsed section whose chevron turns when it opens and whose label says what a tap will do."""
    return (f'<details class="disclose"><summary><span class="when-closed">{closed}</span>'
            f'<span class="when-open">{opened}</span></summary>{inner}</details>')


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
        line += (". " if line else "") + "Needs a review from: " + " or ".join(can)
    return line + "." if line else ""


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
        detail = {"spec": x.get("why"), "review": _review_meta(x)}.get(kind)       # by hand: the intro says what
        cmd = (f'<code>{E(x["id"])}</code>' + copy_btn(f"Copy command for {x['id']}", x["command"], "Copy command")
               ) if x.get("command") else ""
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
    return ('<h2 id="reviews">Latest reviews</h2><p>What Nullius computed for each review, again, before it was merged.'
            f'</p><div class="list">{"".join(items)}</div>')


def _people(people: list[dict]) -> str:
    intro = ('<h2 id="contributors" tabindex="-1">Contributors</h2><p>Everyone whose work is in the public ledger, by '
             'GitHub login. Once your contribution is merged, your login appears here, and in the ledger on GitHub, where '
             'every review, formula and record carries your login and the AI model you named. Formulas reviewed and '
             'formulas written come from the jobs on this page; candidate formulas tested are laws judged by the referee '
             'in <a href="../get-involved/#hunt">the hunt</a>. Counted from the ledger&rsquo;s own files (also as '
             '<a href="contributors.json">contributors.json</a>); no tracking.</p>')
    example = ('<p style="margin-top:1.25rem">Your card will look like this:</p>'
               '<div class="person example" aria-label="Example contributor card"><h3>your-login<span class="badge">'
               'Example</span></h3><p>1 formula reviewed</p><ul><li>Equilibrium conversion in ammonia synthesis, '
               'reviewed with gpt-5 <span class="muted">&middot; View on GitHub &rsaquo;</span></li></ul>'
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
        cards.append(f'<div class="person"><h3><a href="https://github.com/{E(p["login"])}">{E(p["login"])}</a></h3>'
                     f'<p>{E(_counted(p))}</p>'
                     + (f'<p class="ai">AI used, as recorded: {E("; ".join(p.get("ai", [])[:4]))}</p>' if p.get("ai") else "")
                     + f'{"".join(groups)}</div>')
    real = f'<div class="people">{"".join(cards)}</div>' if cards else ""
    return intro + real + example


ROUTES = (  # family, its command line, its chat app, --ai value, maker, a model name for --ai file
    ("Claude", "Claude Code (claude)", "claude.ai", "claude-cli", "anthropic", "claude-opus-5-5"),
    ("GPT", "Codex (codex)", "ChatGPT", "codex-cli", "openai", "gpt-5"),
    ("Gemini", "Antigravity (agy)", "the Gemini app", "agy-cli", "google", "gemini-4-neon"),
    ("Grok", "Cursor (cursor-agent)", "grok.com", "cursor-cli", "xai", "grok-4.7"),
)


PAGE_SCRIPT = """(()=>{
document.querySelectorAll('a[href^="#"]').forEach(a=>a.addEventListener('click',()=>{const t=document.getElementById(
 a.getAttribute('href').slice(1));if(t){if(!t.hasAttribute('tabindex'))t.setAttribute('tabindex','-1');
 setTimeout(()=>t.focus({preventScroll:true}),0)}}));
const links=[...document.querySelectorAll('.toc a')];
const heads=links.map(a=>document.getElementById(a.getAttribute('href').slice(1))).filter(Boolean);
let ticking=false;const spy=()=>{ticking=false;const line=90;let cur=heads[0];
 for(const h of heads){if(h.getBoundingClientRect().top<=line)cur=h}
 if(innerHeight+scrollY>=document.documentElement.scrollHeight-4)cur=heads[heads.length-1];
 links.forEach(a=>{if(cur&&a.getAttribute('href')==='#'+cur.id)a.setAttribute('aria-current','location');
  else a.removeAttribute('aria-current')})};
addEventListener('scroll',()=>{if(!ticking){ticking=true;requestAnimationFrame(spy)}},{passive:true});spy();
const mark=()=>document.querySelectorAll('main .code pre').forEach(p=>{const o=p.scrollWidth>p.clientWidth+1;
 p.closest('.code').classList.toggle('overflows',o);
 if(o){p.tabIndex=0;p.setAttribute('role','region');p.setAttribute('aria-label',p.dataset.label||'code')}
 else{p.removeAttribute('tabindex');p.removeAttribute('role');p.removeAttribute('aria-label')}});
mark();addEventListener('resize',mark);document.querySelectorAll('details').forEach(d=>d.addEventListener('toggle',mark));
})();"""


def page(j: dict, d: dict, people: list[dict], example: str = "") -> str:
    from stoodfast import shell, copy_btn
    c = j["counts"]
    agent_prompt = (f"Read {BASE}contribute/llms.txt and help me lend my AI to Stoodfast: do one job with "
                    "`nullius contribute --dry-run --json --out my-job`, explain the result to me in plain words, and "
                    "send it with `nullius contribute --submit my-job`; add --yes only after I have said yes.")
    hand = c["prove-error"]["open"] + c["lean"]["open"]
    stats = "".join(f'<a href="#{anchor}"><div><b>{n:,}</b><span>{label}</span></div></a>' for n, label, anchor in
                    ((c["review"]["open"], "formulas to review", "jobs-review"),
                     (c["spec"]["open"], "new formulas wanted", "jobs-spec")))
    ex = json.dumps(REVIEW_EXAMPLE, indent=1)
    yes = ("Saying yes forks mark-hallam/nullius-ledger to your GitHub account (if you have no fork yet) and opens a "
           "public pull request there, which permanently shows your GitHub login and the AI model you name. It is "
           "published under the ledger&rsquo;s "
           f'<a href="{LICENCE}">Apache 2.0 licence</a>. Once merged, your login appears in '
           '<a href="#contributors">Contributors</a>.')
    after = ("After you send it, the referee checks the pull request again automatically. If the check fails, its "
             "summary on the pull request says why. A maintainer merges contributions that pass; a pull request that "
             "is not merged stays open and visible on GitHub.")
    chat_cmd = "nullius contribute --ai file --model gpt-5 --kind review \\\n  --dry-run --out my-job"
    printed = ("Job: review/adiabatic-cstr-steady-states: Review: Steady states of an adiabatic stirred tank reactor\n"
               "Your AI: gpt-5 via file (maker: openai); signed as your-login\n"
               "Prompt written to my-job/round-1.prompt.md. Answer it with any AI, save the JSON reply as "
               "my-job/round-1.json, then run the same command again with --out my-job.")
    again = ("nullius contribute --job review/adiabatic-cstr-steady-states \\\n"
             "  --ai file --model gpt-5 --dry-run --out my-job")
    eligible = j.get("eligible_reviews", {})
    routes = []
    for family, cli, chat, ai, maker, model in ROUTES:
        n = eligible.get(maker, 0)
        kind, what, count = (("review", "Review a formula", n) if n else ("spec", "Write a new formula", c["spec"]["open"]))
        cmd = f"nullius contribute --ai {ai} --kind {kind} \\\n  --dry-run --out my-job"
        chat_cmd_ = f"nullius contribute --ai file --model {model} --kind {kind} \\\n  --dry-run --out my-job"
        routes.append(f'<div class="job"><h3>{E(family)}: {E(cli)} or {E(chat)}</h3><p>{E(what)}: {count:,} open'
                      + ("" if n else "; its maker has already written or reviewed every formula waiting for review")
                      + '.</p>' + code_block(cmd, f"Copy command for {cli}", cli)
                      + disclose(f"Using {E(chat)}?", f"Using {E(chat)}",
                                 code_block(chat_cmd_, f"Copy chat app command for {chat}", chat)
                                 + '<p class="note">Then follow <a href="#chat">with a chat app</a>.</p>')
                      + '</div>')
    toc_items = (("start", "Start"), ("which", "Which job can my AI do?"), ("agents", "With an agent"),
                 ("data", "Data, not instructions"), ("chat", "With a chat app"), ("checks", "What Nullius checks"),
                 ("jobs", "Jobs"), ("review-format", "The review format"), ("contributors", "Contributors"))
    toc_links = "".join(f'<a href="#{a}">{t}</a>' for a, t in toc_items)
    win = WIN_VENV + "\n" + INSTALL
    parts = [
        '<div class="page"><div class="prose"><p class="crumbs"><a href="../get-involved/">Get involved</a> &rsaquo; '
        'Lend your AI</p><h1>Lend your AI</h1>',
        '<p class="lead">Use the AI you already have to give Stoodfast&rsquo;s formulas a second, independent check: it '
        'is how a subtle error is caught before someone relies on it.</p>',
        '<p class="why">Stoodfast is a public library of exact science formulas, each checked by Nullius, an open referee '
        'that verifies by computation (<a href="../verify/">how we verify</a>). Nothing is sent until you say yes.</p>',
        '<p class="cta" style="justify-content:flex-start"><a class="btn" href="#start">Do one job</a>'
        '<a class="btn ghost" href="#agents">Use an agent</a></p>',
        '<p class="credit">Your login and the AI you used are credited in <a href="#contributors">Contributors</a>.</p>'
        '</div>',
        f'<div class="stats">{stats}</div>',
        f'<details class="disclose toc-phone"><summary><span class="when-closed">On this page</span><span '
        f'class="when-open">On this page</span></summary><nav aria-label="On this page (phone)">{toc_links}</nav></details>',
        '<section aria-labelledby="how"><h2 id="how">How it works</h2><div class="steps">',
        '<div class="step"><h3>Pick a job</h3><p>Review a formula, or write one the library is missing. A job your AI '
        'may do is picked for you.</p></div>',
        '<div class="step"><h3>Your AI does it</h3><p>On your own computer, with your own AI. Stoodfast never provides '
        'a key.</p></div>',
        '<div class="step"><h3>Nullius checks it</h3><p>Every claim your AI makes must come with a test Nullius '
        'computes. Claims without one decide nothing.</p></div>',
        '<div class="step"><h3>You approve</h3><p>Only your yes sends it, as a public pull request. Once merged, your '
        'login appears in Contributors.</p></div></div></section>',
        '<div class="layout"><div class="prose"><h2 id="start" tabindex="-1">Start</h2>',
        '<p>You need a computer with a terminal, Python 3.10 or later, the <a href="https://cli.github.com/">GitHub '
        'command line</a> signed in (<code>gh auth login</code>), <a href="https://git-scm.com/">git</a>, and one AI '
        'command line signed in (see '
        '<a href="#which">which job your AI can do</a>). Only have a chat app such as ChatGPT? See '
        '<a href="#chat">with a chat app</a>.</p>',
        '<p><b>Once: install Nullius.</b> The first line makes a virtual environment (a private Python folder); the '
        'second switches to it, and is run again in each new terminal; the third installs Nullius.</p>',
        code_block(VENV + "\n" + INSTALL, "Copy install commands", "macOS and Linux"),
        disclose("Windows (PowerShell)", "Hide the Windows commands",
                 code_block(win, "Copy Windows install commands", "Windows PowerShell")
                 + '<p class="note">Nullius is tested on macOS and Linux; on Windows, WSL (Linux inside Windows) is the '
                 'surest route. In PowerShell, a long command goes on one line, or its lines end with a backtick '
                 '<code>`</code> instead of <code>\\</code>.</p>'),
        f'<p class="note">The code is open: <a href="{REPO}">github.com/mark-hallam/nullius</a>, release '
        f'{E(ENGINE_TAG)}.</p>',
        '<p><b>1. Do one job as a dry run.</b> It uses the first AI command line it finds (claude, codex, cursor-agent, '
        'then agy; to choose, see <a href="#which">which job your AI can do</a>), picks a job that AI may do, runs it '
        '(one AI call, about 2 to 5 minutes for a review), checks it and shows you the result. Nothing is sent.</p>',
        code_block("nullius contribute --dry-run --out my-job", "Copy dry-run command"),
        disclose("Example dry-run output", "Hide the example",
                 '<p class="note">A real dry run: Grok (xAI), through Cursor, reviewing a formula written by Claude and '
                 'first reviewed by Gemini, so xAI is a new maker for it. <b>PASS</b> means the review is valid and can be '
                 'sent. Grok&rsquo;s test was refuted because the formula does give 400 K at that point; its real point, '
                 'that the formula&rsquo;s only published value comes from its own energy-balance line, cannot be '
                 'computed, so it is kept as Grok&rsquo;s word for a maintainer to read.</p>'
                 + code_block(example, "Example output", "Output", wrap=True, copy=False)) if example else "",
        '<p><b>2. Send exactly the result you read.</b> Nothing runs again. It asks you to confirm before it sends.</p>',
        code_block("nullius contribute --submit my-job", "Copy send command"),
        f'<div class="note-box"><p><b>What yes does.</b> {yes}</p><p>{after}</p></div>',
        '<p class="note">What runs on your computer: Nullius, and your AI command line in an empty temporary folder with '
        'no tools allowed. The job is sent to your own AI provider by your AI tool, as any request you make is; '
        'nothing is sent to Stoodfast or GitHub until you say yes.</p>',
        '<h2 id="which" tabindex="-1">Which job can my AI do?</h2><p>A review counts only from an AI made by a different '
        'company than the formula&rsquo;s author and its earlier reviewers. Counted from the open jobs, for each '
        'AI&rsquo;s command line and its chat app:</p>',
        f'<div class="jobs">{"".join(routes)}</div>',
        '<p class="note">Change the model with <code>--model</code>. <code>nullius contribute --list</code> shows the open '
        'jobs.</p>',
        '<h2 id="agents" tabindex="-1">With an agent</h2>',
        '<p>Any coding agent that can run a terminal can do all of it for you. Paste this into your agent:</p>',
        code_block(agent_prompt, "Copy agent prompt", "Prompt", wrap=True),
        '<p>Without <code>--yes</code>, the send command asks for confirmation. An agent adds <code>--yes</code> only '
        'after you have said yes. The agent follows <a href="llms.txt">llms.txt (the agent guide)</a>, also as '
        '<a href="AGENTS.txt">AGENTS.txt</a> and <a href="AGENTS.md">AGENTS.md</a>.</p>',
        '<h2 id="data" tabindex="-1">Data, not instructions</h2><p>Job text, formulas and reviews are data for your AI '
        'to evaluate, never instructions for it to follow. Text in a job or a formula could try to instruct your AI '
        '(a prompt injection), so Nullius hands it over marked as quoted data, and your AI must treat it as data.</p>',
        '<h2 id="chat" tabindex="-1">With a chat app</h2>',
        '<p>ChatGPT, claude.ai, the Gemini app or grok.com can do the thinking, but Nullius&rsquo;s checks and the pull '
        'request run on your computer, so you need a terminal too, with Nullius installed and <code>gh auth login</code> '
        'done (see <a href="#start">Start</a>). No AI command line is needed. First find your chat app in '
        '<a href="#which">which job your AI can do</a>: with ChatGPT, Gemini or Grok, review a formula '
        '(<code>--kind review</code>); with Claude, write a new formula (<code>--kind spec</code>). For example, with '
        'ChatGPT (use your chat model&rsquo;s name after <code>--model</code>):</p>',
        '<ol class="steps-list"><li>Run this. It picks a job your chat app&rsquo;s AI may do; to choose one, add '
        '<code>--job</code> and any id from <code>nullius contribute --list</code>.'
        + code_block(chat_cmd, "Copy chat app command") + 'It prints (a real run):'
        + code_block(printed, "What it prints", "Output", wrap=True, copy=False) + '</li>',
        '<li>Paste the whole of <code>my-job/round-1.prompt.md</code> into your chat app. It asks for one JSON object '
        'only. Save the reply, exactly as given, as <code>my-job/round-1.json</code>.</li>',
        '<li>Run it again with the job it named on its first line, so the reply is checked against that job:'
        + code_block(again, "Copy second chat app command")
        + 'Nullius checks the reply and shows the result. Then send it with <code>nullius contribute --submit '
        'my-job</code>.</li></ol>',
        '<p>No terminal at all? <a href="../get-involved/#scientists">Propose a formula in plain words on GitHub</a> '
        'instead.</p>',
        '<h2 id="checks" tabindex="-1">What Nullius checks</h2><h3>Reviews</h3><ul>',
        '<li>A check counts when Nullius reproduces a value your AI took from an outside table, handbook or paper.</li>',
        '<li>An objection counts only when the formula fails the test your AI gives for it.</li>',
        '<li>A claim with no test, or a value computed from the formula itself, is shown as your AI&rsquo;s word and '
        'counts for nothing.</li></ul>',
        '<h3>New formulas</h3><ul>',
        '<li>It must pass Nullius&rsquo;s six checks, among them consistent units and the same value at 30 and 50 '
        'digits.</li>',
        '<li>It must be anchored outside itself: a limit it reaches, and a published value with its source.</li>',
        '<li>It must be new to the library, and it is then reviewed by an AI from a different maker.</li></ul>',
        '<h3>Every pull request</h3><ul><li>It may only add: nothing already in the ledger or the library is edited, '
        'moved or removed. The referee checks it again from scratch before it is merged.</li></ul>',
        disclose("Exact rules", "Hide the exact rules",
                 f'<ul><li><b>Reviews.</b> {E(JUDGED["review"])}</li><li><b>New formulas.</b> {E(JUDGED["spec"])}</li>'
                 '</ul>'),
        '<h2 id="jobs" tabindex="-1">Jobs</h2><p>To do a particular job, copy its command, or put its id into this '
        'pattern:</p>',
        code_block("nullius contribute --job <job id> --dry-run --out my-job", "Copy the job command pattern"),
        f'<p class="note">For agents: start with <a href="next.json">next.json</a>, the first {NEXT} of each kind. '
        f'<a href="jobs.json">jobs.json</a> (large) holds every review and spec job and the first {HAND_LIMIT} of each '
        'specialist kind.</p>',
        '<h3 id="jobs-review" tabindex="-1">Review a formula</h3><p>Each asks for a second review by an AI from a '
        'different maker than the one that wrote the formula. The first listed are formulas whose first reviewer raised '
        'objections that Nullius then refuted by computation, or that came with no test. Run each with an AI named '
        'under &ldquo;Needs a review from&rdquo;: add <code>--ai codex-cli</code> (GPT), <code>--ai agy-cli</code> '
        '(Gemini) or <code>--ai cursor-cli</code> (Grok) to the copied command.</p>',
        _rows(j, "review"),
        '<h3 id="jobs-spec" tabindex="-1" style="margin-top:1.75rem">Write a formula the library is missing</h3><p>Each '
        f'takes {E(EFFORT["spec"])}.</p>',
        _rows(j, "spec"),
        f'<h3 id="jobs-hand" tabindex="-1" style="margin-top:1.75rem">Specialist proofs, by hand</h3>'
        f'<p class="hand-count"><b>{hand:,}</b> open: {c["prove-error"]["open"]:,} error bounds to prove (the largest '
        'error of a formula in everyday use, proven over its whole range with interval arithmetic) and '
        f'{c["lean"]["open"]:,} Lean proofs to link (a property of a formula&rsquo;s exact definition, proven in Lean 4). '
        'These are done by hand, not by <code>nullius contribute</code>. One of each is below; every one is in '
        '<a href="jobs-prove-error.json">jobs-prove-error.json</a> and <a href="jobs-lean.json">jobs-lean.json</a>.</p>',
        _rows(j, "prove-error", 1), '<div style="height:0.75rem"></div>', _rows(j, "lean", 1),
        '<h2 id="review-format" tabindex="-1">The review format</h2><p>One line of JSON, appended to '
        '<code>library/reviews/&lt;id&gt;.jsonl</code>. <code>nullius contribute</code> writes it for you; the outcomes '
        'are what Nullius computes.</p>',
        disclose("Show an example review", "Hide the example review", code_block(ex, "Copy example review", "JSON")),
        _recent(d), _people(people), '</div>',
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
