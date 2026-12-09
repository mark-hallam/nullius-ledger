"""Collect the latest AI-driven discoveries in the sciences for Stoodfast's "AI in science" page.

    python3 tools/ai_science.py              # add new items to site/ai-science.json

An AI with web search (Claude Code, `claude -p`, signed in on this machine) lists recent results with their primary
sources. Every item is then checked here before it is kept: the source link must open, the date must be recent and
well formed, the summary must be short and in the collector's own words (no quotation), and the same result is not
kept twice. These are reports by others, linked to their evidence; the page says so.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "site" / "ai-science.json"
KEEP = 80
MAX_AGE_DAYS = 120
FIELDS = ("mathematics", "physics", "chemistry", "materials", "biology", "medicine", "astronomy", "climate",
          "computer science", "engineering", "neuroscience")
PROMPT = """Find the most significant results of the last {days} days in which AI made or substantially enabled a
scientific discovery or advance: mathematics (proofs, conjectures, new constructions), physics, chemistry, materials,
biology, medicine, astronomy, climate and other sciences. Prefer primary sources (the paper in a journal or on arXiv,
or the lab's or company's own announcement) over news stories. Only include results you have opened and read today.
Leave out products, funding news, benchmarks without a scientific result, and anything older than {days} days.
Already listed (do not repeat): {known}

Reply with a JSON array only, up to {n} items, newest first. Each item:
{{"date": "YYYY-MM-DD (publication date)", "title": "a factual title in your own words, at most 14 words, saying who
 reports or claims it ('X reports ...', 'preprint claims ...') unless independent verification is published",
 "status": "one of: Peer-reviewed, Preprint, Lean-checked, Lean-checked claim, Announcement",
 "what": "what was found and what AI did, in your own words, at most 45 words, no quotation",
 "field": "one of: {fields}", "who": "the team or organisation",
 "source_url": "the primary source", "source_name": "journal, arXiv, or organisation"}}"""


def ask(prompt: str) -> str:
    cmd = ["claude", "-p", prompt, "--output-format", "json", "--model", "claude-opus-5-5",
           "--allowedTools", "WebSearch,WebFetch"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    data = json.loads(out.stdout)
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result"))[:300])
    return data["result"]


def opens(url: str) -> bool:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "stoodfast-feed (+https://stoodfast.com)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status < 400
    except Exception:  # noqa: BLE001 - a link that does not open is not kept
        return False


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def check(item: dict, known_urls: set, known_titles: set) -> str | None:
    """Why an item is not kept, or None."""
    for k in ("date", "title", "what", "field", "who", "source_url", "source_name"):
        if not isinstance(item.get(k), str) or not item[k].strip():
            return f"missing {k}"
    try:
        d = date.fromisoformat(item["date"][:10])
    except ValueError:
        return "bad date"
    today = datetime.now(timezone.utc).date()
    if d > today or (today - d).days > MAX_AGE_DAYS:
        return "not recent"
    if not item["source_url"].startswith("https://"):
        return "not an https link"
    if item["source_url"] in known_urls or norm(item["title"]) in known_titles:
        return "already listed"
    if len(item["what"].split()) > 60 or len(item["title"].split()) > 18:
        return "too long"
    if re.search(r"[“”\"]", item["what"]):
        return "contains a quotation"
    if not opens(item["source_url"]):
        return "the source does not open"
    return None


def main() -> int:
    feed = json.loads(FEED.read_text()) if FEED.exists() else {"updated": None, "items": []}
    items = feed.get("items", [])
    urls = {x["source_url"] for x in items}
    titles = {norm(x["title"]) for x in items}
    days = 30 if items else 90
    known = "; ".join(x["title"] for x in items[:40]) or "nothing yet"
    reply = ask(PROMPT.format(days=days, known=known, n=12, fields=", ".join(FIELDS)))
    start = reply.find("[")
    found = json.JSONDecoder().raw_decode(reply[start:])[0] if start >= 0 else []
    kept, dropped = [], []
    for it in found if isinstance(found, list) else []:
        why = check(it, urls, titles) if isinstance(it, dict) else "not an item"
        if why:
            dropped.append((it.get("title", "?") if isinstance(it, dict) else "?", why))
            continue
        status = it.get("status") if it.get("status") in ("Peer-reviewed", "Preprint", "Lean-checked",
                                                            "Lean-checked claim", "Announcement") else "Reported"
        it = {k: it[k].strip() for k in ("date", "title", "what", "field", "who", "source_url", "source_name")}
        it["status"] = status
        it["collected"] = datetime.now(timezone.utc).date().isoformat()
        kept.append(it)
        urls.add(it["source_url"])
        titles.add(norm(it["title"]))
    feed["items"] = sorted(items + kept, key=lambda x: x["date"], reverse=True)[:KEEP]
    feed["updated"] = datetime.now(timezone.utc).date().isoformat()
    FEED.write_text(json.dumps(feed, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(kept)} kept, {len(dropped)} dropped")
    for t, why in dropped:
        print(f"  dropped: {t[:70]} ({why})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
