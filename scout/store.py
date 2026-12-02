"""Private Scout data and occurrence matching."""
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Los_Angeles")
BIRD = re.compile(r"\b(?:birding|bird[ -]?watch(?:ing|ers?)?|bird walks?|bird counts?)\b", re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS interests(term TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS listings(source TEXT, url TEXT, starts TEXT, venue TEXT, title TEXT,
 reason TEXT, occurrence TEXT, PRIMARY KEY(source,url,starts));
CREATE TABLE IF NOT EXISTS saved(occurrence TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS delivered(occurrence TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY, checked TEXT, status TEXT);
"""


@contextmanager
def db():
    root = Path(os.environ.get("SCOUT_DATA", "~/.local/share/scout")).expanduser()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    con = sqlite3.connect(root / "scout.sqlite3", timeout=15)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.executescript(SCHEMA)
            yield con
    finally:
        con.close()


def now():
    return datetime.now(ZONE).isoformat(timespec="minutes")


def interests():
    with db() as con:
        return [r[0] for r in con.execute("SELECT term FROM interests ORDER BY term")]


def interest(term, enabled):
    term = term.strip()
    if not 1 <= len(term) <= 150:
        raise ValueError("Enter an interest between 1 and 150 characters.")
    with db() as con:
        if enabled:
            con.execute("INSERT OR IGNORE INTO interests VALUES(?)", (term,))
        else:
            con.execute("DELETE FROM interests WHERE term=?", (term,))
    return interests()


def outing(source, url, start, venue, title, description):
    match = BIRD.search(title) or BIRD.search(description)
    if not match or not start or not url.startswith("https://"):
        return
    stamp = datetime.fromisoformat(start.replace("Z","+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=ZONE)
    stamp = stamp.astimezone(ZONE).isoformat(timespec="minutes")
    if stamp < now():
        return
    slug = lambda s: re.sub(r"[^a-z0-9]+","-",s.casefold()).strip("-")
    # These organizers use different titles for the same named walk series.
    series = "wander-the-wetlands" if "wander the wetlands" in title.casefold() else slug(title)
    key = f"{stamp}/{slug(venue)}/{series}"
    return (source, url, stamp, venue, title, match[0], key)


def matches(term, listing):
    text = " ".join(listing[key] for key in ("title", "venue", "reason")).casefold()
    term = term.casefold()
    if re.fullmatch(r"(?:guided )?(?:bird walks?|birding(?: outings?)?|bird[ -]?watching)", term):
        return True
    return term in text or (term in ("bird count", "bird counts") and "bird count" in text)


def events():
    terms = interests()
    result = {}
    with db() as con:
        rows = con.execute("""SELECT l.*,coalesce(s.value,'') AS state FROM listings l
            LEFT JOIN saved s USING(occurrence) WHERE starts >= ? ORDER BY starts,source DESC,title""",(now(),))
        for row in rows:
            r = dict(row)
            matching = [t for t in terms if matches(t, r)]
            if not matching and r["state"] != "saved":
                continue
            entry = result.setdefault(r["occurrence"], dict(id=r["occurrence"], title=r["title"], starts=r["starts"],
                venue=r["venue"], reason=f"Listing mentions “{r['reason']}”.", interests=matching, state=r["state"], links={}))
            entry["links"][r["source"]] = r["url"]
    return list(result.values())


def mark(event_id, state):
    if state not in ("saved","dismissed",""):
        raise ValueError("Use saved, dismissed, or an empty string.")
    with db() as con:
        if not con.execute("SELECT 1 FROM listings WHERE occurrence=?", (event_id,)).fetchone():
            raise ValueError("Unknown outing.")
        con.execute("INSERT OR REPLACE INTO saved VALUES(?,?)", (event_id,state))
    return state


def dashboard():
    with db() as con:
        sources = [dict(r) for r in con.execute("SELECT * FROM sources ORDER BY name")]
    return dict(interests=interests(), events=events(), sources=sources)
