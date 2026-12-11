#!/usr/bin/env python3
"""Checks of the site builder that would have caught each fault found in the December 2026 code review. Standard
library only; run before every build (site.yml does):

    python tools/check_site.py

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
from safety import E, readable  # noqa: E402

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


def main():
    for f in (proven_bounds, certificates, referee_text, pure_form_checks, tuned_marks, tuned_numbers, baselines,
              unique_ids, record_times, reviews, in_use_table, workflow, map_script, live_certificates):
        f()
    if FAILED:
        print("site checks failed:\n  " + "\n  ".join(FAILED))
        sys.exit(1)
    print("site checks: all passed")


if __name__ == "__main__":
    main()
