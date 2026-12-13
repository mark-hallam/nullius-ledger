#!/bin/zsh -l
# Refresh Stoodfast's "AI in science" feed and publish it. Run daily (launchd on the maintainer's machine).
# Publishing goes through the repository's leak guard (pre-push hook); nothing else is changed.
# The whole site is built from the new feed first: if the build fails, nothing is committed or pushed.
# On GitHub, the findings-page workflow re-judges every push to main before anything is deployed.
set -e
cd "$(dirname "$0")/.."
git pull --quiet --ff-only
python3 tools/ai_science.py
# The watch list's record of what it has already seen is published with the feed, so a fresh clone carries on from it.
state=tools/ai-science-watch-state.json
if ! git diff --quiet -- site/ai-science.json || [ -n "$(git status --porcelain -- "$state")" ]; then
  out="$(mktemp -d)"
  trap 'rm -rf "$out"' EXIT
  if ! python3 site/build.py "$out/_site" > "$out/build.log" 2>&1; then
    echo "site build failed with the new feed; not committing or pushing. Build output:" >&2
    tail -n 40 "$out/build.log" >&2
    exit 1
  fi
  git add site/ai-science.json "$state"
  git commit --quiet -m "AI in science: daily update" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  git push --quiet
fi
