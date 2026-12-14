#!/usr/bin/env python3
"""Add a batch of audits of published everyday formulas to site/published-claims.json. Standard library only.

    python3 tools/import_audits.py <site-entries.json> <results.json>

site-entries.json: the entries to publish, in the shape of the file's own entries (written by the batch's
build script). results.json: the batch's results, for its labelling rule ("label_rule"), its section names
("sections") and its description and method ("_about", "method"). Nothing is typed here: every entry, the rule and
the names are copied as they are. An entry is refused unless an independent checker opened its sources
("source_check": "independently checked"), unless it is two-sided (0 < witness <= bound), and if its id is taken.
The entries already in the file are written back unchanged, byte for byte.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_rule  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "site" / "published-claims.json"
EVIDENCE = "https://github.com/mark-hallam/nullius/blob/main/docs/findings/published-claims/batch-{b}/"
ABOUT_KINDS = (" Every entry that quotes or bounds an error has 'error_kind': whether its error is relative "
               "(approx/exact - 1) or absolute (approx - exact), following the claim it tests; for an absolute error "
               "'proven_upper_bound' bounds |approx - exact|. Its 'category' is its label, 'judged' holds the numbers "
               "behind the label of each of its claims, and both are derived by code from 'label_rule', as is every "
               "verdict sentence (a lower bound printed rounded down, a ceiling rounded up). Where an entry stores "
               "several results, 'headline_result' names the one its top-level bounds are copied from. A certified "
               "constant has a value and no error, and so no label. Later batches are described under 'batches'.")


def main(entries_path: str, results_path: str) -> None:
    raw = FILE.read_text()
    data = json.loads(raw)
    if json.dumps(data, indent=1, ensure_ascii=False) + "\n" != raw:
        raise SystemExit("site/published-claims.json is not in its own format (indent 1); refusing to rewrite it")
    entries = json.loads(Path(entries_path).read_text())
    results = json.loads(Path(results_path).read_text())
    proven = {f["id"]: f for f in results["formulas"]}
    batches = sorted({str(e.get("batch")) for e in entries})
    if len(batches) != 1:
        raise SystemExit(f"the entries name more than one batch: {batches}")
    batch = batches[0]
    # importing a batch again replaces that batch's entries (and only those): an id held by another batch is refused
    data["formulas"] = [f for f in data["formulas"] if str(f.get("batch")) != batch]
    have = {f["id"] for f in data["formulas"]}
    added = []
    for e in entries:
        fid = e.get("id")
        if fid in have:
            raise SystemExit(f"{fid}: the id is already in site/published-claims.json")
        if e.get("source_check") != "independently checked":
            raise SystemExit(f"{fid}: not independently checked; only checked entries are published")
        w, b = e.get("witness_lower_bound"), e.get("proven_upper_bound")
        if not (isinstance(w, float) and isinstance(b, float) and 0 < w <= b):
            raise SystemExit(f"{fid}: not a two-sided result (witness {w}, bound {b})")
        ref = proven.get(fid) or {}
        for k in ("witness_lower_bound", "proven_upper_bound", "category", "verdict", "error_kind"):
            if ref.get(k) != e.get(k):
                raise SystemExit(f"{fid}: its {k} differs between the entries file and the results file")
        if e["error_kind"] not in ("relative", "absolute"):
            raise SystemExit(f"{fid}: error_kind {e['error_kind']!r}")
        # a sentence that still carries a placeholder for one of the entry's own numbers ({W:path}, {B:path}) gets
        # that number, rounded the right way (a lower bound down, a ceiling up); nothing else in the entry is touched
        e = audit_rule.fill_all(e)
        if audit_rule.unfilled(e):
            raise SystemExit(f"{fid}: a sentence carries a placeholder that its stored numbers do not fill")
        # the published sentence of a claim is its verdict sentence; the remark kept with the claim's numbers is the
        # one that sentence ends with, so that the sentence can be written again from the stored numbers alone
        # Then every sentence is written again from the stored numbers by the site's own copy of the rule's wording
        # (tools/audit_rule.py: explain), which rounds every 'at least' figure down, the excess over the quoted
        # figure included.
        tail = e["verdict"][len(e["category"]) + 2:]
        lead_at = next((i for i, v in enumerate(e["verdicts"]) if v["why"] == tail), None)
        if not e["verdict"].startswith(e["category"] + ": "):
            raise SystemExit(f"{fid}: its verdict does not start with its label")
        for it, v in zip(e["judged"], e["verdicts"]):
            kind = it.get("kind", e["error_kind"])
            if it.get("q") is None:
                remark = v["why"]
            else:
                cut = v["why"].find(". ")
                remark = ""
                while cut != -1:                              # the remark is what follows the generated part
                    cand = v["why"][cut + 2:]
                    if audit_rule.explain({**it, "detail": cand}, kind) == v["why"]:
                        remark = cand
                        break
                    cut = v["why"].find(". ", cut + 1)
            if audit_rule.explain({**it, "detail": remark}, kind) != v["why"]:
                raise SystemExit(f"{fid}: the verdict sentence of {it.get('claim', '')[:60]!r} is not the one its "
                                 "stored numbers give")
            if remark:
                it["detail"] = remark
            else:
                it.pop("detail", None)
            v["why"] = audit_rule.explain(it, kind)
        if lead_at is not None:                               # else the entry's own summary of its claims, kept as written
            e["verdict"] = f"{e['category']}: {e['verdicts'][lead_at]['why']}"
        have.add(fid)
        added.append(e)
    out = {k: v for k, v in data.items() if k != "formulas"}
    if ABOUT_KINDS not in out.get("_about", ""):             # the file's own description: not every error is relative now
        out["_about"] = out.get("_about", "") + ABOUT_KINDS
    out["label_rule"] = results["label_rule"]
    out.setdefault("areas", {}).update({s["area"]: s["name"] for s in results["sections"]
                                        if any(e["area"] == s["area"] for e in added)})
    out.setdefault("batches", {})[batch] = {
        "about": results["_about"], "method": results["method"], "entries": len(added),
        "source_check": "independently checked",
        "results": EVIDENCE.format(b=batch) + "results.json",
        "script": EVIDENCE.format(b=batch) + f"prove_published{batch}.py"}
    out["formulas"] = data["formulas"] + added
    FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"added {len(added)} entries of batch {batch}; the file now holds {len(out['formulas'])}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(sys.argv[1], sys.argv[2])
