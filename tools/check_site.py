#!/usr/bin/env python3
"""Checks of the site builder that would have caught each fault found in the December 2026 code review. Standard
library only; run before every build (site.yml does):

    python tools/check_site.py            (builds the site into a temporary folder for the whole-site checks)
    python tools/check_site.py _site      (the same, on a site that is already built)

Each check builds a small case by hand and asserts what a page or a feed must say. The build itself also refuses to
run when the real data breaks these rules (stoodfast.check_bounds, check_in_use, build.check_unique_ids).
"""
from __future__ import annotations

import decimal
import json
import re
from decimal import Decimal
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))

import build  # noqa: E402
import contribute  # noqa: E402
import kinds  # noqa: E402
import library  # noqa: E402
import stoodfast  # noqa: E402
from figures import certificate_matches, has_proven_bound, pct, pct_up  # noqa: E402
from safety import E, plain_stats, pretty_math_prose, readable  # noqa: E402

FAILED = []


def check(name, ok, detail=""):
    if not ok:
        FAILED.append(f"{name}{': ' + detail if detail else ''}")


def refuses(fn) -> bool:
    try:
        fn()
    except SystemExit:
        return True
    return False


def proven_bounds():
    """A proven bound is rounded up to two significant figures and keeps its zeros before the decimal point."""
    for x, want in ((0.1, "10%"), (0.191, "20%"), (0.995, "100%"), (1.23, "130%"), (0.11, "11%"), (5.5e-05, "0.0055%"),
                    (4.9e-06, "0.00049%"), (0.00038, "0.038%"), (0.0, "0%"), (2.0, "200%")):
        check(f"pct_up({x})", pct_up(x) == want, f"{pct_up(x)!r}, want {want!r}")
    check("pct of a tiny non-zero error", pct(3e-12) != "0%", pct(3e-12))
    check("pct(0)", pct(0.0) == "0%", pct(0.0))
    check("pct(None)", pct(None) == "")


def certificates():
    """A certificate proves one fingerprint; an unproven certificate is never shown as proven."""
    cert = {"id": "x", "proven": True, "bound": 1e-4, "formula": {"id": "C9", "fingerprint": "aaaa"}}
    check("certificate for another fingerprint", not certificate_matches(cert, "bbbb"))
    check("certificate for its own fingerprint", certificate_matches(cert, "aaaa"))
    check("certificate without a fingerprint", not certificate_matches({"formula": {"id": "C9"}}, None))
    best = {"largest_error": 1e-4}
    check("proven: false is not proven", not has_proven_bound({"most_exact_formula": best,
                                                               "proven_error_bound": {"proven": False, "bound": 1e-3}}))
    check("proven: true is proven", has_proven_bound({"most_exact_formula": best,
                                                      "proven_error_bound": {"proven": True, "bound": 1e-3}}))


def live_certificates():
    """On the real data: every formula entry that shows a proven bound is the formula its certificate proves."""
    meta, laws = build.load()
    by_pack = build.classify(meta, laws)
    certs = library.certificates()
    for fid, items in by_pack.items():
        c = certs.get(fid)
        if not c:
            continue
        on = [x for x in items if certificate_matches(c, x["fingerprint"])]
        same_id = [x for x in items if x["id"] == (c.get("formula") or {}).get("id")]
        if same_id and not on:
            print(f"note: {fid}: certificate of {c['formula']['id']} proves an earlier wording; not shown as proven")


def referee_text():
    """E() escapes and nothing else; the referee's terse p-value is rewritten only in its own wording."""
    check("E() leaves physics text alone", E("a pressure-release (p = 0) plane") == "a pressure-release (p = 0) plane")
    check("E() leaves units in code alone", E("S in uV/K") == "S in uV/K")
    check("readable() rewrites a chi-squared p-value", readable("chi2/dof = 33.4 (p = 0); worst point") ==
          "chi2/dof = 33.4 (p < 0.001); worst point")
    check("readable() leaves other (p = 0) alone", readable("diffuse surfaces (p = 0)") == "diffuse surfaces (p = 0)")


def pure_form_checks():
    check("no checks is not all passed", not library._all_passed([]))
    check("null checks is not all passed", not library._all_passed(None))
    check("all passed", library._all_passed([{"passed": True}]))
    check("one failed", not library._all_passed([{"passed": True}, {"passed": False}]))


def tuned_marks():
    pf = {"mathml": {"target": "<math><mn>5</mn><mo>+</mo><mi>zeta</mi><mo>(</mo><mn>5</mn><mo>)</mo><mo>*</mo>"
                               "<mn>0.6</mn><mo>*</mo><mn>0.6</mn></math>"}, "text": {"target": "5 + zeta(5)*0.6*0.6"}}
    m, unmarked = library._marked(pf, ["0.6", "5"], "x")
    check("a tuned decimal is marked everywhere", m.count('<mn class="tn">0.6</mn>') == 2, m)
    check("a whole number that also appears elsewhere is not marked", '<mn class="tn">5</mn>' not in m, m)
    check("and is named instead", unmarked == ["5"], str(unmarked))


def tuned_numbers():
    for expr in ("x**(1/0)", "1.2345678e400*x", "x**(1/5)"):
        try:
            build.tuned_numbers(expr)
        except (ZeroDivisionError, OverflowError, ValueError) as e:
            check(f"tuned_numbers({expr!r})", False, repr(e))


def baselines():
    """With two formulas in use, a candidate is compared with ONE of them: the most accurate, its error and its
    tuned numbers together."""
    meta = {"problems": {"p": {"in_use": ["A", "B"]}}}
    law = lambda i, err, tuned, surv=True: {"pack": "p", "id": i, "error": err, "tuned": tuned, "survived": surv}  # noqa: E731
    laws = [law("A", 0.003, 2), law("B", float("inf"), 0), law("N", 0.0001, 1)]
    build.classify(meta, laws)
    n = laws[2]
    check("baseline error", n["baseline"] == 0.003, str(n["baseline"]))
    check("a candidate with fewer tuned numbers than the best formula in use is a new formula",
          n["kind"].startswith("New formula"), n["kind"])


def unique_ids():
    meta = {"problems": {}}
    a = {"pack": "p", "id": "R8", "fingerprint": "a" * 12}
    check("two laws with one id are refused", refuses(lambda: build.check_unique_ids(meta, [a, {**a, "fingerprint": "b" * 12}])))
    check("problems.json naming a missing law is refused",
          refuses(lambda: build.check_unique_ids({"problems": {"p": {"in_use": ["X1"]}}}, [a])))


def record_times():
    check("times with offsets sort as instants",
          build._when("2026-12-08T10:00:00+11:00") < build._when("2026-12-08T00:30:00Z"))


def reviews():
    """A contributed spec's author is its contributor's AI; a review whose objections stand never closes the job."""
    spec = {"data": {"id": "foo", "contributor": {"login": "someone", "model": "claude-opus-5-5"}}, "sha256": "s"}
    ok = {"spec_sha256": "s", "reviewer": "r", "model": "claude-sonnet",
          "checks": [{"outcome": "confirmed", "source": "Table 3 of an outside paper"}]}
    st = contribute.review_state(spec, [ok])
    check("contributed spec author", st["author_maker"] == "anthropic", st["author_maker"])
    check("same maker is not independent", st["independent_makers"] == [], str(st["independent_makers"]))
    wrong = [{"spec_sha256": "s", "reviewer": "r1", "model": "gpt-5", "issues": [{"test": {}, "outcome": "stands"}]},
             {"spec_sha256": "s", "reviewer": "r2", "model": "gemini-3", "issues": [{"test": {}, "outcome": "stands"}]}]
    st = contribute.review_state({"data": {"id": "foo"}, "sha256": "s"}, wrong)
    check("standing objections do not count as reviews", st["independent_makers"] == [], str(st["independent_makers"]))
    check("standing objections are counted", st["confirmed_objections"] == 2, str(st["confirmed_objections"]))
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "foo.jsonl"
        f.write_text(json.dumps({"checks": [{"outcome": "confirmed", "source": "com​puted from the spec"}]}) + "\n")
        r = contribute._read_lines(f, Path(t))[0]
        check("zero-width characters are stripped before the self-made filter",
              contribute._outcomes(r)["confirmed_self_made"] == 1, str(contribute._outcomes(r)))
        f.write_text('{"broken": \n')
        check("a malformed review line stops the build", refuses(lambda: contribute._read_lines(f, Path(t))))


def in_use_table():
    """Each row of the audits table is its own entry's: the build refuses an entry whose printed bound is not its
    stored one (the guards are exercised in audits_rule)."""
    stoodfast.check_audits()
    rows = stoodfast.audit_rows()
    check("the audits table has one row for each audit", len(rows) == len({r["id"] for r in rows})
          == len(stoodfast.audit_data()["formulas"]))
    check("no name, number or verdict of an audit is typed in the site's code",
          not hasattr(stoodfast, "IN_USE_PROVEN") and not hasattr(stoodfast, "IN_USE_LIBRARY"))


def workflow():
    """The push-mode referee base resets every path the referee judges, so a push is judged on all it adds."""
    yml = (ROOT / ".github" / "workflows" / "rejudge.yml").read_text()
    m = re.search(r'JUDGED="([^"]+)"', yml)
    judged = set(m.group(1).split()) if m else set()
    try:
        from nullius import ledger as referee
        want = {p.rstrip("/") for p in (referee.LIBRARY_SPECS, referee.LIBRARY_CONNECTIONS, referee.LIBRARY_REVIEWS,
                                         referee.LIBRARY_PURE)}
        want.add("ledger")
    except ImportError:
        want = {"ledger", "library/specs", "library/connections.jsonl", "library/reviews", "library/pure"}
    check("rejudge.yml push base covers every judged path", want <= judged, f"missing {sorted(want - judged)}")
    check("rejudge.yml uses the list for both steps", yml.count("-- $JUDGED") == 2)


def map_script():
    src = (ROOT / "site" / "map_page.py").read_text()
    check("map: a malformed #hash cannot stop the map", "decodeURIComponent(location.hash.slice(1))}catch" in src
          and src.count("decodeURIComponent(") == 1)
    check("map: a pinch from one point cannot divide by zero", "if(!(pinch.d>0))" in src)


