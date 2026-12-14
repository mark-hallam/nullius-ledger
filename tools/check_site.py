#!/usr/bin/env python3
"""Checks of the site builder that would have caught each fault found in the December 2026 code review. Standard
library only; run before every build (site.yml does):

    python tools/check_site.py            (builds the site into a temporary folder for the whole-site checks)
    python tools/check_site.py _site      (the same, on a site that is already built)

Each check builds a small case by hand and asserts what a page or a feed must say. The build itself also refuses to
run when the real data breaks these rules (stoodfast.check_bounds, check_in_use, build.check_unique_ids).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "site"))

import build  # noqa: E402
import contribute  # noqa: E402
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
    """Each row of the proven-errors table is checked against its own result, not any bound in the file."""
    stoodfast.check_in_use()
    rows = stoodfast.IN_USE_PROVEN
    i = next(k for k, r in enumerate(rows) if r[0] == ("cooper-jacob", "table", 3))
    try:
        stoodfast.IN_USE_PROVEN = rows[:i] + [rows[i][:5] + ("2.002%",) + rows[i][6:]] + rows[i + 1:]
        check("a row carrying another row's bound is refused", refuses(stoodfast.check_in_use))
    finally:
        stoodfast.IN_USE_PROVEN = rows


def workflow():
    """The push-mode referee base resets every path the referee judges, so a push is judged on all it adds."""
    yml = (ROOT / ".github" / "workflows" / "rejudge.yml").read_text()
    m = re.search(r'JUDGED="([^"]+)"', yml)
    judged = set(m.group(1).split()) if m else set()
    try:
        from nullius import ledger as referee
        want = {p.rstrip("/") for p in (referee.LIBRARY_SPECS, referee.LIBRARY_CONNECTIONS, referee.LIBRARY_REVIEWS)}
        want.add("ledger")
    except ImportError:
        want = {"ledger", "library/specs", "library/connections.jsonl", "library/reviews"}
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
    beta_count = home_html.count('class="beta"')
    check("home shows BETA once", beta_count == 1, f"count={beta_count}")
    check("home has Start here section", 'id="start-here"' in home_html)
    check("home distinguishes the two proven counts",
          "library formulas with a proven error bound" in home_html
          and "published everyday formulas whose quoted accuracy was audited" in home_html)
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
    check("proven-claims table has rows for all IN_USE_PROVEN entries", len(inuse_rows) == len(stoodfast.IN_USE_PROVEN))
    check("every proven-claims row links to specific library entry or proof script",
          all("<a " in r and 'class="inuse-detail"' in r and f'href="{stoodfast.PROOFS}"' not in r for r in inuse_rows))
    check("proven-claims table has field and verdict filters",
          'id="inuse-field"' in inuse_html and 'id="inuse-verdict"' in inuse_html)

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
    check("accuracy: no everyday formula is exact", F.accuracy(base)["status"] == "exact")
    for status, want in ((library.UNCONFIRMED, F.REPORTED), (library.MACHINE_CHECKED, library.MACHINE_CHECKED)):
        lab = {**base, "most_exact_formula": best, "proven_error_bound": {"proven": True, "bound": 2e-4},
               "provenance": {"claim_status": status, "lab": "Some Lab", "source": "javascript:alert(1)",
                              "lean": {"present": True, "compiled_by_stoodfast": "It builds."}}}
        acc = F.accuracy(lab)
        check(f"accuracy: a lab's report is never proven or exact ({status})", acc["status"] == want and acc["value"] is None)
        check("accuracy: an unsafe source is never the evidence link", str(acc["evidence_url"]).startswith("https://"))
    check("accuracy: every status is one of the five allowed", len(F.STATUSES) == 5 and "proven" in F.STATUSES)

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
    for cid, fid in stoodfast.IN_USE_LIBRARY.items():
        check(f"audited claim {cid} is in published-claims.json", cid in claim_ids)
        check(f"audited claim {cid} names a library formula", fid in out, fid)
    check("every special relation is for a mapped claim", set(stoodfast.IN_USE_RELATION) <= set(stoodfast.IN_USE_LIBRARY))
    rows = F.audited_for("colebrook-friction-factor")
    check("Colebrook lists Swamee-Jain and Haaland with their proven worst errors",
          {r["claim_id"] for r in rows} == {"colebrook-swamee-jain", "colebrook-haaland"}
          and all(r["proven_worst_error"]["status"] == "proven" and r["proven_worst_error"]["percent_text"].startswith("<= ")
                  and r["claim_quoted"] and r["verdict"] for r in rows), str(rows)[:300])
    er = json.loads((ROOT / "site" / "errata.json").read_text())
    check("errata.json: every correction says what happened, what it affected and how it was fixed",
          bool(er.get("errata")) and all(e.get(k) for e in er["errata"]
                                         for k in ("id", "date", "title", "what_happened", "affected", "correction", "commit_url"))
          and all(str(e["commit_url"]).startswith("https://github.com/mark-hallam/nullius-ledger/commit/") for e in er["errata"]))
    def strict_json(o):
        try:
            json.dumps(o, allow_nan=False, default=str)
            return True
        except ValueError:
            return False
    not_strict = sorted(k for k, v in out.items() if not strict_json(v))
    check("every formula record is strict JSON (no Infinity or NaN)", not not_strict, ", ".join(not_strict[:5]))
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
        home = (site / "index.html").read_text()
        check("home page still renders its sections", 'id="start-here"' in home and home.count("</html>") == 1)


def main():
    for f in (proven_bounds, certificates, referee_text, pure_form_checks, tuned_marks, tuned_numbers, baselines,
              unique_ids, record_times, reviews, in_use_table, workflow, map_script, live_certificates, r7_design_checks,
              ai_science_watch, lab_claims, findable_site):
        f()
    if FAILED:
        print("site checks failed:\n  " + "\n  ".join(FAILED))
        sys.exit(1)
    print("site checks: all passed")


if __name__ == "__main__":
    main()
