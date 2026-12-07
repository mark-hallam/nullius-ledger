Records live here, one JSON object per line, in `ledger/<pack>/<first two hex digits of the fingerprint>.jsonl`.
Files only ever grow: `nullius submit` adds lines, and the check on every pull request refuses a change that edits or removes one.