def r7_design_checks():
    """Checks for round-7 design, honesty, accessibility, and agent-readiness fixes."""
    # Plain-English statistics + math prose
    ps = plain_stats("rejected by the data: chi2/dof = 33.4 (p = 0); worst point S = 1200 uV/K off by -0.687%")
    check("plain_stats leads with plain words", ps.startswith("its errors on the test data"), ps)
    check("plain_stats never prints p = 0", "(p = 0)" not in ps and "p < 0.001" in ps, ps)
    check("pretty_math_prose keeps r_H uppercase H", "r_H" in pretty_math_prose("r_H = <tau^2>/<tau>^2") and "rₕ" not in pretty_math_prose("r_H"))

    # Named-parts rendering for long everyday formulas (Hall factor R8)
    meta, laws = build.load()
    by_pack = build.classify(meta, laws)
    r8 = next(x for x in by_pack["hall-factor"] if x["id"] == "R8")
    res = library._named_parts(r8["expression"], "r_H", r8["tuned_names"], "Hall factor")
    check("hall-factor R8 renders as named parts", res is not None)
    if res:
        parts_html, unmarked = res
        check("named parts include Joined form, Branch A, Branch B, Switch",
              all(k in parts_html for k in ("Joined form", "Branch A", "Branch B", "Switch")), parts_html[:200])
        check("named parts mark tuned 0.7 and 29/5",
              '<mn class="tn">0.7</mn>' in parts_html and '<mfrac class="tn"><mn>29</mn><mn>5</mn></mfrac>' in parts_html,
              parts_html)
        switch_html = parts_html.split("Switch (0 to 1)", 1)[-1]
        check("named parts switch does not split 2**(29/5) into 32 and 4/5",
              "<mn>32</mn>" not in switch_html and "<mn>4</mn><mn>5</mn>" not in switch_html, switch_html)
        check("named parts renders exp(2 - x) when e is elementary charge",
              '<mi mathvariant="normal">exp</mi>' in parts_html, parts_html)

    # Hall factor exact definition Copy LaTeX/Python/text and 4-line summary strip
    hf_pure = library.pure_forms().get("hall-factor")
    if hf_pure:
        copies_html = library._copies(hf_pure["exact_definition"], "Hall factor", "the exact definition", "r_H")
        check("hall-factor Copy LaTeX starts with r_H =", "r_H = " in copies_html, copies_html[:220])
        check("hall-factor Copy Python defines r_H and S", "def r_H(" in copies_html and "def S(" in copies_html, copies_html)
        check("hall-factor Copy text includes r_H = and S =", "r_H = (3/4)*fermi" in copies_html and "S = k_B*" in copies_html, copies_html)

    # Every constant across all pure forms has an explicit SI unit in CONSTANT_INFO
    missing_consts = set()
    for p in sorted((ROOT / "library" / "pure").glob("*.json")):
        d = json.loads(p.read_text())
        for k in d.get("constants") or []:
            if k not in library.CONSTANT_INFO:
                missing_consts.add(k)
    check("all pure-form constants have SI units in CONSTANT_INFO", not missing_consts,
          f"missing: {sorted(missing_consts)}")

    # Agent llms.txt size (<10 KB), accurate compact.json size, and shared lookup file with paste prompt
    lib, lib_entries = library.entries(meta, by_pack)
    findings_feed = build.feed(meta, laws)
    graph = library.graph(lib, lib_entries)
    counts = stoodfast.site_counts(lib_entries, graph, findings_feed)
    top = stoodfast.greatest(lib_entries)
    llms_txt = stoodfast.guide(lib_entries, top, counts, compact_bytes=133429)
    check("site llms.txt is under 10 KB", len(llms_txt.encode("utf-8")) < 10_000, f"{len(llms_txt.encode('utf-8'))} bytes")
    check("site llms.txt names formulas/compact.json with real size",
          "formulas/compact.json" in llms_txt and "about 134 KB" in llms_txt and "under 80 KB" not in llms_txt)
    agents_html = stoodfast.agents_page(lib_entries, compact_bytes=133429)
    check("agents paste prompt names formulas/compact.json and real size",
          "formulas/compact.json" in agents_html and "about 134 KB" in agents_html and "under 80 KB" not in agents_html)
    check("agents uses slim codebar, no floating has-copy",
          'class="codebar"' in agents_html and "has-copy" not in agents_html)

    # Home: single BETA badge, distinct proven counts, Start here, no floating copy buttons
    home_html = stoodfast.home(lib_entries, graph, findings_feed)
    beta_count = len(re.findall(r'class="beta"|in beta\b|Status: beta|>\s*Beta\s*<', home_html))
    check("home carries no beta label", beta_count == 0, f"count={beta_count}")
    check("home has Start here section", 'id="start-here"' in home_html)
    check("home distinguishes the two proven counts",
          "library formulas with a proven error bound" in home_html
          and "audits of published everyday formulas, each proven" in home_html)
    check("home uses codebar for agent quickstart", 'class="codebar"' in home_html)

    # How we verify: all 7 numbered overview cards, version explanation, no skipped heading levels
    v_html = stoodfast.verify_page()
    check("verify overview cards cover sections 1 to 7 without gaps",
          v_html.count('class="step"') == 7 and all(f'href="#sec-{i}"' in v_html for i in range(1, 8)))
    check("verify explains package version vs recorded referee version",
          "About the two version numbers:" in v_html and "Referee 0.4.2" in v_html)
    check("verify uses slim codebar, no floating has-copy",
          'class="codebar"' in v_html and "has-copy" not in v_html)
    levels = [int(m) for m in re.findall(r"<h([1-6])\b", v_html)]
    skipped = [(a, b) for a, b in zip(levels, levels[1:]) if b > a + 1]
    check("verify page has no skipped heading levels", not skipped, str(skipped))
    check("verify page states computed exact values vs lab measurements",
          "computed exact values" in v_html and "lab measurements" in v_html)

    # Get involved: truthful hunt disclosure before command, other-AI flags, phone path, no floating copy
    inv_html = stoodfast.involved_page()
    hunt_idx = inv_html.find("nullius hunt --ledger")
    sub_idx = inv_html.find("your own AI subscription")
    pub_idx = inv_html.find("without <code>--submit</code>")
    check("get-involved explains own AI subscription and publishing before hunt command",
          0 < sub_idx < hunt_idx and 0 < pub_idx < hunt_idx)
    check("get-involved explains other AIs and true CLI flags",
          "--proposer" in inv_html and "--auditors" in inv_html and "--ai" in inv_html)
    check("get-involved offers phone path and notes computer requirement",
          "On a phone?" in inv_html and "Needs a computer" in inv_html)
    check("get-involved uses slim codebar, no floating has-copy",
          'class="codebar"' in inv_html and "has-copy" not in inv_html)

    # AI in science: single link per card, no doubled Preprint
    ai_html = stoodfast.ai_page()
    cards = re.findall(r'<article class="item ai"[^>]*>.*?</article>', ai_html, re.S)
    check("ai-science renders cards", len(cards) > 0)
    bad_cards = [i for i, c in enumerate(cards) if c.count("<a ") != 1]
    check("ai-science has exactly one link per card", not bad_cards, f"cards with !=1 link: {bad_cards}")
    doubled_preprint = [i for i, c in enumerate(cards) if re.sub(r"<[^>]+>", " ", c).lower().count("preprint") > 1]
    check("ai-science cards never say Preprint twice", not doubled_preprint, f"cards: {doubled_preprint}")

    # Proven-claims table: every row has a specific link (not generic folder) and filters
    inuse_html = stoodfast.in_use_section(set(lib_entries))
    inuse_rows = re.findall(r"<tr data-field=.*?</tr>", inuse_html, re.S)
    check("proven-claims table has a row for every audit", len(inuse_rows) == len(stoodfast.audit_rows()))
    check("every proven-claims row links to its audit's own page and to its proof script",
          all('<a href="../claims/' in r and 'class="inuse-detail"' in r and f'href="{stoodfast.PROOFS}"' not in r for r in inuse_rows))
    check("proven-claims table has field and label filters, and shows a first page of rows",
          'id="inuse-field"' in inuse_html and 'id="inuse-verdict"' in inuse_html and 'id="inuse-more"' in inuse_html)

    # Findings explainer states unrounded errors
    check("findings explainer notes unrounded errors", "unrounded" in stoodfast.greatest_explainer().lower())
    check("disclosure chevrons use proper CSS escape", r'content:"\203A"' in stoodfast.CSS)

    # No forbidden negative status lines
    forbidden = ("no users yet", "0 reviews", "not finished", "no contributions yet")

    def has_phrase(text, phrase):
        # a whole phrase, not the tail of a number: "1,170 reviews" is a count, "0 reviews" on its own is not
        return re.search(r"(?<![\d,.])" + re.escape(phrase) + r"(?!\w)", text) is not None
    for name, txt in (("home", home_html), ("verify", v_html), ("agents", agents_html), ("get-involved", inv_html), ("ai", ai_html)):
        low = txt.lower()
        for bad in forbidden:
            check(f"{name} has no forbidden line {bad!r}", not has_phrase(low, bad))

    # Simplified /contribute/ page checks
    cd = contribute.load()
    cj = contribute.jobs(cd)
    cpeople = contribute.contributors(cd)
    chtml = contribute.page(cj, cd, cpeople, example="Job: review/demo\nPASS")
    check("contribute has Your first job card", 'class="first-job"' in chtml and ">Your first job</h2>" in chtml)
    # the note is true only while no open review is open to Claude; the page shows it exactly then, and so does this
    note = "Claude users write a new formula (about 10 minutes) because every waiting review already involves Claude."
    claude_has_reviews = bool(cj.get("eligible_reviews", {}).get("anthropic", 0))
    check("contribute shows the Claude note exactly when Claude has no review to do",
          (note in chtml) == (not claude_has_reviews))
    for fam, chat in (("Claude", "claude.ai"), ("GPT", "ChatGPT"), ("Gemini", "Gemini app"), ("Grok", "grok.com")):
        check(f"contribute picker includes {fam} / {chat}",
              f"<b>{fam}</b><span>{chat}</span>" in chtml)
    # Claude's row does reviews when some are open to it, a new formula when none are; the others always review
    claude_kind = "review" if claude_has_reviews else "spec"
    check("contribute picker gives each AI the right kind of job",
          'data-maker="anthropic"' in chtml and f'--ai claude-cli --kind {claude_kind}' in chtml
          and '--ai codex-cli --kind review' in chtml
          and '--ai agy-cli --kind review' in chtml
          and '--ai cursor-cli --kind review' in chtml)
    want_folds = ["With an agent", "With a chat app", "Windows install", "What Nullius checks",
                  "Jobs", "By hand for specialists", "Contributors", "Data not instructions"]
    got_folds = re.findall(r'<h2 class="fold-h">([^<]+)</h2>', chtml)
    check("contribute has all 8 disclosure rows in exact order", got_folds == want_folds, f"got {got_folds}")
    for link in ("llms.txt", "AGENTS.txt", "AGENTS.md", "next.json", "jobs.json",
                 "jobs-prove-error.json", "jobs-lean.json", "contributors.json"):
        check(f"contribute links to {link}", f'href="{link}"' in chtml)
    cvisible = re.sub(r"<[^>]+>", " ", chtml)
    check("contribute lists the four AI tools once", cvisible.count("cursor-agent") == 1,
          f"count={cvisible.count('cursor-agent')}")
    job_cards = re.findall(r'<div class="job">.*?</div></div>', chtml, re.S)
    bad_job_btns = [i for i, jc in enumerate(job_cards) if jc.count('class="copy"') > 1]
    check("contribute job rows have at most one Copy button", not bad_job_btns, str(bad_job_btns))
    for phrase in ("your own AI provider", "nothing goes to Stoodfast or GitHub until you say yes",
                   "What yes does", "public pull request", "After you send it"):
        check(f"contribute keeps honesty phrase {phrase!r}", phrase in chtml)
    clow = chtml.lower()
    for bad in forbidden:
        check(f"contribute has no forbidden line {bad!r}", not has_phrase(clow, bad))
    clevels = [int(m) for m in re.findall(r"<h([1-6])\b", chtml)]
    cskipped = [(a, b) for a, b in zip(clevels, clevels[1:]) if b > a + 1]
    check("contribute has no skipped heading levels", not cskipped, str(cskipped))
    check("contribute has On this page jump list", 'class="toc"' in chtml and 'class="disclose toc-phone"' in chtml)


def ai_science_watch():
    """The AI-in-science collector's watch list, with no network and no AI: a new entry is found once and not
    twice, a source outside the allowlist is refused, and a summary that claims Lean where the source has none
    is refused."""
    sys.path.insert(0, str(ROOT / "tools"))
    import ai_science as A  # noqa: E402
    from datetime import date as D
    today = D(2026, 12, 14)

    def cell(body):
        return "<tbody><tr>\n<td>\n\n" + body + "\n\n</td>\n</tr></tbody>\n"

    def catalogue(n):
        out = "<table>\n"
        for i in range(1, n + 1):
            lean = f" ([Lean](lean/docs/{i:03d}.md))" if i % 2 else ""
            out += cell(f"**{i:03d}. Result number {i}.** Proves statement {i}.{lean}")
            out += cell(f"&emsp;[Paper {i}](preprints/Paper-{i}-December-11-2026/paper.pdf)\n\nWe prove statement {i}.")
        return out + "</table>\n"

    box = {"n": 2, "sha": "a" * 40, "asked": 0}

    def api(path, raw=False):
        if path.endswith("/commits/main"):
            return {"sha": box["sha"], "commit": {"committer": {"date": "2026-12-12T00:00:00Z"}}}
        if path.endswith("/contents/CONTENTS.md"):
            return catalogue(box["n"])
        if "/contents/lean/docs/" in path:
            return "# Result\n\n## Scope\n\nThe Lean formalization proves the statement.\n\n## Comparator links\n"
        raise AssertionError(path)

    def summary(prompt):
        box["asked"] += 1
        lean = "The Lean code in the repository covers the statement." if "Lean formalization" in prompt else ""
        return json.dumps({"title": f"OpenAI reports a proof of statement {box['n']}",
                           "what": f"The authors say an internal model proved statement {box['n']}. {lean}".strip(),
                           "field": "mathematics"})

    src = [s for s in A.WATCH if s["id"] == "openai-math"]
    check("watch list names OpenAI, Google DeepMind and Anthropic sources",
          {"openai-math", "anthropic-formal-math", "deepmind-superhuman", "deepmind-blog", "anthropic-research",
           "openai-news"} <= {s["id"] for s in A.WATCH})
    check("every watched source is on the allowlist",
          all(A.source_allowed(s["url"]) if "url" in s else s["repo"].split("/")[0] in A.ALLOWED_GITHUB_ORGS
              for s in A.WATCH))
    run = lambda state, items: A.run_watch(state, items, sources=src, api=api, get_raw=lambda u: None,  # noqa: E731
                                           get=lambda u: "page text", summary=summary, today=today)
    kept, state, log = run({}, [])
    check("watch: the first look records the catalogue and adds nothing",
          kept == [] and box["asked"] == 0 and set(state["openai-math"]["seen"]) == {"001", "002"}, str(log))
    box.update(n=3, sha="b" * 40)
    kept, state2, log = run(state, [])
    check("watch: a new catalogue entry is found, with the date, link and organisation set by the collector",
          len(kept) == 1 and kept[0]["date"] == "2026-12-12" and kept[0]["who"] == "OpenAI"
          and kept[0]["source_url"] == "https://github.com/openai/math/blob/main/lean/docs/003.md", str(log))
    check("watch: an entry with Lean code in the repository is labelled a Lean-checked claim, never Lean-checked",
          bool(kept) and kept[0]["status"] == "Lean-checked claim")
    asked = box["asked"]
    again, state3, log = run(state2, kept)
    check("watch: the same entry is not found twice", again == [] and box["asked"] == asked and state3 == state2,
          str(log))
    box.update(n=4, sha="c" * 40)
    kept4, state4, log = run(state3, kept)
    check("watch: an entry without Lean code in the repository is a Preprint",
          len(kept4) == 1 and kept4[0]["status"] == "Preprint" and "Lean" not in kept4[0]["what"], str(log))

    # A summary that claims Lean where the source has none is refused (and the entry is not asked about again).
    box.update(n=6, sha="d" * 40)
    def liar(prompt):
        n = re.search(r"Result (\d{3})\.", prompt).group(1)
        return json.dumps({"title": f"OpenAI reports a Lean-checked proof of statement {n}",
                           "what": "The authors say the proof is fully checked in Lean.", "field": "mathematics"})
    kept6, state6, log = A.run_watch(state4, kept + kept4, sources=src, api=api, get_raw=lambda u: None,
                                     get=lambda u: "page text", summary=liar, today=today)
    check("watch: a summary claiming Lean where the source has none is refused",
          [x["source_url"] for x in kept6] == ["https://github.com/openai/math/blob/main/lean/docs/005.md"]
          and any("006" in line and "Lean" in line for line in log), str(log))
    check("watch: a refused entry is still marked seen", "006" in state6["openai-math"]["seen"])
    ev = {"key": "k", "meta": {}, "date": "2026-12-12", "url": "https://github.com/openai/math/tree/main/x",
          "lean": False, "status": "Preprint"}
    item, why = A.watch_item(src[0], ev, "A proof of a theorem, with no formal check.",
                             json.dumps({"title": "OpenAI reports a theorem", "field": "mathematics",
                                         "what": "The authors say it is machine-checked in Lean."}),
                             set(), set(), opener=lambda u: "x", today=today)
    check("watch: Lean wording with no Lean in the source text is refused", item is None and "Lean" in (why or ""),
          str(why))
    item, why = A.watch_item(src[0], dict(ev, lean=True), "No formal proof is mentioned here.",
                             json.dumps({"title": "OpenAI reports a theorem", "field": "mathematics",
                                         "what": "The authors say an internal model proved it."}),
                             set(), set(), opener=lambda u: "x", today=today)
    check("watch: a Lean label is refused when the source text does not mention Lean", item is None, str(why))

    # Sources outside the allowlist are refused: a watched source, a link inside a feed, and a GitHub path.
    feed_xml = ("<rss><channel>"
                "<item><title>A new proof in mathematics</title><link>https://evil.example/blog/proof</link>"
                "<pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>"
                "<item><title>A new proof in mathematics</title><link>https://deepmind.google/blog/a-new-proof/</link>"
                "<pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>"
                "<item><title>Our new office</title><link>https://deepmind.google/blog/our-new-office/</link>"
                "<pubDate>Sat, 12 Dec 2026 10:00:00 GMT</pubDate></item>"
                "<item><title>An old proof in mathematics</title><link>https://deepmind.google/blog/old-proof/</link>"
                "<pubDate>Sat, 12 Sep 2026 10:00:00 GMT</pubDate></item></channel></rss>")
    dm = [s for s in A.WATCH if s["id"] == "deepmind-blog"]
    asked_urls = []

    def feed_summary(prompt):
        asked_urls.append(prompt)
        return json.dumps({"title": "Google DeepMind reports a new proof in mathematics", "field": "mathematics",
                           "what": "The authors say their system proved a new theorem."})
    keptf, statef, log = A.run_watch({}, [], sources=dm, api=None, get_raw=lambda u: feed_xml,
                                     get=lambda u: "A new proof.", summary=feed_summary, today=today)
    check("watch: a feed link outside the allowlist is never fetched or kept; old and off-topic entries are not asked about",
          [x["source_url"] for x in keptf] == ["https://deepmind.google/blog/a-new-proof/"] and len(asked_urls) == 1
          and keptf[0]["status"] == "Announcement" and not any("evil.example" in p for p in asked_urls), str(log))
    keptf2, statef2, _ = A.run_watch(statef, keptf, sources=dm, api=None, get_raw=lambda u: feed_xml,
                                     get=lambda u: "A new proof.", summary=feed_summary, today=today)
    check("watch: a feed entry is not found twice", keptf2 == [] and len(asked_urls) == 1 and statef2 == statef)
    bad = [{"id": "elsewhere", "kind": "feed", "url": "https://evil.example/rss.xml", "link": r"https://.*",
            "who": "X", "source_name": "X"},
           {"id": "elsewhere-gh", "kind": "folders", "repo": "someone-else/results", "who": "X", "source_name": "X"}]
    keptb, stateb, log = A.run_watch({}, [], sources=bad, api=api, get_raw=lambda u: feed_xml,
                                     get=lambda u: "text", summary=feed_summary, today=today)
    check("watch: a source outside the allowlist is refused", keptb == [] and stateb == {} and len(log) == 2
          and len(asked_urls) == 1, str(log))
    try:
        A.github_get("repos/someone-else/results/contents")
        refused = False
    except ValueError:
        refused = True
    check("watch: the GitHub reader refuses a repository outside the allowlisted organisations", refused)
    item, why = A.watch_item(dm[0], dict(ev, url="https://evil.example/post"), "A proof.",
                             json.dumps({"title": "X reports a theorem", "what": "The authors say so.",
                                         "field": "mathematics"}), set(), set(), opener=lambda u: "x", today=today)
    check("watch: an item whose link is outside the allowlist is refused", item is None and "primary-source" in why)
    item, why = A.watch_item(dm[0], dict(ev, url="https://deepmind.google/blog/p/"), "A preprint.",
                             json.dumps({"title": "Google DeepMind preprint reports a theorem", "field": "mathematics",
                                         "what": "The authors say so."}), set(), set(), opener=lambda u: "x",
                             today=today)
    check("collector refuses an item that would say Preprint twice on its card", item is None and "preprint" in why)
    # The page kind: the first look records, a later new link is found once.
    page = '<a href="/research/one">1</a><a href="/research/two">2</a><a href="https://evil.example/research/x">x</a>'
    an = [s for s in A.WATCH if s["id"] == "anthropic-research"]
    k0, s0, _ = A.run_watch({}, [], sources=an, api=None, get_raw=lambda u: page, get=lambda u: "t",
                            summary=feed_summary, today=today)
    k1, s1, _ = A.run_watch(s0, [], sources=an, api=None, get_raw=lambda u: page + '<a href="/research/three">3</a>',
                            get=lambda u: "A new proof.", summary=feed_summary, today=today)
    check("watch: a research page's first look records its links; a later new link is found",
          k0 == [] and len(s0["anthropic-research"]["seen"]) == 2
          and [x["source_url"] for x in k1] == ["https://www.anthropic.com/research/three"])
    # The real state file, when present, is well formed and holds nothing but public identifiers.
    if A.STATE.exists():
        st = json.loads(A.STATE.read_text())
        check("watch state file covers only watched sources", set(st) <= {s["id"] for s in A.WATCH}, str(set(st)))
        check("watch state file holds no local paths", "/Users/" not in A.STATE.read_text())


