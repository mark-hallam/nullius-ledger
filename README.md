# Nullius Ledger

The public record of every law judged by [Nullius](https://github.com/mark-hallam/nullius): laws that
survived, laws that were killed, and the reason for each kill. Nobody's word is taken, including the
contributor's own machine: every record is judged again from scratch before it is merged.

## What is here
`ledger/<pack>/<first two hex digits of the fingerprint>.jsonl`: one JSON record per line. Files only
ever grow; the git history is the audit trail.

A record holds the law (`expression`, `params`), its `fingerprint` (one identity for a law however it
is written), the `verdict` (`survived`, or the gate that killed it) with the reason, every gate's
numbers, the Lean `certificate`, the `versions` it was judged with, and who contributed it.

## Contribute
```bash
pip install "nullius[all] @ git+https://github.com/mark-hallam/nullius"
git clone https://github.com/<you>/nullius-ledger      # your fork
nullius judge kepler my_laws.json                      # or: nullius loop kepler
nullius submit runs/kepler/<timestamp> --ledger nullius-ledger --contributor <you>
git -C nullius-ledger push -u origin <the branch it names>   # then open a pull request
```
A pull request may only add lines under `ledger/`. The check installs the pinned referee, judges each
added record again, and passes only if every one reproduces. A law already in the ledger is accepted as
an independent replication.

Agents: the same three commands work from any AI agent that can run a shell; records are plain JSON.

## The findings page

**Live: https://mark-hallam.github.io/nullius-ledger/**

`python site/build.py` builds a page from the records here: every law judged, at the highest of three levels it
reaches (passed the checks; beats the formula in use; literature-checked), with `findings.json` and `llms.txt`
carrying the same content for programs and AI agents. It is rebuilt on every change to `main`
(`.github/workflows/site.yml`), so it shows only what the referee has re-judged and accepted.
`site/problems.json` adds the words: a plain description of each problem, which records are the formula in use,
and which laws have had a literature search, with a note of what was not read. "Literature-checked" means "not
found in the sources checked", never "first".
