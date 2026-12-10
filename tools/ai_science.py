"""Collect the latest AI-driven discoveries in the sciences for Stoodfast's "AI in science" page.

    python3 tools/ai_science.py              # add new items to site/ai-science.json

An AI with web search (Claude Code, `claude -p`, signed in on this machine) lists recent results with their primary
sources. Every item is then checked here before it is kept: the source link must open, the date must be recent and
well formed, the summary must be short and in the collector's own words (no quotation), and the same result is not
kept twice. An item that mentions Lean must match what its source says about Lean: the source must mention Lean, and
if the source says the Lean code is still to come, the item must say it is not yet released and must not carry a
Lean-checked label. These are reports by others, linked to their evidence; the page says so.

    python3 tools/ai_science.py --check-lean # re-check the Lean wording of every item already listed (no AI, no writes)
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
 "what": "what was found and what AI did, in your own words, at most 45 words, no quotation. Say what the source
 says about Lean and no more: if it says the Lean code is still to come, write 'Lean formalisation reported; code not
 yet released' and do not use a Lean-checked status",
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


def fetch(url: str) -> str | None:
    """The source's text (tags stripped), or None if it does not open."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "stoodfast-feed (+https://stoodfast.com)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status >= 400:
                return None
            raw = r.read(4_000_000).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001 - a link that does not open is not kept
        return None
    raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw))


def opens(url: str) -> bool:
    return fetch(url) is not None


LEAN = re.compile(r"\bLean\b")
LEAN_PENDING = re.compile(r"(will be|to be|is being) (added|released|published|uploaded|made (public|available))"
                          r"|added shortly|released shortly|coming soon|forthcoming|not yet (been )?(released|public|"
                          r"available|published)", re.I)
SAYS_UNRELEASED = re.compile(r"not yet (been )?(released|public|available|published)", re.I)
LEAN_LABELS = ("Lean-checked", "Lean-checked claim")


def lean_problem(item: dict, source_text: str | None) -> str | None:
    """Why the item's Lean wording does not match its source, or None. Only items that mention Lean are checked."""
    words = " ".join(str(item.get(k, "")) for k in ("title", "what"))
    if not LEAN.search(words) and item.get("status") not in LEAN_LABELS:
        return None
    if source_text is None:
        return "the source does not open, so its Lean claim cannot be checked"
    near = [m for m in LEAN.finditer(source_text)]
    if not near:
        return "it mentions Lean but the source does not"
    pending = any(LEAN_PENDING.search(source_text[max(0, m.start() - 300):m.end() + 300]) for m in near)
    if pending:
        if item.get("status") in LEAN_LABELS:
            return "the source says the Lean code is still to come, so it cannot be labelled Lean-checked"
        if not SAYS_UNRELEASED.search(words):
            return "the source says the Lean code is still to come; the item must say it is not yet released"
    return None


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
    text = fetch(item["source_url"])
    if text is None:
        return "the source does not open"
    return lean_problem(item, text)


def check_lean_all(feed: dict) -> int:
    """Re-check the Lean wording of every listed item against its source; print each mismatch."""
    bad = 0
    for x in feed.get("items", []):
        why = lean_problem(x, fetch(x["source_url"])) if LEAN.search(x.get("title", "") + " " + x.get("what", "")) \
            or x.get("status") in LEAN_LABELS else None
        if why:
            bad += 1
            print(f"  {x['date']} {x['title'][:70]}: {why}")
    print(f"{bad} item(s) whose Lean wording does not match the source")
    return 1 if bad else 0


def main() -> int:
    feed = json.loads(FEED.read_text()) if FEED.exists() else {"updated": None, "items": []}
    if "--check-lean" in sys.argv[1:]:
        return check_lean_all(feed)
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