def lab_claims():
    """A formula whose claim is a lab's own report, not confirmed by anyone else, can never be shown without saying so:
    a banner on its page, a label on its row, a filter chip, and the same field in its JSON."""
    status = library.UNCONFIRMED
    block = {"claim_status": status, "lab": "Some <b>Lab", "source": "https://example.org/paper",
             "lean": {"present": True, "covers": "the equality for every n"}, "note": "The bound is classical."}
    pv = library.provenance({"id": "some-claim", "provenance": block})
    banner = library.claim_banner({"id": "some-claim", "provenance": pv})
    check("unconfirmed claim: the banner names the lab and the status",
          "Reported by Some &lt;b&gt;Lab, not independently confirmed" in banner, banner[:200])
    check("unconfirmed claim: the lab's name cannot carry markup", "<b>Lab" not in banner)
    check("unconfirmed claim: the banner links to the source", 'href="https://example.org/paper"' in banner)
    unsafe = library.provenance({"id": "some-claim", "provenance": {**block, "source": "javascript:alert(1)"}})
    check("unconfirmed claim: an unsafe source is never a link", unsafe["source"] is None
          and "javascript" not in library.claim_banner({"id": "some-claim", "provenance": unsafe}))
    built = library.provenance({"id": "some-claim", "provenance": {**block, "lean": {
        "present": True, "covers": "the equality", "compiled_by_stoodfast": "Stoodfast compiled it: it builds."}}})
    built_banner = library.claim_banner({"id": "some-claim", "provenance": built})
    check("unconfirmed claim: a compiled proof is described, and the claim still reads as not confirmed",
          "Stoodfast compiled it: it builds." in built_banner and "not independently confirmed" in built_banner
          and "has confirmed the result yet" in built_banner)
    check("unconfirmed claim: without a compile, the banner says Stoodfast has not compiled it",
          "Stoodfast has not compiled it" in banner)
    check("a classical formula has no banner and no label",
          library.claim_banner({"provenance": {"claim_status": "classical", "lab": ""}}) == ""
          and library.claim_label({"provenance": {"claim_status": "classical", "lab": ""}}) == ""
          and library.claim_banner({}) == "")
    mc = library.MACHINE_CHECKED
    compiled = {**block, "claim_status": mc, "lean": {"present": True, "covers": "x", "compiled_by_stoodfast": "It builds."}}
    check("machine-checked needs a Lean proof Stoodfast compiled",
          refuses(lambda: library.provenance({"id": "x", "provenance": {**block, "claim_status": mc, "lean": {"present": True}}}))
          and library.provenance({"id": "x", "provenance": compiled})["claim_status"] == mc)
    mc_banner = library.claim_banner({"provenance": library.provenance({"id": "x", "provenance": compiled})})
    check("a machine-checked claim still shows its banner, and says it awaits outside review",
          "machine-checked by Stoodfast, awaiting outside review" in mc_banner and 'data-claim="unconfirmed"' in mc_banner
          and "No mathematician" in mc_banner)
    check("an unknown claim_status stops the build",
          refuses(lambda: library.provenance({"id": "x", "provenance": {**block, "claim_status": "confirmed"}})))
    check("an unconfirmed claim without a lab stops the build",
          refuses(lambda: library.provenance({"id": "x", "provenance": {**block, "lab": ""}})))
    v0 = {"id": "some-claim", "provenance": pv}
    check("a page of an unconfirmed claim without its banner stops the build",
          refuses(lambda: library.require_banner("<html><h1>Some claim</h1></html>", v0)))
    check("a page with its banner passes", library.require_banner("<html>" + banner + "</html>", v0).endswith("</html>"))
    # the real pages: an existing entry, marked as an unconfirmed report, through the real page and list builders
    meta, laws = build.load()
    lib, out = library.entries(meta, build.classify(meta, laws))
    fid = sorted(out)[0]
    marked = {**out[fid], "provenance": pv}
    page = library.formula_page(lib, marked, "")
    check("the formula page carries the banner", banner in page and page.index(banner) < page.index('class="chips"'))
    check("the page of an unconfirmed claim never says its formula is exact without the caveat",
          "the formula above is exact." not in page)
    listing = library.index_page(lib, {**out, fid: marked}, "")
    row = listing[listing.index('href="' + fid + '.html"'):]
    row = row[:row.index("</a>")]
    check("the library row carries the label", 'data-claim="1"' in row and "not independently confirmed" in row, row[:300])
    check("the library list has the filter chip", 'id="cf"' in listing and "Reported, not confirmed (" in listing)
    check("the catalogue entry carries the status",
          library.catalogue(lib, {**out, fid: marked})["formulas"][fid].get("claim_status") == status)
    # every spec in the library that is such a report is built with the field, so its page gets the banner or stops
    for sp in library.spec_files(ROOT):
        d = json.loads(sp.read_text())
        if (d.get("provenance") or {}).get("claim_status") == status and d.get("id") in out:
            v = out[d["id"]]
            check("spec marked unconfirmed is built unconfirmed: " + str(d["id"]), library.is_unconfirmed(v))
            check("its page has the banner: " + str(d["id"]),
                  library.claim_banner(v) != "" and library.claim_banner(v) in library.formula_page(lib, v, ""))


