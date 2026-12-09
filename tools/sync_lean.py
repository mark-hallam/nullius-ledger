"""Copy the Lean link index from the Stoodfast Lean libraries into the site, pinned to the published commit.
Run after the Lean repository is pushed:  python3 tools/sync_lean.py ~/code/stoodfast-lean"""
import json, subprocess, sys
from pathlib import Path

lean = Path(sys.argv[1]).expanduser()
commit = subprocess.run(["git", "-C", str(lean), "rev-parse", "origin/main"], capture_output=True, text=True,
                        check=True).stdout.strip()
d = json.loads((lean / "docs" / "links.json").read_text())
keep = {k: d[k] for k in ("generated", "theorem_count", "lean_files", "ledger_specs_linked", "ledger_specs_total")}
keep["repository"] = "https://github.com/mark-hallam/stoodfast-lean"
keep["commit"] = commit
keep["specs"] = {s["spec"]: {"best_kind": s.get("best_kind"), "links": [
    {k: l.get(k) for k in ("lean_file", "theorems", "kind", "proved", "assumed", "not_proved")}
    for l in s.get("links", []) if l.get("theorems_checked", True)]} for s in d["specs"]}
out = Path(__file__).resolve().parent.parent / "site" / "lean-links.json"
out.write_text(json.dumps(keep, indent=1, ensure_ascii=False) + "\n")
print(f"{len(keep['specs'])} specs linked, {keep['theorem_count']} theorems, commit {commit[:10]} -> {out}")
