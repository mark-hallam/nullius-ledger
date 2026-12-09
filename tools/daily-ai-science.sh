#!/bin/zsh -l
# Refresh Stoodfast's "AI in science" feed and publish it. Run daily (launchd on the maintainer's machine).
# Publishing goes through the repository's leak guard (pre-push hook); nothing else is changed.
set -e
cd "$(dirname "$0")/.."
git pull --quiet --ff-only
python3 tools/ai_science.py
if ! git diff --quiet -- site/ai-science.json; then
  git add site/ai-science.json
  git commit --quiet -m "AI in science: daily update" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
  git push --quiet
fi