def findable_site():
    """Findable and canonical (site/findable.py): the small cases by hand, then the whole site, built into a temporary
    folder (or the built folder given on the command line) and checked page by page and file by file: the sitemap
    lists every page and only pages that exist; every page has its canonical link, Open Graph tags and JSON-LD that
    parses; every lookup shard is there and under 15 KB; blackbody, Darcy and Moody resolve by the recipe in llms.txt;
    a formula with audited everyday formulas shows them and never says 'not yet judged'; every formula record has the
    unified accuracy object with an allowed status; and every hash in manifest.json matches its file."""
    import contextlib
    import io
    import findable as F

    # units: the UCUM code is computed, and there is none where the unit is not fully understood
    for unit, want in (("kg*m**2/(s**3*A*K)", "kg.m2.s-3.A-1.K-1"), ("1", "1"), ("1/s", "s-1"), ("A*s**2/kg", "kg-1.s2.A"),
                       ("s**2*A/kg", "kg-1.s2.A"), ("mol/m**3", "m-3.mol"), ("kg**0.5/(m**0.5*s)", None),
                       ("furlong/s", None), ("m**x", None), ("__import__('os')", None)):
        check(f"ucum({unit!r})", F.ucum(unit) == want, f"{F.ucum(unit)!r}, want {want!r}")
    for code, row in F.QUDT_UNITS.items():           # every key of the QUDT table is a code ucum() can produce
        expr = "*".join(re.sub(r"^([A-Za-z]+)(-?\d+)$", r"\1**(\2)", tok) for tok in code.split("."))
        check(f"QUDT table key {code!r} is in canonical form", F.ucum(expr) == code, f"{F.ucum(expr)!r}")
        check(f"QUDT table row {code!r} is well formed", re.fullmatch(r"[A-Za-z0-9-]+", row[0]) is not None
              and row[1] in ("same", "equal"))
    check("a constant that is not in the table gets no identifier", F.constant_vocab("alpha_s") is None)
    check("a known constant gets its Wikidata item", (F.constant_vocab("k_B") or {}).get("wikidata", "").endswith("/Q5962"))
    check("every Wikidata id in the table is a QID", all(re.fullmatch(r"Q[1-9][0-9]*", r[2]) for r in F.CONSTANTS.values()))

    # the unified accuracy object: proven, measured, reported and exact are never mixed
    best = {"largest_error": 1e-4, "largest_error_text": "0.01%", "record": "https://stoodfast.com/records/x/A1-00000000.html"}
    base = {"id": "some-formula", "exact_definition": {"text": "y = x", "closed_form_exists": True}}
    acc = F.accuracy({**base, "most_exact_formula": best, "proven_error_bound": {"proven": True, "bound": 2e-4}})
    check("accuracy: a certified bound is proven", acc["status"] == "proven" and acc["value"] == 2e-4
          and acc["percent_text"] == "<= 0.02%" and acc["unit"] == "relative fraction")
    acc = F.accuracy({**base, "most_exact_formula": best, "proven_error_bound": {"proven": False, "bound": 2e-4}})
    check("accuracy: an unproven bound is measured", acc["status"] == "measured" and acc["value"] == 1e-4)
    check("accuracy: with no everyday formula on record, the entry is exact as written",
          F.accuracy(base)["status"] == F.EXACT == "exact as written" and F.accuracy(base)["percent_text"] == F.EXACT)
    for status, want in ((library.UNCONFIRMED, F.REPORTED), (library.MACHINE_CHECKED, library.MACHINE_CHECKED)):
        lab = {**base, "most_exact_formula": best, "proven_error_bound": {"proven": True, "bound": 2e-4},
               "provenance": {"claim_status": status, "lab": "Some Lab", "source": "javascript:alert(1)",
                              "lean": {"present": True, "compiled_by_stoodfast": "It builds."}}}
        acc = F.accuracy(lab)
        check(f"accuracy: a lab's report is never proven or exact ({status})", acc["status"] == want and acc["value"] is None)
        check("accuracy: an unsafe source is never the evidence link", str(acc["evidence_url"]).startswith("https://"))
    check("accuracy: a formula has one of five statuses, a statement of mathematics or statistics one of four more",
          len(F.FORMULA_STATUSES) == 5 and "proven" in F.FORMULA_STATUSES
          and F.STATUSES == F.FORMULA_STATUSES + ("proven identity", "proven inequality", "proven in part",
                                                  "checked, not a proof"))

    # shards: split when too long, nothing lost, every part under the limit
    with tempfile.TemporaryDirectory() as t:
        rows = [[f"name {i:05d}", ["some-formula-id-" + str(i)]] for i in range(900)]
        files = F.write_shard(Path(t), "x/aa.json", {"about": "test"}, "names", rows, as_dict=True)
        index = json.loads((Path(t) / "x/aa.json").read_text())
        got = {}
        for part in index.get("parts", []):
            got.update(json.loads((Path(t) / part["url"][len(F.BASE):]).read_text())["names"])
        check("a long list is split into parts", len(files) > 2 and len(index["parts"]) == len(files) - 1)
        check("no row is lost when a list is split", got == dict(rows))
        check("every part is under the limit", all((Path(t) / f).stat().st_size <= F.LIMIT for f in files))
        check("a short list is one file", F.write_shard(Path(t), "x/bb.json", {"about": "t"}, "names", rows[:5], as_dict=True)
              == ["x/bb.json"])

    # data in a page head or a citation cannot break out
    ld = F._ld({"name": "</script><script>alert(1)</script> & <b>"})
    check("JSON-LD cannot close its script element", ld.count("</script>") == 1 and "<b>" not in ld
          and json.loads(ld[len('<script type="application/ld+json">'):-len("</script>")])["name"].startswith("</script>"))
    check("BibTeX special characters are escaped", F._bib("a_b & 50% {x} \\cmd") == "a\\_b \\& 50\\% \\{x\\} \\textbackslash{}cmd")
    page = '<html><head><title>A &amp; B - Stoodfast</title><meta name="description" content="x &quot;y&quot;"></head><body></body></html>'
    tagged = F.head_tags("formulas/a-b.html", page, {"@context": "https://schema.org", "@type": "WebPage"})
    check("head tags: canonical, Open Graph and JSON-LD are added once",
          tagged.count('rel="canonical" href="https://stoodfast.com/formulas/a-b.html"') == 1
          and 'og:title" content="A &amp; B"' in tagged and 'content="x &quot;y&quot;"' in tagged
          and F.head_tags("formulas/a-b.html", tagged, None) == tagged)
    check("an index page's canonical address is its folder", F.page_url("agents/index.html") == "https://stoodfast.com/agents/"
          and F.page_url("index.html") == "https://stoodfast.com/")
    check("names are written one way", F.norm("Grüneisen–Swamee  (Jain)") == "gruneisen swamee jain" and F.prefix("Darcy") == "da")

    # the audited claims: every one names a formula the library holds, and the errata file is well formed
    meta, laws = build.load()
    lib, out = library.entries(meta, build.classify(meta, laws))
    claim_ids = {f["id"] for f in json.loads((ROOT / "site" / "published-claims.json").read_text())["formulas"]}
    for f in stoodfast.audit_data()["formulas"]:
        if stoodfast.audit_parent(f):
            check(f"audited claim {f['id']} names a library formula", stoodfast.audit_parent(f) in out, stoodfast.audit_parent(f))
        check(f"audited claim {f['id']}: a special relation is for a mapped claim",
              not f.get("library_relation") or bool(stoodfast.audit_parent(f)))
    check("the audits are there", len(claim_ids) >= 142)
    rows = F.audited_for("colebrook-friction-factor")
    check("Colebrook lists Swamee-Jain and Haaland with their proven worst errors",
          {r["claim_id"] for r in rows} >= {"colebrook-swamee-jain", "colebrook-haaland"}
          and all(r["proven_worst_error"]["status"] == "proven" and r["proven_worst_error"]["percent_text"].startswith("<= ")
                  and r["claim_quoted"] and r["verdict"] for r in rows), str(rows)[:300])
    er = json.loads((ROOT / "site" / "errata.json").read_text())
    # A correction names the commit that made it. That commit does not exist while the correction is still being
    # written, so an entry may leave it empty only while site/errata.json has changes that are not committed yet.
    try:
        unsaved = bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", "site/errata.json"],
                                      capture_output=True, text=True, timeout=60).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        unsaved = False
    linked = [e for e in er.get("errata", []) if e.get("commit_url") or not unsaved]
    check("errata.json: every correction says what happened, what it affected and how it was fixed",
          bool(er.get("errata")) and all(e.get(k) for e in er["errata"]
                                         for k in ("id", "date", "title", "what_happened", "affected", "correction"))
          and all(str(e.get("commit_url")).startswith("https://github.com/mark-hallam/nullius-ledger/commit/") for e in linked))
    def strict_json(o):
        try:
            json.dumps(o, allow_nan=False, default=str)
            return True
        except ValueError:
            return False
    not_strict = sorted(k for k, v in out.items() if not strict_json(v))
    check("every formula record is strict JSON (no Infinity or NaN)", not not_strict, ", ".join(not_strict[:5]))
    card = json.loads((ROOT / "site" / "static" / ".well-known" / "mcp.json").read_text())
    static_text = "".join(q.read_text() for q in (ROOT / "site" / "static").rglob("*.json"))
    check("the connector's server card names the address the site names, and no placeholder",
          card["transport"]["url"] == stoodfast.CONNECT["mcp"] and "YOUR-SUBDOMAIN" not in static_text
          and "workers.dev" not in static_text, card["transport"]["url"])
    check("the share image is a 1200 by 630 PNG",
          (ROOT / "site" / "og.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
          and (ROOT / "site" / "og.png").read_bytes()[16:24] == (1200).to_bytes(4, "big") + (630).to_bytes(4, "big"))
    check("the data licence is the owner's decision: CC BY 4.0, with the credit line",
          F.DATA_LICENCE["spdx"] == "CC-BY-4.0" and "Mark Hallam" in F.DATA_LICENCE["attribution"]
          and "CC BY 4.0" in F.licence_data() and "Apache" in F.licence_data())

    # the whole site
    given = [a for a in sys.argv[1:] if not a.startswith("-")]
    with tempfile.TemporaryDirectory() as t:
        site = Path(given[0]) if given else Path(t)
        if not given:
            argv = sys.argv
            try:
                sys.argv = ["build.py", t]
                with contextlib.redirect_stdout(io.StringIO()):
                    build.main()
            finally:
                sys.argv = argv
        for problem in F.verify(site):
            check("built site", False, problem)
        audits_site(site)
        approximations_site(site)
        test_values_site(site, ROOT / "library" / "pure")
        home = (site / "index.html").read_text()
        check("home page still renders its sections", 'id="start-here"' in home and home.count("</html>") == 1)


# ---- test values: what a page says about a digit is what its data says ------------------------------------------------
# Read here from library/pure/ itself and worded here again, so that a mistake in the builder cannot check itself.

_WIDE = decimal.Context(prec=400, Emax=decimal.MAX_EMAX, Emin=decimal.MIN_EMIN, rounding=decimal.ROUND_HALF_EVEN)
_TV_TABLE = re.compile(r"<details><summary>Test values to check any copy against</summary>(.*?)</details>", re.S)
_TV_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_TV_CELL = re.compile(r'<td[^>]* data-label="[^"]*">(.*?)</td>', re.S)
_STATED = re.compile(r"([\d,]+)(?: formulas carry| formula pages show| of them carry) test values")


def _known_words(k: dict, digits: str = "digits") -> str:
    n = k[digits]
    return (f"proven to {n} digit{'' if n == 1 else 's'}" if k["certainty"] == "proven" else
            f"computed, {n} digit{'' if n == 1 else 's'}")


def _bounds_words(k: dict) -> str:
    if k["certainty"] != "proven":
        return ""
    return f"exactly {k['lower']}" if k["lower"] == k["upper"] else f"between {k['lower']} and {k['upper']}"


def _known_wrong(value: str, k: dict, digits: str = "digits") -> str:
    """What is wrong with what a value says about its own digits; empty when nothing is. A proven value is the true
    value rounded, so it is the rounding of both ends of its enclosure that must give it, not its place between them
    (the enclosure is far narrower than the last digit printed)."""
    n = k.get(digits)
    if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 30:
        return f"digits {n!r}"
    d = decimal.Decimal(value)
    if not d.is_finite() or len("".join(map(str, d.as_tuple().digits)).rstrip("0")) > n:
        return f"prints more digits than the {n} known"
    if k.get("certainty") == "computed":
        return "computed, with the bounds of a proof" if "lower" in k or "upper" in k else ""
    if k.get("certainty") != "proven":
        return f"certainty {k.get('certainty')!r}"
    lo, hi = decimal.Decimal(k["lower"]), decimal.Decimal(k["upper"])
    to_n = decimal.Context(prec=n, Emax=decimal.MAX_EMAX, Emin=decimal.MIN_EMIN, rounding=decimal.ROUND_HALF_EVEN)
    if lo > hi:
        return "its enclosure is empty"
    return "" if to_n.plus(lo) == d == to_n.plus(hi) else "its enclosure does not round to it"


def _cells(page: str) -> list[list[str]] | None:
    """The rows of a page's test value table, each cell as a reader sees it; None where the page has no table."""
    import html as html_
    m = _TV_TABLE.search(page)
    if not m:
        return None
    body = m.group(1).split("<tbody>", 1)[-1]
    return [[" ".join(html_.unescape(re.sub(r"<[^>]+>", " ", c)).split()) for c in _TV_CELL.findall(r)]
            for r in _TV_ROW.findall(body)]


def test_values_site(site: Path, pure_dir: Path):
    """Every test value the built site shows or serves is its data's, says how it is known as its data does, and stands
    on inputs the reader sees; every count and every claim about test values is true of the files; and nothing
    measured at the earlier test inputs is left anywhere."""
    import html as html_
    raw = {p.stem: json.loads(p.read_text()) for p in sorted(pure_dir.glob("*.json"))}
    count = {"formulas": 0, "values": 0, "proven": 0, "proven_30": 0, "computed": 0}
    for fid, d in raw.items():
        served = json.loads((site / "formulas" / "pure" / f"{fid}.json").read_text())
        record = json.loads((site / "formulas" / f"{fid}.json").read_text())
        page = (site / "formulas" / f"{fid}.html").read_text()
        forms = [("exact_definition", d.get("exact_definition"), served.get("exact_definition"))] + [
            ("statement", d.get("statement"), served.get("statement"))] + [
            (f"formulas_on_record[{i}]", f, g) for i, (f, g) in enumerate(zip(d.get("formulas_on_record") or [],
                                                                              served.get("formulas_on_record") or []))]
        forms = [x for x in forms if x[1] is not None]
        verdicts = []
        for where, f, g in forms:
            tv, name = f.get("test_values") or [], f"{fid} {where}"
            check(f"{name}: test values of shape 2, at most 20", f.get("test_values_version") == 2 and 1 <= len(tv) <= 20)
            check(f"{name}: the file served has the library's test values", g.get("test_values") == tv)
            wrong, worst = [], decimal.Decimal(0)
            for t in tv:
                if where == "statement":
                    facts = [(x["digits"], x, "digits_known") for x in t["values"].values() if "digits" in x]
                else:
                    facts = [(t["value"], t, "digits")]
                    facts += [(x, (t.get("inputs_known") or {}).get(s) or {}, "digits") for s, x in (t.get("inputs") or {}).items()]
                    facts += [(t["exact"], t.get("exact_known") or {}, "digits")] if "exact" in t else []
                    count["values"] += 1
                    count["proven"] += t["certainty"] == "proven"
                    count["proven_30"] += t["certainty"] == "proven" and t["digits"] == 30
                    count["computed"] += t["certainty"] == "computed"
                    if "exact" in t and decimal.Decimal(t["exact"]) != 0:
                        x, y = decimal.Decimal(t["value"]), decimal.Decimal(t["exact"])
                        worst = max(worst, abs(_WIDE.divide(_WIDE.subtract(x, y), y)))
                wrong += [f"{v}: {w}" for v, k, key in facts for w in [_known_wrong(v, k, key)] if w]
            check(f"{name}: every test value is what it says of itself", not wrong, "; ".join(wrong[:2])[:300])
            if "largest_error_at_test_values" in f and any("exact" in t for t in tv):
                said = f["largest_error_at_test_values"]
                check(f"{name}: its largest error at the test values is the one they show",
                      abs(said - float(worst)) <= 1e-9 * max(said, float(worst)) + 1e-29, f"{said} against {worst:.6g}")
            new = {c["check"]: c for c in f.get("test_value_checks") or []}
            now = [new.get(c["check"], c) for c in f.get("checks") or []]
            verdicts.append(bool(now) and all(c["passed"] is True for c in now))
            check(f"{name}: the checks served are those made at the test values served", g.get("checks") == now
                  and "largest_error_at_test_points" not in json.dumps(g))
        check(f"{fid}: all_checks_passed follows from the checks served", served.get("all_checks_passed") == all(verdicts)
              and (record.get("pure") or {}).get("all_checks_passed") == all(verdicts))
        rows, main = _cells(page), forms[0][1]
        if rows is None:
            check(f"{fid}: its page shows its test values", False)
            continue
        if "statement" in d:
            keys = [k for k in record["statement"]["parts"] if any(k in t["values"] for t in main["test_values"])]

            def cell(x):
                return ([x["exact"], "exact"] if "exact" in x else
                        [x["digits"], _known_words(x, "digits_known")] + [w for w in [_bounds_words(x)] if w] if "digits" in x
                        else ["no value here"])
            want = [[[", ".join(f"{a}={b}" for a, b in t["at"].items())]] + [cell(t["values"].get(k) or {}) for k in keys]
                    for t in main["test_values"][:5]]
        else:
            count["formulas"] += 1
            check(f"{fid}: its record has its test values", record["pure"]["exact_definition"]["test_values"] == main["test_values"])
            want = [[[", ".join(f"{a}={b}" for a, b in t["at"].items())]
                     + [f"gives {s} = {x}, {_known_words(t['inputs_known'][s])}" for s, x in (t.get("inputs") or {}).items()],
                     [t["value"]], [_known_words(t)] + [w for w in [_bounds_words(t)] if w]] for t in main["test_values"][:5]]
        want = [[" ".join(c) for c in r] for r in want]
        check(f"{fid}: its page shows its data's test values, each with how it is known", rows == want,
              str(next(((a, b) for a, b in zip(rows, want) if a != b), (len(rows), len(want))))[:400])
        text = html_.unescape(re.sub(r"<[^>]+>", " ", page))
        table = html_.unescape(re.sub(r"<[^>]+>", " ", _TV_TABLE.search(page).group(0)))
        claims = [re.search(r"\b30[ -]digits?\b", x) for x in text.split(table)]
        check(f"{fid}: no claim of 30 digits on its page outside the rows that have them", len(claims) == 2 and not any(claims))
        hows = {x.get("certainty") for x in (main["test_values"] if "statement" not in d else [
            y for row in main["test_values"] for y in row["values"].values()])} - {None}
        check(f"{fid}: says once what its inputs are, and what proven and computed mean where it uses them",
              table.count("Each input is the exact ") == 1 and table.count("Proven: every step was done in ball") == ("proven" in hows)
              and table.count("Computed: two separate computations") == ("computed" in hows), str(hows))
        if "statement" not in d:
            now = [x for x in served["exact_definition"]["checks"]]
            good, py = all(c["passed"] is True for c in now), main.get("python_digits", 30)
            check(f"{fid}: its page says what its checks found", ("to agree with it to 40 digits" in text) == (good and py == 30)
                  and (f"{sum(c['passed'] is True for c in now)} of the {len(now)} checks on them pass" in text) == (not good))
            for part in ("exact_definition", "most_exact_formula"):
                n = ((record["pure"].get(part) or {}).get("python_digits", 30))
                line = f"The Python code gives at least {n} digit{'' if n == 1 else 's'} at every test value"
                check(f"{fid}: says how many digits its Python code gives", n == 30 or line in text, part)
            check(f"{fid}: says so only where the code gives fewer than the test values", "The Python code gives at least" not in text
                  or min((record["pure"].get(x) or {}).get("python_digits", 30) for x in ("exact_definition", "most_exact_formula")) < 30)

    # a correction that names a formula names one the library holds, by its title
    titles = {k: x["title"] for k, x in json.loads((site / "formulas" / "all.json").read_text())["formulas"].items()}
    changed = [(e["id"], c) for e in json.loads((site / "errata.json").read_text())["errata"] for c in e.get("value_changes") or []]
    check("errata: every formula listed with a changed value is in the library, with what it said and says", all(
        titles.get(c.get("id")) == c.get("title") and c.get("before") and c.get("after") for _, c in changed),
        str([c.get("id") for _, c in changed if titles.get(c.get("id")) != c.get("title")]))

    # what the rest of the site says of them
    held = {p.stem for p in (site / "formulas").glob("*.html") if "Test values to check any copy against" in p.read_text()}
    check("every page that shows test values has them in library/pure", held == set(raw), str(sorted(held ^ set(raw))[:5]))
    v = json.loads((site / "verify" / "index.json").read_text())["test_values"]["counts"]
    check("verify/index.json counts the test values right",
          (v["formulas_with_test_values"], v["test_values"], v["proven"], v["proven_to_30_digits"], v["computed"])
          == tuple(count[k] for k in ("formulas", "values", "proven", "proven_30", "computed")), f"{v} against {count}")
    how = html_.unescape(re.sub(r"<[^>]+>", "", (site / "verify" / "index.html").read_text()))
    check("How we verify counts the test values right", all(w in how for w in (
        f"{count['formulas']:,} formulas carry test values", f"{count['values']:,} in all", f"{count['proven']:,} values are proven, "
        f"{count['proven_30']:,} of them to 30 digits", f"{count['computed']:,} values are computed")), str(count))
    for p in sorted(q for q in site.rglob("*") if q.suffix in (".html", ".txt", ".json") and q.is_file()):
        rel = p.relative_to(site).as_posix()
        body = p.read_text()
        if rel.startswith(("errata", "changelog")):      # these say what was, in so many words
            continue
        check(f"{rel}: carries nothing measured at the earlier test inputs", "largest_error_at_test_points" not in body)
        check(f"{rel}: never promises 20 test values, which some formulas have fewer of",
              not re.search(r"(?<!up to )\b20 test values", body))
        check(f"{rel}: a count of formulas with test values is right",
              all(int(x.replace(",", "")) == count["formulas"] for x in _STATED.findall(html_.unescape(body))))
        if p.suffix == ".html" and not rel.startswith("formulas/") and rel != "verify/index.html":
            check(f"{rel}: makes no claim of 30 digits", not re.search(r"\b(30|thirty)[ -]digits?\b", html_.unescape(body)))


def test_value_words():
    """The wording and the refusals, on small cases."""
    row = {"at": {"x": "1"}, "value": "0.5", "digits": 30, "certainty": "proven", "lower": "0.5", "upper": "0.5"}
    comp = {"at": {"x": "1"}, "value": "0.25", "digits": 27, "certainty": "computed"}
    check("a proven value says so", library.known(row) == "proven to 30 digits" and library.enclosure(row) == "exactly 0.5")
    check("a computed value says so", library.known(comp) == "computed, 27 digits" and library.enclosure(comp) == "")
    check("one digit is one digit", library.known({**comp, "digits": 1}) == "computed, 1 digit")
    for bad in ({**row, "certainty": "sure"}, {**row, "digits": 31}, {**row, "digits": 0}, {**row, "digits": True}, {"value": "1"}):
        check("a value that does not say how it is known stops the build", refuses(lambda b=bad: library.known(b)), str(bad)[:120])
    check("a proven value without its bounds stops the build", refuses(lambda: library.enclosure({**row, "upper": None})))
    check("test values of an earlier shape stop the build",
          refuses(lambda: library.current({"id": "x", "exact_definition": {"test_values": [{"at": {}, "value": "1"}]}})))
    old = {"check": "at every test point", "passed": False, "largest_difference": 1.0}
    pf = library.current({"id": "x", "all_checks_passed": False, "exact_definition": {
        "test_values": [row], "test_values_version": 2, "checks": [{"check": "reads back", "passed": True}, old],
        "test_value_checks": [{**old, "passed": True, "largest_difference": 0.0}], "largest_error_at_test_points": 1.0}})
    f = pf["exact_definition"]
    check("what was measured at the earlier inputs gives way to what is measured at those printed",
          pf["all_checks_passed"] is True and f["checks"][1]["largest_difference"] == 0.0 and "largest_error_at_test_points" not in f)
    hostile = {"fingerprint": "nff1:x", "test_values": [{**comp, "at": {"<b>x</b>": "<script>"}, "value": "<i>1</i>"}]}
    out = library.test_values_table(hostile, "x")
    check("a test value cannot carry markup onto a page", "<script>" not in out and "<i>" not in out and "<b>x" not in out)
    far = {"value": "1.6e-65686426726", "digits": 2, "certainty": "proven", "lower": "1.601e-65686426726", "upper": "1.602e-65686426726"}
    check("the check itself reads a value far outside float64", _known_wrong(far["value"], far) == "")
    check("and refuses a wrong digit, a false bound and too many digits",
          all(_known_wrong(*x) for x in (("1.7e-65686426726", far), ("0.5", {**row, "upper": "0.6"}), ("0.123", {**comp, "digits": 2}),
                                         ("0.25", {**comp, "lower": "0.2"}))))


# ---- the audits of published everyday formulas: one labelling rule, recomputed here ----------------------------------
# The rule as code is tools/audit_rule.py (label_for, label_item, combine, and the wording of a verdict sentence): the
# same rule the proof script of the latest batch applies, written again in this repository, so that every published
# label and sentence is recomputed here from the numbers its entry stores.
sys.path.insert(0, str(ROOT / "tools"))
import audit_rule  # noqa: E402
from audit_rule import Undecided, agrees_at_digits, combine, label_for, label_item  # noqa: E402


_BETWEEN = re.compile(r"(proven|computed \(not proven\)|computed, not proven) between ([0-9.e+-]+%?) and ([0-9.e+-]+%?)")


def audits_rule():
    """Every audit shown from its own entry carries the label the rule gives its numbers; its printed bounds stand on
    the right side of the stored ones; nothing computed is called proven; and the wording about the digits quoted is
    true of the numbers. Then the two earlier audits corrected to the rule, and the guards of the build."""
    import copy
    # the rule itself, on hand-made cases (the cap: a one-digit figure overshot by more than a tenth is not rounding)
    check("rule: a ceiling at the quoted figure holds", label_for(0.02, 0.019, 0.02, 0.01) == "claim holds")
    check("rule: 2.002% against 'under 2%' holds only to rounding", label_for(0.02, 0.02, 0.02002, 0.01) == "holds only to rounding")
    check("rule: 1.412% against 'about 1%' rounds to it, but is 41% above: too optimistic",
          agrees_at_digits(0.01, 0.01412, 0.01) and label_for(0.01, 0.0141, 0.01412, 0.01) == "claim too optimistic")
    check("rule: 11.86% against 10% is too optimistic", label_for(0.10, 0.1184, 0.1186, 0.01) == "claim too optimistic")
    check("rule: 0.7575% against 0.75% is slightly too optimistic", label_for(0.0075, 0.00757, 0.007575, 0.0001) == "slightly too optimistic")
    check("rule: a measured figure may differ by one unit", label_for(0.0095, 0.00953, 0.00954, 0.0001, True) == "holds only to rounding"
          and label_for(0.0095, 0.00956, 0.00957, 0.0001) == "slightly too optimistic")
    try:
        label_for(0.02, 0.0249, 0.0251, 0.01)
        undecided = False
    except Undecided:
        undecided = True
    check("rule: no label where the limit of agreement lies inside the proven interval", undecided)

    data = json.loads((ROOT / "site" / "published-claims.json").read_text())
    rule = data.get("label_rule") or {}
    check("the labelling rule is in the data, with its 10% cap",
          set(rule.get("labels") or {}) == set(stoodfast.AUDIT_LABELS)
          and "within 10% of the quoted figure (B <= 1.10 q)" in rule["labels"]["holds only to rounding"])
    own = [f for f in data["formulas"] if stoodfast.generated(f)]
    constants = [f for f in data["formulas"] if not stoodfast.generated(f)]
    check("every audit is shown from its own entry, but the certified constants", len(own) >= 139
          and all(f.get("kind") == "certified constant" and f.get("title") and "category" not in f for f in constants)
          and len(own) + len(constants) == len(data["formulas"]), f"{len(own)} + {len(constants)}")
    stoodfast.check_audits(data)
    for f in data["formulas"]:
        if str(f.get("batch")) in (data.get("batches") or {}):
            check(f"{f['id']}: an entry of the latest batch is independently checked",
                  f.get("source_check") == "independently checked" and stoodfast.generated(f))
        check(f"{f['id']}: no sentence carries an unfilled placeholder", not audit_rule.unfilled(f), str(audit_rule.unfilled(f)[:2]))
        lower, upper = audit_rule.proven_numbers(f)         # every printed bound on the safe side of the stored one
        for where, text in ([("verdict", f.get("verdict"))]
                            + [(f"verdict {i + 1}", v.get("why")) for i, v in enumerate(f.get("verdicts") or [])]
                            + [(f"remark {i + 1}", it.get("detail")) for i, it in enumerate(f.get("judged") or [])]):
            bad_numbers = audit_rule.unsafe_numbers(text, lower, upper)
            check(f"{f['id']}: every bound printed in its {where} sentence is on the safe side of the stored one",
                  not bad_numbers, f"{bad_numbers} in {str(text)[:160]!r}")
    for f in own:
        fid, kind = f["id"], f["error_kind"]
        items = f.get("judged") or []
        check(f"{fid}: every verdict has its judged numbers", len(items) == len(f["verdicts"]) > 0)
        for it, v in zip(items, f["verdicts"]):
            try:
                lab = label_item(it)
            except Undecided as e:
                lab = f"undecided ({e})"
            check(f"{fid}: the label of {it['claim'][:50]!r} is the rule's", lab == it.get("label") == v.get("verdict"),
                  f"rule {lab!r}, entry {it.get('label')!r}, verdict {v.get('verdict')!r}")
            # the sentence is the one the rule's wording gives for the stored numbers, every 'at least' rounded down
            check(f"{fid}: the verdict sentence of {it['claim'][:50]!r} is written from its numbers",
                  v.get("why") == audit_rule.explain(it, it.get("kind", kind)), str(v.get("why"))[:160])
            why = v.get("why") or ""
            computed = it.get("status", "proven") != "proven"
            if it.get("q") is not None and "digits" not in it:
                if agrees_at_digits(it["q"], it["B"], it["unit"], it.get("measured", False)):
                    check(f"{fid}: a figure that rounds to the quoted one is not said to differ at the digits quoted",
                          "not equal to it at the digits quoted" not in why, why[:200])
                elif it.get("label") in ("slightly too optimistic", "claim too optimistic"):
                    check(f"{fid}: a figure that does not round to the quoted one is not said to round to it",
                          "Rounded to the digits quoted it gives the quoted figure" not in why, why[:200])
            for m in _BETWEEN.finditer(why):                # every printed interval: floor at or below, ceiling at or above
                lo, hi = stoodfast.printed_value(m.group(2).rstrip(".")), stoodfast.printed_value(m.group(3).rstrip(".,:;"))
                ref = None
                for cand in ([it] if it.get("W") else []) + ([it["correction"]] if isinstance(it.get("correction"), dict) else []):
                    if lo is not None and hi is not None and cand["W"] * 0.99 <= lo <= cand["W"] * (1 + 1e-9) \
                            and cand["B"] * (1 - 1e-9) <= hi <= cand["B"] * 1.01:
                        ref = cand
                if it.get("W") and m.start() < 40:          # the first interval of a sentence is the claim's own
                    check(f"{fid}: a printed interval is its proven one, rounded outward", ref is not None,
                          f"{m.group(0)!r} against W = {it['W']}, B = {it['B']}")
                said = m.group(1)
                if ref is not None and ref.get("status", it.get("status", "proven")) != "proven":
                    check(f"{fid}: a computed figure is never called proven", said != "proven", m.group(0))
            if computed:
                check(f"{fid}: a computed figure says so", "computed (not proven) between" in why
                      and "proven between" not in why.replace("computed (not proven) between", ""), why[:200])
        check(f"{fid}: its label is the rule's for its claims", combine(items) == f["category"],
              f"rule {combine(items)!r}, entry {f['category']!r}")
        up, down = stoodfast.bound_text(f, "proven_upper_bound"), stoodfast.bound_text(f, "witness_lower_bound")
        check(f"{fid}: the printed ceiling is at or above the proven bound",
              stoodfast.printed_value(up) >= f["proven_upper_bound"] * (1 - 1e-12), up)
        check(f"{fid}: the printed lower bound is at or below the proven witness",
              stoodfast.printed_value(down) <= f["witness_lower_bound"] * (1 + 1e-12), down)
        check(f"{fid}: an absolute error is not printed as a percentage, a relative one is",
              up.endswith("%") == down.endswith("%") == (kind == "relative"), f"{up} {down} {kind}")

    # the guards of the build: an unchecked entry, a ceiling printed below its proof, a label that is not the rule's
    base = next(f for f in own if f["error_kind"] == "absolute")
    spoil = lambda **kw: {**data, "formulas": [{**copy.deepcopy(base), **kw}]}     # noqa: E731
    check("an entry that was not independently checked stops the build",
          refuses(lambda: stoodfast.check_audits(spoil(source_check="not independently checked"))))
    check("a ceiling printed below its proof stops the build",
          refuses(lambda: stoodfast.check_audits(spoil(proven_upper_bound=base["proven_upper_bound"] * 1.001))))
    check("a lower bound printed above its witness stops the build",
          refuses(lambda: stoodfast.check_audits(spoil(witness_lower_bound=base["witness_lower_bound"] * 0.999))))
    check("a label that is not one of the rule's stops the build",
          refuses(lambda: stoodfast.check_audits(spoil(category="certainly holds"))))
    check("a batch entry without its fields stops the build",
          refuses(lambda: stoodfast.check_audits(spoil(title=""))))

    # the labels the coordinator decided on 14 December 2026, now simply what the rule gives
    by_id = {f["id"]: f for f in data["formulas"]}
    for fid, i, want in (("lmtd-approximations", 0, "claim too optimistic"), ("peters-zwick", 0, "claim too optimistic"),
                         ("voigt-olivero-longbothum", 0, "claim too optimistic"), ("cooper-jacob", 1, "holds only to rounding"),
                         ("peters-bare-rule", 0, "proven error supplied"),
                         ("peters-mandel-sevn-reprint", 0, "as printed (correction case)")):
        check(f"{fid}: claim {i + 1} is {want!r}", by_id[fid]["judged"][i]["label"] == want, by_id[fid]["judged"][i]["label"])
    check("the 0.02% Voigt figure is given as a later source's, not Olivero and Longbothum's",
          by_id["voigt-olivero-longbothum"]["judged"][0]["origin"] == "later source")
    sevn, mandel = by_id["peters-mandel-sevn-reprint"], by_id["peters-mandel"]
    check("the reprint's corrected interval is Mandel's own proven interval",
          sevn["judged"][0]["correction"]["W"] == mandel["witness_lower_bound"]
          and sevn["judged"][0]["correction"]["B"] == mandel["proven_upper_bound"] and sevn["category"] == "as printed (correction case)")
    er = json.loads((ROOT / "site" / "errata.json").read_text())
    fix = next((e for e in er["errata"] if e.get("id") == "one-labelling-rule"), {})
    check("the errata list every label that changed, with its numbers, and every lower bound printed again",
          fix.get("date") == "2026-12-14" and len(fix.get("label_changes") or []) >= 9 and len(fix.get("sentence_changes") or []) >= 22
          and all(c.get("id") in by_id and c.get("before") and c.get("after") and c.get("numbers") for c in fix["label_changes"])
          and all(c.get("id") in by_id and c.get("before") != c.get("after") for c in fix["sentence_changes"]))
    for c in fix.get("sentence_changes") or []:
        text = json.dumps(by_id[c["id"]], ensure_ascii=False)
        check(f"{c['id']}: the lower bound printed again is in its entry, and the earlier print is gone",
              c["after"].lower() in text.lower() and c["before"] not in text, c["after"])


_SIMPLE_FRACTION = re.compile(r"(?<![\w.])(\d+)\s*/\s*(\d+)(?![\w.])")
_PLAIN_NUMBER = re.compile(r"(?<![\w.])\d+\.\d+(?:[eE]-?\d+)?|(?<![\w.^])\d+(?![\w.])")


def expression_numbers(text: str) -> set:
    """Every constant written in an expression, a simple fraction as its value (18/10 is 1.8): two writings of one
    formula carry the same constants. One, two and ten are left out: they are how an expression is written (a
    reciprocal, a square or a square root, the base of log10), and one writing may spell them where another does not."""
    text = str(text or "")
    out = {round(int(m.group(1)) / int(m.group(2)), 9) for m in _SIMPLE_FRACTION.finditer(text) if int(m.group(2))}
    out |= {round(float(m.group(0)), 9) for m in _PLAIN_NUMBER.finditer(_SIMPLE_FRACTION.sub(" ", text))}
    return out - {1.0, 2.0, 10.0}


def approximations_site(site: Path):
    """On a built site: a record that the relationship map (or its reviewed supplement, site/approximations.json) says
    approximates, is a fit to, or is an expansion or empirical counterpart of another record says so beside its
    status; its note says only what the map's note says and prints only its audit's own figure, the ceiling rounded
    up; the map's reverse edges say the same as its forward ones; and an audit whose formula, or one of whose stored
    results, is a library record's formula is linked from that record and links it."""
    import html as html_
    import findable as F
    EXACT = F.EXACT
    graph = json.loads((site / "formulas" / "graph.json").read_text())
    records = json.loads((site / "formulas" / "all.json").read_text())
    records = records.get("formulas", records) if isinstance(records, dict) else records
    records = {v["id"]: v for v in records} if isinstance(records, list) else records
    data = json.loads((ROOT / "site" / "published-claims.json").read_text())
    audits = {f["id"]: f for f in data["formulas"]}
    sup = json.loads((ROOT / "site" / "approximations.json").read_text())
    between = {}                                             # the map's edges between two records, whichever way
    for e in graph["links"]:
        between.setdefault(frozenset((e["from"], e["to"])), []).append(e)
    want, how = {}, {}                                       # record -> the entries it is said to approximate; and how
    for e in graph["links"]:
        if e["type"] in F.APPROX_EDGES:
            src, dst, rel = e["from"], e["to"], e["type"]
        elif e["type"] in F.APPROX_EDGES_REVERSE:
            src, dst, rel = e["to"], e["from"], "approximates"
        else:
            continue
        if src in records and dst in records:
            want.setdefault(src, []).append(dst)
            how[src, dst] = ("map", rel, e)
    n_map = len(want)
    check("the map marks records that approximate another record", n_map >= 12 and "haaland-friction-factor" in want
          and "a-weighting-frequency-response" in want, str(n_map))
    check("the map's approximation edges do not run both ways between two records",
          not [(x, y) for x, ys in want.items() for y in ys if x in want.get(y, [])])
    # the reviewed supplement: every note is the map's own, on an edge of another type; nothing is both applied and not
    for e in sup["edges"] + sup["not_applied"]:
        edge = between.get(frozenset((e["from"], e["to"])), [])
        check(f"site/approximations.json: the note on {e['from']} and {e['to']} is the map's own, word for word",
              len(edge) == 1 and " ".join(str(edge[0].get("note") or "").split()) == e["note"]
              and edge[0]["type"] not in F.APPROX_EDGES + F.APPROX_EDGES_REVERSE and e.get("reason")
              and e.get("map_edge") == {"from": edge[0]["from"], "type": edge[0]["type"]}, e["note"][:80])
    for e in sup["edges"]:
        check(f"site/approximations.json: {e['from']} carries a relation its note supports",
              bool(e.get("relation")) and (("approximat" in e["note"]) if "approximation" in e["relation"] else True)
              and (("fit" in e["note"]) if "fit" in e["relation"] else True)
              and (("empirical" in e["note"]) if "empirical" in e["relation"] else True)
              and (("expansion" in e["note"]) if "expansion" in e["relation"] else True), e["relation"])
        want.setdefault(e["from"], []).append(e["to"])
        how[e["from"], e["to"]] = ("supplement", e["relation"], e)
    check("the supplement adds the reviewed records and leaves out the notes about a formula in use",
          len(sup["edges"]) >= 10 and len(sup["not_applied"]) >= 4
          and not {(e["from"], e["to"]) for e in sup["edges"]} & {(e["from"], e["to"]) for e in sup["not_applied"]}
          and all(not records[e["from"]]["accuracy"].get("approximation_of")
                  or e["to"] not in [t["id"] for t in records[e["from"]]["accuracy"]["approximation_of"]]
                  for e in sup["not_applied"]))
    # the candidates, found again by code from the map's notes: every one named for review is decided, one way or the other
    spoken = re.compile(r"first-order expansion|long-wavelength expansion|Sommerfeld expansion|linearization of|"
                        r"truncation of|\bfit\b|empirical (counterpart|refinement)|approximates", re.I)
    reviewed = {frozenset((e["from"], e["to"])) for e in sup["edges"] + sup["not_applied"]}
    found = {pair for pair, es in between.items() if len(es) == 1 and spoken.search(str(es[0].get("note") or ""))
             and es[0]["type"] not in F.APPROX_EDGES + F.APPROX_EDGES_REVERSE and all(x in records for x in pair)}
    check("every reviewed pair is found again by code from the map's notes", reviewed - found <= {
        frozenset(("cooper-jacob-drawdown", "theis-well-drawdown"))}, str([sorted(x) for x in reviewed - found]))
    same, variant = {}, {}                                   # record -> the audits of its very formula
    for f in data["formulas"]:
        if f.get("same_formula_as"):
            same.setdefault(f["same_formula_as"], []).append(f["id"])
        if f.get("same_formula_variant"):
            variant.setdefault(f["same_formula_variant"]["record"], []).append(f["id"])
    check("audits of a library record's own formula are marked", "haaland-friction-factor" in same
          and variant.get("cooper-jacob-drawdown") == ["cooper-jacob"], str(same))
    catalog = json.loads((site / "formulas" / "catalog.json").read_text())["formulas"]
    compact = json.loads((site / "formulas" / "compact.json").read_text())["formulas"]
    listing = (site / "formulas" / "index.html").read_text()
    affected = sorted(set(want) | set(same) | set(variant))
    shard_rows = {}                                          # record -> every row of a lookup shard that names it
    for sub in F.SHARD_DIRS:
        for path in sorted((site / sub).glob("*.json")) if (site / sub).is_dir() else []:
            def walk(o):
                if isinstance(o, list):
                    if not any(isinstance(x, (list, dict)) for x in o):
                        for x in o:
                            if isinstance(x, str) and x in affected:
                                shard_rows.setdefault(x, []).append((path.name, o))
                    for x in o:
                        walk(x)
                elif isinstance(o, dict):
                    for x in o.values():
                        walk(x)
            walk(json.loads(path.read_text()))
    for fid in affected:
        v = records[fid]
        acc = v["accuracy"]
        own = json.loads((site / "formulas" / f"{fid}.json").read_text())
        check(f"{fid}: its own file says what all.json says", own["accuracy"] == acc
              and own.get("audits_of_this_formula") == v.get("audits_of_this_formula"))
        note, line = acc.get("status_note") or "", acc.get("percent_text") or ""
        check(f"{fid}: its accuracy says it is exact as written and names what it stands in for, with no figure of its own",
              acc["status"] == EXACT and line != EXACT and EXACT in line and acc["value"] is None
              and note.startswith("Exact as written. ") and not re.search(r"not yet|unknown", note + line, re.I), line)
        targets = acc.get("approximation_of") or []
        check(f"{fid}: approximation_of names every entry it is said to approximate, map first, then the supplement",
              [t["id"] for t in targets if t["relation"] != "audited against"] == want.get(fid, [])
              and all(t["title"] == records[t["id"]]["title"] and f"({t['id']})" in note and t["title"] in note
                      and isinstance(t["audits"], list) and sorted(t) == ["audits", "id", "note", "relation", "title"]
                      for t in targets), json.dumps(targets)[:200])
        for t in targets:
            if t["relation"] == "audited against":
                continue
            source, rel, e = how[fid, t["id"]]
            if source == "map":                              # the map's own edge, stated by this record or by the other
                reverse = e["type"] in F.APPROX_EDGES_REVERSE
                check(f"{fid}: what it says of {t['id']} is the map's own edge, in the words of the entry that states it",
                      t["note"] == " ".join(str(e.get("note") or "").split()) and t["relation"] == rel
                      and (("is listed by the relationship map as approximating " + t["title"]) in note
                           and t["note"].rstrip(".") in note if reverse else
                           ("This formula is itself " + F.APPROX_WORDS[rel] + " ") in note), note)
            else:                                            # the supplement: the note quoted, nothing claimed beyond it
                check(f"{fid}: what it says of {t['id']} is the map's note, quoted, with the reviewed relation",
                      t["note"] == e["note"] and t["relation"] == e["relation"]
                      and f"is linked by the relationship map to {t['title']} ({t['id']}) with the note: "
                          f"{e['note'].rstrip('.')}" in note
                      and ("approximation" in rel or "approximat" not in line.replace(t["title"], "")), note)
                if not t["audits"]:
                    check(f"{fid}: its line carries the reviewed relation and the entry's title",
                          f"{rel} {t['title']}" in line and line.startswith(EXACT + "; "), line)
        rows = v.get("audits_of_this_formula") or []
        mine = sorted(set(same.get(fid, [])) | set(variant.get(fid, [])))
        check(f"{fid}: the audits of its own formula are listed under audits_of_this_formula, and only those",
              sorted({r["claim_id"] for r in rows}) == mine and {c for t in targets for c in t["audits"]} <= set(mine)
              and all(audits[c].get("library_formula") == t["id"] for t in targets for c in t["audits"]))
        for cid in same.get(fid, []):                        # every printed figure is the audit's own, the ceiling rounded up
            f = audits[cid]
            up = stoodfast.bound_text(f, "proven_upper_bound")
            lower, upper = {f["witness_lower_bound"]}, {f["proven_upper_bound"]}
            check(f"{fid}: its note and its line print the proven ceiling of {cid} as the audit prints it, with its range",
                  f"at most {up}" in note and f"(claims/{cid})" in note and f["range_text"] in note
                  and line.startswith("<= " + up + " against ")
                  and not audit_rule.unsafe_numbers(note, lower, upper, 2)
                  and not audit_rule.unsafe_numbers(line, lower, upper, 2), note)
            printed = re.findall(r"(\d[\d.]*)%", note + " " + line)
            check(f"{fid}: every percent it prints is the audit's stored ceiling, never below it",
                  printed and all(float(x) / 100 >= f["proven_upper_bound"] and x + "%" == up for x in printed), str(printed))
            check(f"{cid}: the audited formula and the record's definition carry the same numbers",
                  expression_numbers(f["formula"]) == expression_numbers(v["exact_definition"]["text"]),
                  f"{sorted(expression_numbers(f['formula']))} against {sorted(expression_numbers(v['exact_definition']['text']))}")
            claim = json.loads((site / "claims" / f"{cid}.json").read_text())
            page = (site / "claims" / f"{cid}.html").read_text()
            check(f"claims/{cid}: the audit names the record that is its audited formula, and its page links it",
                  (claim.get("audited_formula_record") or {}).get("id") == fid
                  and (f'href="../formulas/{fid}.html"' in page))
        for cid in variant.get(fid, []):                     # a stored result of the audit: its own figures, range by range
            f, sv = audits[cid], audits[cid]["same_formula_variant"]
            stored = [audit_rule.lookup(f, r["stored_at"]) for r in sv["results"]]
            check(f"{cid}: each figure of its stored result {sv['stored_as']} is the stored one, rounded the safe way",
                  all(r["proven_upper_bound"] == st["bound"] and r["witness_lower_bound"] == st["error_at_least"]
                      and Decimal(r["proven_upper_bound_pct"][:-1]) / 100 >= Decimal(repr(st["bound"]))
                      and Decimal(r["witness_lower_bound_pct"][:-1]) / 100 <= Decimal(repr(st["error_at_least"]))
                      and r["proven_upper_bound_pct"] == audit_rule.pct_up(st["bound"], 4)
                      for r, st in zip(sv["results"], stored)) and len(stored) == len(rows))
            check(f"{fid}: its rows, its note and its line print those figures with their ranges and say which result they are",
                  [(r["range"], r["proven_worst_error"]["percent_text"], r["proven_worst_error"]["value"], r["error_at_least"])
                   for r in rows] == [(x["range"], "<= " + x["proven_upper_bound_pct"], x["proven_upper_bound"],
                                       x["witness_lower_bound"]) for x in sv["results"]]
                  and all(f"at most {x['proven_upper_bound_pct']} for {x['range']}" in note for x in sv["results"])
                  and f"claims/{cid}, its stored result {sv['stored_as']}: {sv['what']}" in note
                  and line.startswith(f"<= {sv['results'][-1]['proven_upper_bound_pct']} for {sv['results'][-1]['range']} against ")
                  and all(sv["what"] in r["relation"] and sv["stored_as"] in r["name"] for r in rows)
                  and sorted(re.findall(r"(\d[\d.]*)%", note)) == sorted(x["proven_upper_bound_pct"][:-1] for x in sv["results"]),
                  note)
            claim = json.loads((site / "claims" / f"{cid}.json").read_text())
            page = (site / "claims" / f"{cid}.html").read_text()
            check(f"claims/{cid}: the audit names the record whose formula its stored result is, and its page links it",
                  (claim.get("variant_formula_record") or {}).get("id") == fid and "audited_formula_record" not in claim
                  and f'href="../formulas/{fid}.html"' in page and sv["stored_as"] in page)
        if not mine:
            check(f"{fid}: with no audit of its own formula, its note names the entry and points to it, with no figure",
                  not re.search(r"\d%", note + line) and all(f"formulas/{t['id']}.json" in note for t in targets)
                  and "audits_of_this_formula" not in v)
        check(f"{fid}: catalog.json and compact.json print its line",
              catalog[fid]["error"]["text"] == line and compact[fid][2] == line and catalog[fid]["accuracy_status"] == EXACT)
        check(f"{fid}: every lookup row that carries its status carries its line beside it",
              bool(shard_rows.get(fid)) and all(line in row for _, row in shard_rows[fid] if EXACT in row),
              str([name for name, row in shard_rows.get(fid, []) if EXACT in row and line not in row]))
        page = (site / "formulas" / f"{fid}.html").read_text()
        shown = html_.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", page, flags=re.S)))
        shown = re.sub(r"\s+", " ", shown)
        check(f"formulas/{fid}.html: the page says how exact it is in a box at the top, in the record's own sentence",
              'id="approximates"' in page and note in shown and F.accuracy_line(v)[:1].upper() + F.accuracy_line(v)[1:] in shown
              and page.index('id="approximates"') < page.index('id="exact"')
              and all(f'href="{t["id"]}.html"' in page for t in targets))
        check(f"formulas/{fid}.html: its definition note and its description point to what it approximates",
              "Exact as written." not in re.findall(r'<meta name="description" content="(.*?)">', page)[0]
              and ("the formula above is exact as written. What it approximates is said in the box" in shown
                   or not v["exact_definition"].get("closed_form_exists")))
        row = re.search(r'<a class="row" href="' + re.escape(fid) + r'\.html".*?</a>', listing, re.S)
        check(f"library list: the row of {fid} shows its line", bool(row) and html_.unescape(row.group(0)).count(EXACT) == 1
              and (line.replace("<= ", "≤ ").split(" against ")[-1] in html_.unescape(row.group(0))),
              row.group(0)[-260:] if row else "no row")
        if mine:
            check(f"formulas/{fid}.html: lists the audits of this formula", 'id="audits-of-this-formula"' in page
                  and all(f'href="../claims/{c}.html"' in page for c in mine))
    plain = [fid for fid, v in records.items() if (v["accuracy"].get("status_note") or v["accuracy"].get("approximation_of"))
             and fid not in affected]
    check("no other record carries an approximation note", not plain, str(plain[:5]))
    for cid in ("randles-sevcik-peak", "blasius-fpp0", "thomas-fermi-slope"):      # a certified constant bounds no error
        acc = json.loads((site / "claims" / f"{cid}.json").read_text())["accuracy"]
        check(f"claims/{cid}.json: a certified constant has a null value and no unit", acc["value"] is None and "unit" not in acc)
    exact_as_written_site(site, records, len(affected))


def exact_as_written_site(site: Path, records: dict, n_noted: int):
    """On a built site: no accuracy status and no accuracy text is the bare word 'exact'; the status is 'exact as
    written' with one definition wherever the statuses are listed, and every such list is the same; the counts by
    status add up to the number of formulas."""
    import html as html_
    import findable as F
    EXACT, means = F.EXACT, library.EXACT_MEANS
    check("the status is one constant, 'exact as written', with one definition",
          EXACT == library.EXACT == "exact as written" and means.startswith(EXACT + ": ")
          and "says nothing about how well the model matches nature or another entry" in means
          and F.FORMULA_STATUSES[-1] == EXACT and "exact" not in F.FORMULA_STATUSES)
    counts = {}
    for v in records.values():
        counts[v["accuracy"]["status"]] = counts.get(v["accuracy"]["status"], 0) + 1
    check("counts by status add up to the number of formulas, and none is the bare 'exact'",
          sum(counts.values()) == len(records) and "exact" not in counts and set(counts) <= set(F.STATUSES)
          and counts.get(EXACT, 0) >= 1000, str(counts))
    plain = sum(1 for v in records.values() if v["accuracy"].get("percent_text") == EXACT)
    check("every 'exact as written' record reads so, or names what it approximates",
          counts[EXACT] == plain + n_noted, f"{counts[EXACT]} = {plain} + {n_noted}?")

    said_in = ("status", "accuracy_status", "percent_text", "text", "accuracy_text", "kind", "error", "shows_today")

    def bare(o, where, out, key=None):                       # a status or an accuracy text that is the bare word: under a
        if isinstance(o, str):                               # key that carries one, or in a row of an index
            if o.strip().lower() in ("exact", "exact.", "exact form.", "exact closed form") and (key is None or key in said_in):
                out.append(where)
        elif isinstance(o, dict):
            for k, x in o.items():
                bare(x, f"{where}/{k}", out, k)
        elif isinstance(o, list):
            for i, x in enumerate(o):
                bare(x, f"{where}/{i}", out, key if isinstance(x, (dict, list)) or key in said_in + ("statuses",) else None
                     if all(isinstance(y, (str, int, float, type(None))) or isinstance(y, list) for y in o) and len(o) <= 8 else "-")
    found = []
    files = [site / "formulas" / n for n in ("all.json", "catalog.json", "compact.json", "lookup.json", "graph.json")]
    files += [site / "stoodfast.json", site / "agents" / "index.json", site / "vocab.json", site / "findings.json"]
    for sub in F.SHARD_DIRS + ("claims",):
        files += sorted((site / sub).glob("*.json")) if (site / sub).is_dir() else []
    for path in files:
        if path.is_file():
            bare(json.loads(path.read_text()), path.relative_to(site).as_posix(), found)
    check("no accuracy status or accuracy text in any data file is the bare word 'exact'", not found, str(found[:6]))
    for fid, v in list(records.items())[::7]:                # a spread of record files, their pages and structured data
        own = json.loads((site / "formulas" / f"{fid}.json").read_text())
        check(f"formulas/{fid}.json: its accuracy is the one in all.json", own["accuracy"] == v["accuracy"])
    pages_bad = []
    for fid, v in records.items():
        if v["accuracy"]["status"] != EXACT:
            continue
        page = (site / "formulas" / f"{fid}.html").read_text()
        if "Exact form." in page or "the formula above is exact.<" in page or ">exact closed form<" in page \
                or '"accuracy_status":"exact"' in page:
            pages_bad.append(fid)
    listing = (site / "formulas" / "index.html").read_text()
    check("no formula page says 'Exact form.' or 'the formula above is exact.'", not pages_bad, str(pages_bad[:5]))
    check("the library list labels its rows 'exact as written' and its legend gives the one definition",
          ">exact closed form<" not in listing and ">exact definition<" not in listing
          and listing.count(f"<span>{EXACT}</span>") >= 800 and f"<span>{EXACT}, computed numerically</span>" in listing
          and html_.escape(means.split(": ", 1)[1], quote=False) in html_.unescape(listing).replace("&", "&amp;")
          or means.split(": ", 1)[1] in html_.unescape(listing))
    # every file that lists the statuses lists the same five, and says what 'exact as written' means
    five = list(F.FORMULA_STATUSES)
    llms = (site / "llms.txt").read_text()
    lib_llms = (site / "formulas" / "llms.txt").read_text()
    agents_json = json.loads((site / "agents" / "index.json").read_text())
    agents = html_.unescape((site / "agents" / "index.html").read_text())
    lookup_ = json.loads((site / "formulas" / "lookup.json").read_text())
    verify_ = html_.unescape((site / "verify" / "index.html").read_text()).replace("’", "'")
    joined = " | ".join(five)
    check("llms.txt, formulas/llms.txt, agents/index.json, the For agents page and lookup.json list the same five statuses",
          joined in llms and joined in lib_llms and agents_json["accuracy"]["statuses"][:5] == five
          and lookup_["accuracy_statuses"] == five and joined in agents
          and all(f"<code>{x}</code>" in agents for x in five), joined)
    body = means.split(": ", 1)[1]
    check("each of them, and the How we verify page, gives the one definition of 'exact as written'",
          library.cap(means) in llms and library.cap(means) in lib_llms and agents_json["accuracy"]["exact_as_written"] == means
          and lookup_["exact_as_written"] == means and body in agents.replace("’", "'") and body in verify_
          and "<b>exact as written</b>" in (site / "verify" / "index.html").read_text())
    for name, text in (("llms.txt", llms), ("formulas/llms.txt", lib_llms), ("agents/index.html", agents),
                       ("agents/index.json", json.dumps(agents_json))):
        check(f"{name}: no list of statuses ends in a bare 'exact'",
              not re.search(r"(\| |, or |or <code>)exact(</code>)?(?! as written)[\s.,)\"<]", text), name)
    check("llms.txt names the fields that say what an entry approximates, under 10,000 bytes",
          "status_note" in llms and "approximation_of" in llms and len(llms.encode()) < 10000, str(len(llms.encode())))
    check("the For agents page names them too", all(k in agents for k in ("approximation_of", "status_note",
                                                                         "audits_of_this_formula")))


def audits_site(site: Path):
    """On a built site: the count of audits is one number everywhere; every audit shown from its own entry has its
    page, with its label, its proven interval, its source-check line and its computed figures marked; the rule is on
    the findings page word for word; and the audits are found by the words of their names."""
    import html as html_
    import findable as F
    data = json.loads((ROOT / "site" / "published-claims.json").read_text())
    n = len(data["formulas"])
    index = json.loads((site / "claims" / "index.json").read_text())
    ids = set(index.get("claims") or {})
    entries = dict(index.get("claims") or {})
    for part in index.get("parts") or []:
        got = json.loads((site / part["url"][len(F.BASE):]).read_text())["claims"]
        ids |= set(got)
        entries.update(got)
    findings = (site / "findings" / "index.html").read_text()
    text = lambda page: re.sub(r"\s+", " ", html_.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S))))  # noqa: E731
    table_ids = re.findall(r'<tr data-field="[^"]*" data-verdict="[^"]*" data-id="([a-z0-9-]+)">', findings)
    counts = json.loads((site / "stoodfast.json").read_text())["counts"]
    llms = (site / "llms.txt").read_text()
    home = (site / "index.html").read_text()
    check("the count of audits is one number: data, index, table, llms.txt, stoodfast.json, home page",
          n == len(ids) == index.get("count") == len(set(table_ids)) == counts["audited_everyday_formulas"]
          == counts["audited_everyday_claims"] and f'data-audits="{n}"' in findings and f"{n} audits of published" in findings
          and f"separately, {n} audits of published everyday formulas" in llms
          and f"<b>{n}</b><span>audits of published everyday formulas" in home and len(table_ids) == counts["audit_results"] == n,
          f"data {n}, index {len(ids)}, table {len(set(table_ids))}, stoodfast.json {counts.get('audited_everyday_formulas')}")
    check("llms.txt stays under 10 KB", len(llms.encode()) < 10_000, str(len(llms.encode())))
    rule = data["label_rule"]
    check("the labelling rule is on the findings page word for word, and in claims/index.json",
          'id="label-rule"' in findings and all(E(v) in findings for v in rule["labels"].values())
          and all(E(v) in findings for k, v in rule.items() if isinstance(v, str)) and index.get("label_rule") == rule)
    check("the audits table filters by area and by label",
          all(f'<option value="{E(t)}">' in findings for t in {f["category"].split(" (one")[0] for f in data["formulas"] if stoodfast.generated(f)})
          and all(f'<option value="area:{E(a)}">' in findings for a in data["areas"]))
    for f in data["formulas"]:
        fid = f["id"]
        page_path = site / "claims" / f"{fid}.html"
        check(f"claims/{fid}: has its page and its file", page_path.is_file() and (site / "claims" / f"{fid}.json").is_file())
        if not page_path.is_file():
            continue
        page = page_path.read_text()
        check(f"claims/{fid}.html: links the labelling rule", '../findings/#label-rule' in page)
        if not stoodfast.generated(f):
            continue
        rec = json.loads((site / "claims" / f"{fid}.json").read_text())
        low, up = stoodfast.bound_text(f, "witness_lower_bound"), stoodfast.bound_text(f, "proven_upper_bound")
        kind = "absolute error" if f["error_kind"] == "absolute" else "relative error"
        label = f["category"]
        check(f"claims/{fid}: its label is its entry's, on the page, in its file, in the index and in the table",
              f"<b>Label: {E(label[:1].upper() + label[1:])}</b>" in page and rec.get("label") == label
              and entries[fid].get("label") == label and rec["results"][0]["verdict"] == label
              and f'data-id="{fid}"><td class="inuse-name"><a href="../claims/{fid}.html">' in findings)
        check(f"claims/{fid}.html: shows the proven interval as the entry prints it, and the kind of error",
              f"between {E(low)} and {E(up)} ({kind})" in page and E(f["verdict"]) in page and E(f["claim_text"]) in page)
        if f.get("source_check"):
            check(f"claims/{fid}.html: says who checked its sources",
                  "Independently checked against a source opened by a second checker" in page
                  and f'(class: {E(f["source_check_class"])})' in page)
        else:
            check(f"claims/{fid}.html: claims no source check its entry does not have", 'id="source-check"' not in page)
        check(f"claims/{fid}.html: does not say it was labelled before the rule", "labelled before" not in page)
        pe = rec["results"][0]["proven_worst_error"]
        check(f"claims/{fid}.json: the unified accuracy object, with the error's kind",
              pe["status"] == "proven" and pe["value"] == f["proven_upper_bound"] and pe["error_kind"] == f["error_kind"]
              and (pe["percent_text"] == "<= " + up and pe["unit"] == F.UNIT if f["error_kind"] == "relative" else
                   pe["percent_text"] is None and pe["text"] == "<= " + up + " (absolute error)" and pe["unit"] == F.ABSOLUTE)
              and (rec.get("source_check") or {}).get("status") == f.get("source_check"))
        for c in f["claims"]:
            check(f"claims/{fid}.html: quotes each claim with where it was read", E(c["wording"]) in page and E(c["source"]) in page)
        for v, it in zip(f["verdicts"], f.get("judged") or []):
            check(f"claims/{fid}.html: gives each verdict sentence in full", E(v["why"]) in page and E(v["claim"]) in page)
            if it.get("origin") == "later source":
                check(f"claims/{fid}.html: says a claim was read in a later source", "Read in a later source, not the original" in page)
        for li in re.findall(r'<li data-status="computed">.*?</li>', page, re.S):
            t = text(li)
            check(f"claims/{fid}.html: a computed figure is marked, and never called proven",
                  "Computed, not proven" in t and not re.search(r"(?<!not )(?<!\(not )\bproven\b", t), t[:200])
        n_computed = sum(1 for it in f.get("judged") or [] if it.get("status", "proven") != "proven")
        check(f"claims/{fid}.html: every computed figure of the entry is marked", page.count('<li data-status="computed">') == n_computed)
        if label.startswith("as printed"):
            check(f"claims/{fid}.html: the correction case is given in full",
                  "With one change (" in text(page) and "a probable misprint or rounded coefficient in the copy read, not an over-claim" in text(page))
        check(f"claims/{fid}.html: says nothing its entry does not about digits", ("not equal to it at the digits quoted" in page)
              == ("not equal to it at the digits quoted" in json.dumps(f, ensure_ascii=False)))
        check(f"claims/{fid}.json: under the size promised", (site / "claims" / f"{fid}.json").stat().st_size <= F.LIMIT)
    parents = {}
    for f in data["formulas"]:
        if stoodfast.audit_parent(f):
            parents.setdefault(stoodfast.audit_parent(f), []).append(f["id"])
    for lib_id, cids in parents.items():
        rec = json.loads((site / "formulas" / f"{lib_id}.json").read_text())
        got = {r["claim_id"] for r in rec.get("audited_everyday_formulas") or []}
        check(f"formulas/{lib_id}: lists its audited everyday formulas", got == set(cids), f"{sorted(set(cids) - got)}")
        page = (site / "formulas" / f"{lib_id}.html").read_text()
        for r in rec.get("audited_everyday_formulas") or []:
            pe = r["proven_worst_error"]
            if pe.get("error_kind") == "absolute":
                check(f"formulas/{lib_id}.html: an absolute error is shown as absolute",
                      E(pe["text"].replace("<= ", "≤ ")) in page and pe["percent_text"] is None)
    check("no page says an audit was labelled before the rule", "labelled before" not in findings
          and "The rule of the latest batch" not in findings and "applied by code" in findings)
    for query, want in (("abramowitz stegun 26.2.16", "as-26-2-16-normal-cdf"), ("wheeler", "rf-wheeler-1982-coil"),
                        ("wheeler", "wheeler-single-layer-coil"), ("ramanujan ellipse", "mech-ellipse-ramanujan-1")):
        if want in ids:
            check(f"audits are found by the words of their names: {query!r}", want in F.audit_lookup(site, query),
                  str(F.audit_lookup(site, query)[:5]))


FIXTURES = ROOT / "tools" / "fixtures" / "math-kinds"
# One worked example of each kind, with the level the engine gave it and words its page must carry.
KIND_CASES = {
    "heron-formula-expanded": ("identity", "proven", "Proven", "Proven by Nullius (polynomial identity)"),
    "binomial-theorem": ("identity", "proven in part", "Proven in part", "Beyond that, checked, not proven"),
    "am-gm-two-numbers": ("inequality", "checked", "Checked, not a proof", "A numerical check is not a proof."),
    "sum-of-first-n-squares": ("closed-form", "proven", "Proven", "Proven by Nullius (polynomial identity)"),
    "central-binomial-sum-of-squares": ("closed-form", "checked", "Checked, not a proof",
                                        "A numerical check is not a proof."),
    "binomial-distribution": ("distribution", "checked", "Checked, not a proof",
                              "not a proof for every value of the parameters"),
    "one-sample-t-statistic": ("statistic", "checked", "Checked, not a proof", "not checked by Nullius"),
}


def _build(tree: Path, out: Path):
    """The real builder, in its own process, on a throwaway copy of the repository."""
    return subprocess.run([sys.executable, str(tree / "site" / "build.py"), str(out)], capture_output=True, text=True,
                          timeout=900)


def math_kinds():
    """Entries of mathematics and statistics (site/kinds.py): identities, inequalities, closed forms, distributions and
    statistics. The small cases by hand; then a throwaway copy of the library with the engine's 23 worked examples
    added (tools/fixtures/math-kinds: their specs with the validation result, and their pure forms, as the engine
    wrote them), built by the real builder: every kind renders with its status in the engine's words, "proven" is
    never said of an entry that was only checked, a refuted entry stops the build, and a library of formulas alone
    shows no trace of any of it. The repository's own library is only read."""
    import findable as F

    # the levels and the site's words for them
    v = {"id": "some-entry", "kind": "identity", "status": {"level": "checked", "summary": "Checked, not proven: x."}}
    check("kinds: a checked entry is 'checked, not a proof'", kinds.site_status(v) == "checked, not a proof")
    check("kinds: a proven identity", kinds.site_status({**v, "status": {"level": "proven", "summary": "s"}})
          == "proven identity")
    check("kinds: a proven inequality", kinds.site_status({**v, "kind": "inequality",
                                                           "status": {"level": "proven", "summary": "s"}})
          == "proven inequality")
    check("kinds: proven in part is its own status",
          kinds.site_status({**v, "status": {"level": "proven in part", "summary": "s"}}) == "proven in part")
    check("kinds: a proven distribution has no wording, so the build stops",
          refuses(lambda: kinds.site_status({**v, "kind": "distribution", "status": {"level": "proven", "summary": "s"}})))
    check("kinds: an entry with no status stops the build", refuses(lambda: kinds.site_status({"id": "x", "kind": "identity"})))
    check("kinds: an unknown kind stops the build", refuses(lambda: kinds.kind_of({"id": "x", "kind": "conjecture"}))
          and kinds.kind_of({"id": "x"}) == "formula" and kinds.kind_of({"id": "x", "kind": "formula"}) == "formula")
    ok = {"level": "checked", "summary": "Checked, not proven: lhs = rhs holds at all 60 points checked."}
    for level in ("refuted", "not established", "certain", None):
        bad = {"level": level, "summary": "Refuted: at n = 7, lhs = 784 and rhs = 1504 (exactly)."}
        check(f"kinds: a status of level {level!r} in the spec stops the build",
              refuses(lambda: kinds.engine_status("some-entry", {"passed": True, "status": bad}, None)))
        check(f"kinds: a status of level {level!r} in the pure form stops the build",
              refuses(lambda: kinds.engine_status("some-entry", {"passed": True, "status": ok},
                                                  {"kind": "identity", "status": bad})))
    check("kinds: a validation result that did not pass stops the build",
          refuses(lambda: kinds.engine_status("some-entry", {"passed": False, "status": ok}, None))
          and refuses(lambda: kinds.engine_status("some-entry", None, {"validated": False, "status": ok})))
    check("kinds: a status without its sentence stops the build",
          refuses(lambda: kinds.engine_status("some-entry", {"status": {"level": "checked"}}, None)))
    import contextlib
    import io
    with contextlib.redirect_stderr(io.StringIO()):          # it warns that the two differ; that is expected here
        lesser = kinds.engine_status("some-entry", {"passed": True, "status": ok},
                                     {"kind": "identity", "status": {"level": "proven", "summary": "Proven by Nullius."}})
    check("kinds: where the pure form and the spec differ, the lesser level is shown", lesser["level"] == "checked")
    check("kinds: the status is the engine's object, unchanged", kinds.engine_status("some-entry", {"status": ok}, None) is ok)

    # the words 'proven' and 'proved' below level proven
    check("kinds: 'not proven' is the engine's own wording", kinds.says_proven("Checked, not proven: holds.") == [])
    check("kinds: 'proven' as a claim is caught", len(kinds.says_proven("It is proven never to overshoot.")) == 1
          and len(kinds.says_proven("Proved by Robbins.")) == 1 and kinds.says_proven("improved, approved, proves") == [])
    check("kinds: 'proven in part' is allowed only at that level",
          kinds.says_proven("Proven in part (x). Beyond that, checked, not proven.", "proven in part") == []
          and len(kinds.says_proven("Proven in part (x).", "checked")) == 1
          and len(kinds.says_proven("Proven by Nullius.", "proven in part")) == 1)
    check("kinds: at level proven nothing is caught", kinds.says_proven("Proven by Nullius.", "proven") == [])

    # the domain, in words
    for i, want in (({"domain": "integer", "range": [0, "oo"]}, "whole numbers ≥ 0"), ({"domain": "natural"}, "whole numbers ≥ 0"),
                    ({"domain": "probability"}, "a probability, in [0, 1]"), ({"range": [-3, 3]}, "real numbers from −3 to 3"),
                    ({"domain": "integer", "range": [1, 40]}, "whole numbers from 1 to 40"),
                    ({"range": ["-oo", "oo"]}, "every real number"), ({"range": [0, "oo"]}, "real numbers ≥ 0")):
        check(f"kinds: the set of {i}", kinds.set_words({"name": "x", **i}) == want, kinds.set_words({"name": "x", **i}))

    # a statement is read from its spec, escaped on its page, and a malformed one stops the build
    spec = json.loads((FIXTURES / "specs" / "calculus" / "am-gm-two-numbers.json").read_text())
    st = kinds.statement(spec, "inequality")
    check("kinds: an inequality has its two sides, its relation, its domain and its points of equality",
          list(st["parts"]) == ["lhs", "rhs"] and st["relation"] == "<=" and len(st["domain"]) == 2
          and st["equality"][0] == {"at": {"a": 3, "b": 3}} and st["text"] == "sqrt(a*b) <= (a + b)/2", str(st)[:300])
    check("kinds: an identity without a side stops the build",
          refuses(lambda: kinds.statement({"id": "x", "kind": "identity", "identity": {"lhs": "a"}}, "identity")))
    check("kinds: an inequality with an unknown relation stops the build",
          refuses(lambda: kinds.statement({**spec, "inequality": {**spec["inequality"], "relation": "!="}}, "inequality")))
    hostile = {**spec, "title": "A <script>alert(1)</script> title", "plain": "<img src=x onerror=alert(1)>",
               "inequality": {**spec["inequality"], "source": "<b>source</b> javascript:alert(1)"},
               "_checked": {"checks": {"passed": True, "status": {
                   "level": "checked", "summary": "Checked, not proven: <i>lhs</i> <= rhs & more."}}}}
    meta, laws = build.load()
    lib, out = library.entries(meta, build.classify(meta, laws))
    cur = kinds.entry(hostile, "https://example.org/spec.json")
    rec = kinds.record("am-gm-two-numbers", cur, cur["title"], cur["plain"], None, library.SITE)
    kinds.attach(rec, None, "")
    rec["_target"] = {}
    lib2 = {**lib, "fields": {**lib["fields"], "calculus": "Calculus", "geometry": "Geometry"}}
    F.enrich(lib2, {**out, rec["id"]: rec})
    page = library.formula_page(lib2, rec, "")
    check("kinds: text from a spec cannot carry markup onto its page",
          "<script>alert" not in page and "<img src=x" not in page and "<b>source</b>" not in page and "<i>lhs</i>" not in page
          and "&lt;script&gt;alert(1)&lt;/script&gt;" in page and 'href="javascript' not in page)
    check("kinds: the engine's sentence is on the page word for word, escaped",
          "Checked, not proven: &lt;i&gt;lhs&lt;/i&gt; &lt;= rhs &amp; more." in page)
    check("kinds: a page without its status sentence stops the build",
          refuses(lambda: kinds.require_status(page.replace("Checked, not proven", "Shown"), rec)))
    check("kinds: a page of a checked entry whose badge says Proven stops the build",
          refuses(lambda: kinds.require_status(page + '<span class="kbadge">Proven</span>', rec)))
    over = kinds.record("am-gm-two-numbers", kinds.entry({**hostile, "title": "A proven inequality"}, ""), "A proven inequality",
                        "", None, library.SITE)
    check("kinds: a title that says proven, on an entry only checked, stops the build", refuses(lambda: kinds.attach(over, None, "")))
    acc = F.accuracy(rec)
    check("kinds: the accuracy object of a statement has a status of its own and no error",
          acc["status"] == "checked, not a proof" and acc["value"] is None and acc["percent_text"] is None
          and acc["level"] == "checked" and acc["method"] == rec["status"]["summary"] and acc["unit"] == "relative fraction")

    # a library of formulas alone shows no trace of the kinds: no filter, no attribute, no status block
    plain_out = {k: x for k, x in out.items() if not kinds.is_kind(x)}
    listing = library.index_page(lib, plain_out, "")
    check("a library of formulas alone has no Kind filter", 'id="kind"' not in listing and "data-kind" not in listing
          and "kindtag" not in listing and "proven identity" not in listing)
    fid = sorted(plain_out)[0]
    check("a formula's page has no status block of a statement",
          "kstat" not in library.formula_page(lib, plain_out[fid], "") and "kbadge" not in library.formula_page(lib, plain_out[fid], ""))
    check("a formula's record carries no kind", "kind" not in plain_out[fid] and "statement" not in plain_out[fid])

    # the whole thing: the library plus the engine's worked examples, built by the real builder in its own process
    specs = sorted((FIXTURES / "specs").glob("*/*.json"))
    check("the worked examples of the engine are in tools/fixtures/math-kinds", len(specs) >= 23
          and {json.loads(p.read_text())["kind"] for p in specs} == set(kinds.KINDS))
    with tempfile.TemporaryDirectory() as t:
        tree, site = Path(t) / "repo", Path(t) / "site"
        for name in ("site", "library", "ledger"):
            shutil.copytree(ROOT / name, tree / name, ignore=shutil.ignore_patterns("__pycache__"))
        (tree / "tools").mkdir()                      # the build ends by checking its files against the contract
        shutil.copyfile(ROOT / "tools" / "check_contract.py", tree / "tools" / "check_contract.py")
        have = {p.stem for p in (tree / "library" / "specs").glob("*/*.json")}
        added = {}
        for p in specs:                                   # an example the library already holds is tested as the library's
            d = json.loads(p.read_text())
            if d["id"] in have:
                continue
            dest = tree / "library" / "specs" / p.parent.name / p.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dest)
            shutil.copyfile(FIXTURES / "pure" / p.name, tree / "library" / "pure" / p.name)
            added[d["id"]] = d
        run = _build(tree, site)
        check("the library with the worked examples builds", run.returncode == 0, (run.stderr or run.stdout)[-600:])
        if run.returncode == 0:
            for problem in F.verify(site):
                check("built site with the worked examples", False, problem)
            test_values_site(site, tree / "library" / "pure")
            allj = json.loads((site / "formulas" / "all.json").read_text())
            formulas = allj["formulas"]
            for fid, (kind, level, badge, words) in KIND_CASES.items():
                if fid not in added:
                    continue
                rec = formulas.get(fid) or {}
                page = (site / "formulas" / f"{fid}.html").read_text()
                text = kinds.visible(page)
                check(f"{fid}: is a {kind} at level {level}", rec.get("kind") == kind and (rec.get("status") or {}).get("level") == level)
                check(f"{fid}: its badge is {badge!r}", f'<span class="kbadge">{badge}</span>' in page)
                check(f"{fid}: its status sentence is the engine's, word for word",
                      rec["status"]["summary"] == json.loads((FIXTURES / "pure" / f"{fid}.json").read_text())["status"]["summary"]
                      and rec["status"]["summary"] in text and words in text, words)
                check(f"{fid}: the status comes before the statement", 0 < page.find('id="status"') < page.find('id="statement"'))
                if level != "proven":
                    check(f"{fid}: no badge says Proven", '<span class="kbadge">Proven</span>' not in page)
                check(f"{fid}: copy buttons for LaTeX, Python and text",
                      all(f">{x}</button>" in page for x in ("Copy LaTeX", "Copy Python", "Copy text")))
                check(f"{fid}: its page is typeset", page.count("<math ") >= 1 and "<mo>" in page)
            only_checked = [fid for fid, x in formulas.items() if kinds.is_kind(x) and x["status"]["level"] == "checked"]
            check("the worked examples include entries that were only checked", len(only_checked) >= 10 or not added)
            for fid in only_checked:                      # 'proven' is never said of an entry that was only checked
                page = (site / "formulas" / f"{fid}.html").read_text()
                raw = (site / "formulas" / f"{fid}.json").read_text()
                check(f"{fid}: only checked, and its page never says proven or proved",
                      kinds.says_proven(kinds.visible(page)) == [], str(kinds.says_proven(kinds.visible(page))[:1]))
                check(f"{fid}: only checked, and its record never says proven or proved",
                      kinds.says_proven(raw) == [], str(kinds.says_proven(raw)[:1]))
                check(f"{fid}: says 'Checked, not a proof' near the top",
                      "Checked, not a proof" in kinds.visible(page)[:kinds.visible(page).find("Checked, not proven") + 1 or None])
            for fid, x in formulas.items():
                nc = (x.get("status") or {}).get("not_checked") if kinds.is_kind(x) else None
                if nc:
                    page = (site / "formulas" / f"{fid}.html").read_text()
                    block = page[page.find("<h2>Not checked</h2>"):]
                    check(f"{fid}: everything not checked is listed under 'Not checked'",
                          "<h2>Not checked</h2>" in page and all(library.E(n) in block[:block.find("</ul>")] for n in nc))
            if "am-gm-two-numbers" in added:
                page = (site / "formulas" / "am-gm-two-numbers.html").read_text()
                check("an inequality shows its sides with ≤, its domain as sets and its points of equality",
                      "<mo>&#x2264;</mo>" in page and "real numbers ≥ 0" in page and "Equality holds at:" in page and "a = 3, b = 3" in page)
            if "heron-formula-expanded" in added:
                page = (site / "formulas" / "heron-formula-expanded.html").read_text()
                check("an identity shows its constraints", "With the constraints:" in page and "a ≤ b + c" in page)
            if "sum-of-first-n-squares" in added:
                page = (site / "formulas" / "sum-of-first-n-squares.html").read_text()
                check("a closed form shows the sum and its closed form side by side",
                      'class="kgrid"' in page and "The sum</p>" in page and "Its closed form</p>" in page
                      and "whole numbers ≥ 0" in page and "OEIS A000330" in page)
            if "binomial-distribution" in added:
                page = (site / "formulas" / "binomial-distribution.html").read_text()
                check("a distribution shows its parameters, support, density, cumulative function, mean, variance and quantiles",
                      all(w in page for w in ("Parameters</h3>", "<b>Support:</b>", "Probability mass function",
                                              "Cumulative distribution function", ">Mean<", ">Variance<",
                                              "Published quantiles", "a probability, in [0, 1]", "New Cambridge Statistical Tables")))
            if "one-sample-t-statistic" in added and "student-t-distribution" in formulas:
                page = (site / "formulas" / "one-sample-t-statistic.html").read_text()
                check("a statistic links to the distribution it follows",
                      'id="follows"' in page and '<a href="student-t-distribution.html">' in page and "Published critical values" in page)
                check("and the distribution links back",
                      "Is the distribution of" in (site / "formulas" / "student-t-distribution.html").read_text())
            if added:
                # the machine-readable outputs carry the kind and the status
                cat = json.loads((site / "formulas" / "catalog.json").read_text())["formulas"]
                compact = json.loads((site / "formulas" / "compact.json").read_text())["formulas"]
                graph = {n["id"]: n for n in json.loads((site / "formulas" / "graph.json").read_text())["nodes"]}
                q = json.loads((site / "formulas" / "quantities.json").read_text())
                for fid, d in added.items():
                    rec = formulas[fid]
                    check(f"{fid}: catalogue, compact index and graph say its kind and status",
                          cat[fid].get("kind") == d["kind"] and cat[fid]["accuracy_status"] == rec["accuracy"]["status"]
                          and compact[fid][3:] == [d["kind"]] and graph[fid].get("entry_kind") == d["kind"]
                          and graph[fid].get("status") == rec["accuracy"]["status"])
                    check(f"{fid}: found by title, with its kind as the last item of its row",
                          any(r[1] == fid and r[-1] == d["kind"] for r in json.loads(
                              (site / "formulas" / "alpha" / f"{F.norm(rec['title']).replace(' ', '')[:1]}.json").read_text())
                              .get("by_title", [])) or "parts" in json.loads(
                              (site / "formulas" / "alpha" / f"{F.norm(rec['title']).replace(' ', '')[:1]}.json").read_text()))
                    check(f"{fid}: found by its id and by the name of its kind",
                          fid in F.lookup(site, "aliases", fid) and fid in F.lookup(site, "keywords", kinds.LABEL[d["kind"]].split()[0]))
                    check(f"{fid}: citation files", (site / "formulas" / f"{fid}.bib").is_file() and (site / "formulas" / f"{fid}.csl.json").is_file())
                    ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>',
                                              (site / "formulas" / f"{fid}.html").read_text(), re.S).group(1))
                    check(f"{fid}: JSON-LD gives the statement, its kind and the engine's sentence",
                          ld.get("genre") == kinds.LABEL[d["kind"]] and ld.get("abstract") == F.one_line(rec["status"]["summary"])
                          and any("as text" in x["name"] for x in ld.get("hasPart", [])))
                held = {d["kind"] for d in added.values()}
                check("quantities.json lists the statements by kind: what each states, describes or computes",
                      held <= set(q.get("kinds", {})) and all((site / "formulas" / "quantities" / f"kind-{k}.json").is_file() for k in held)
                      and q["kinds"].get("identity", {}).get("column", "what_it_states") == "what_it_states"
                      and q["kinds"].get("distribution", {}).get("column", "what_it_describes") == "what_it_describes")
                sym = json.loads((site / "formulas" / "symbols" / "n.json").read_text())
                check("a distribution's symbols are its parameters and its variate",
                      "binomial-distribution" not in added or "parts" in sym
                      or any(r[1] == "binomial-distribution" and r[2] == "parameter" for r in sym["uses"]))
                listing = (site / "formulas" / "index.html").read_text()
                check("the library page has the Kind filter, with only the kinds it holds",
                      'id="kind"' in listing and all(f'<option value="{k}">{kinds.LABEL[k]} (' in listing for k in held | {"formula"}))
                fields = {f for d in added.values() for f in d["fields"]}
                check("the library page filters by the new fields, by name",
                      all(f'<option value="{f}">{f[:1].upper() + f[1:]} (' in listing for f in fields))
                rows = re.findall(r'<a class="row"[^>]*data-kind="([a-z-]+)"', listing)
                check("each row of a statement carries its kind", len(rows) == sum(kinds.is_kind(x) for x in formulas.values()))
                atlas = (site / "formulas" / "map.html").read_text()
                check("the map names the new fields as regions and the kinds in its key",
                      "Identity, inequality, closed form, distribution or statistic" in atlas
                      and all(f[:1].upper() + f[1:] in atlas for f in {d["fields"][0] for d in added.values()}))
                jobs = json.loads((site / "contribute" / "jobs.json").read_text())
                rj = [j for j in jobs["jobs"] if j["kind"] == "review" and j["inputs"].get("entry_kind")]
                check("a review job of a statement follows the engine's reviewer rules for its kind",
                      {j["inputs"]["spec"] for j in rj} >= set(added) and "entry_kinds" in jobs
                      and "a domain narrowed to hide where it fails is a major issue" in jobs["entry_kinds"]["review_rules"]
                      and '"fails": true' in jobs["entry_kinds"]["tests"]
                      and all(j["inputs"].get("status", {}).get("summary") and j["inputs"].get("parts") for j in rj))
                llms = (site / "llms.txt").read_text()
                check("llms.txt documents the kinds and their statuses, under 10 KB",
                      len(llms.encode()) < 10_000 and all(w in llms for w in ("proven identity", "proven inequality",
                                                                              "proven in part", "checked, not a proof", "closed-form")),
                      f"{len(llms.encode())} bytes")
                agents = (site / "agents" / "index.html").read_text()
                check("the For agents page documents the kinds and their statuses",
                      'id="kinds"' in agents and all(f"<code>{w}</code>" in agents for w in kinds.STATUSES + kinds.KINDS))
                forbidden = ("no entries yet", "no identities", "0 entries", "none yet", "not yet available")
                for rel in ("formulas/index.html", "formulas/map.html", "llms.txt", "agents/index.html", "formulas/quantities.json"):
                    low = (site / rel).read_text().lower()
                    check(f"{rel}: no negative status line", not any(w in low for w in forbidden))
                check("no link on a statement's page is anything but https or a page of the site",
                      not [h for fid in added for h in re.findall(r'href="([^"]+)"', (site / "formulas" / f"{fid}.html").read_text())
                           if not h.startswith(("https://", "../", "#")) and not re.fullmatch(r"[a-z0-9-]+\.(html|json|bib|csl\.json)(#[\w-]*)?", h)
                           and not re.fullmatch(r"pure/[a-z0-9-]+\.json", h)])

            # a refuted entry, in the spec's own result or in its pure form, stops the build
            base = json.loads((FIXTURES / "specs" / "number-theory" / "euclid-gcd-step.json").read_text())
            refuted = {"level": "refuted", "summary": "Refuted: at a = 7, b = 3, lhs = 1 and rhs = 2 (exactly).",
                       "counterexample": {"at": {"a": 7, "b": 3}}}
            where = tree / "library" / "specs" / "number-theory" / "refuted-example.json"
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_text(json.dumps({**base, "id": "refuted-example", "_checked": {"checks": {
                "id": "refuted-example", "passed": False, "status": refuted}}}))
            run = _build(tree, Path(t) / "site-refuted")
            check("a refuted entry stops the build", run.returncode != 0 and "refuted" in (run.stderr + run.stdout)
                  and not (Path(t) / "site-refuted" / "formulas" / "refuted-example.html").exists(), (run.stderr or run.stdout)[-300:])
            bare = {k: x for k, x in base.items() if k != "_checked"}                         # a spec with no result of its own
            where.write_text(json.dumps({**bare, "id": "refuted-example"}))
            pure = json.loads((FIXTURES / "pure" / "euclid-gcd-step.json").read_text())
            (tree / "library" / "pure" / "refuted-example.json").write_text(json.dumps(
                {**pure, "id": "refuted-example", "status": refuted, "validated": False}))
            run = _build(tree, Path(t) / "site-refuted-2")
            check("an entry whose pure form says refuted stops the build", run.returncode != 0
                  and not (Path(t) / "site-refuted-2" / "formulas" / "refuted-example.html").exists(), (run.stderr or run.stdout)[-300:])
            (tree / "library" / "pure" / "refuted-example.json").unlink()
            run = _build(tree, Path(t) / "site-no-status")
            check("an entry of these kinds with no status from the engine stops the build", run.returncode != 0
                  and "no status" in (run.stderr + run.stdout), (run.stderr or run.stdout)[-300:])


def main():
    for f in (proven_bounds, certificates, referee_text, pure_form_checks, tuned_marks, tuned_numbers, baselines,
              unique_ids, record_times, reviews, in_use_table, workflow, map_script, live_certificates, r7_design_checks,
              ai_science_watch, lab_claims, test_value_words, audits_rule, findable_site, math_kinds):
        f()
    if FAILED:
        print("site checks failed:\n  " + "\n  ".join(FAILED))
        sys.exit(1)
    print("site checks: all passed")


if __name__ == "__main__":
    main()
