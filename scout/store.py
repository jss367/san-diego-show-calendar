"""Private Scout data and occurrence matching."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

def calendars():
    catalog = json.loads(Path(__file__).with_name("calendars.json").read_text())
    custom = Path("~/.config/scout/calendars.json").expanduser()
    if custom.is_file():
        catalog.update(json.loads(custom.read_text()))
    return catalog


def location():
    with db() as con:
        row = con.execute("SELECT city FROM location").fetchone()
    return row[0] if row else None


def set_location(city):
    catalog = calendars()
    city = next((name for name in catalog if name.casefold() == city.strip().casefold()), None)
    if not city:
        raise ValueError("Choose a configured city: " + ", ".join(catalog))
    ZoneInfo(catalog[city]["timezone"])
    with db() as con:
        con.execute("INSERT OR REPLACE INTO location VALUES(1,?)", (city,))
    return city


BIRD = re.compile(r"\b(?:birding|bird[ -]?watch(?:ing|ers?)?|bird walks?|bird counts?)\b", re.I)
SCHEMA = """
CREATE TABLE IF NOT EXISTS interests(term TEXT PRIMARY KEY COLLATE NOCASE);
CREATE TABLE IF NOT EXISTS listings(source TEXT, url TEXT, starts TEXT, venue TEXT, title TEXT,
 reason TEXT, occurrence TEXT, city TEXT, PRIMARY KEY(city,source,url,starts));
CREATE TABLE IF NOT EXISTS saved(occurrence TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS delivered(occurrence TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS sources(name TEXT, checked TEXT, status TEXT, city TEXT, PRIMARY KEY(city,name));
CREATE TABLE IF NOT EXISTS location(id INTEGER PRIMARY KEY CHECK(id=1), city TEXT NOT NULL);
"""


@contextmanager
def db():
    root = Path(os.environ.get("SCOUT_DATA", "~/.local/share/scout")).expanduser()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    con = sqlite3.connect(root / "scout.sqlite3", timeout=15)
    con.row_factory = sqlite3.Row
    try:
        with con:
            if not con.execute("PRAGMA user_version").fetchone()[0]:
                con.execute("BEGIN IMMEDIATE")
                if not con.execute("PRAGMA user_version").fetchone()[0]:
                    legacy = con.execute("SELECT 1 FROM sqlite_master WHERE name='listings'").fetchone()
                    if legacy:
                        for table in ("sources", "listings"):
                            con.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
                    for statement in SCHEMA.split(";"):
                        if statement.strip():
                            con.execute(statement)
                    if legacy:
                        for table in ("sources", "listings"):
                            con.execute(f"INSERT INTO {table} SELECT *, 'San Diego' FROM old_{table}")
                            con.execute(f"DROP TABLE old_{table}")
                        con.execute("INSERT INTO location VALUES(1,'San Diego')")
                    con.execute("PRAGMA user_version=1")
                con.commit()
            yield con
    finally:
        con.close()


def now():
    return datetime.now(ZoneInfo("UTC")).isoformat(timespec="minutes")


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


def outing(city, calendar, source, url, start, venue, title, description):
    zone = ZoneInfo(calendar["timezone"])
    match = BIRD.search(title) or BIRD.search(description)
    if not match or not start or not url.startswith("https://"):
        return
    stamp = datetime.fromisoformat(start.replace("Z","+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=zone)
    if stamp < datetime.now(zone):
        return
    stamp = stamp.astimezone(zone).isoformat(timespec="minutes")
    slug = lambda s: re.sub(r"[^a-z0-9]+","-",s.casefold()).strip("-")
    # These organizers use different titles for the same named walk series.
    series = next((slug(alias) for alias in calendar.get("series_aliases", []) if alias in title.casefold()), slug(title))
    key = f"{stamp}/{slug(venue)}/{series}"
    # Retain the original occurrence IDs so existing saved outings and receipts survive migration.
    if not calendar.get("legacy_occurrence_ids", False):
        key = f"{city}/{key}"
    return (source, url, stamp, venue, title, match[0], key, city)


def matches(term, listing):
    text = " ".join(listing[key] for key in ("title", "venue", "reason")).casefold()
    term = term.casefold()
    if re.fullmatch(r"(?:guided )?(?:bird walks?|birding(?: outings?)?|bird[ -]?watching)", term):
        return True
    return term in text or (term in ("bird count", "bird counts") and "bird count" in text)


def events(city=None):
    city = city or location()
    terms = interests()
    result = {}
    with db() as con:
        rows = con.execute("""SELECT l.*,coalesce(s.value,'') AS state FROM listings l
            LEFT JOIN saved s USING(occurrence) WHERE city=? AND julianday(starts)>=julianday(?) ORDER BY julianday(starts),source DESC,title""",(city,now()))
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
        if not con.execute("SELECT 1 FROM listings WHERE occurrence=? AND city=(SELECT city FROM location)", (event_id,)).fetchone():
            raise ValueError("Unknown outing.")
        con.execute("INSERT OR REPLACE INTO saved VALUES(?,?)", (event_id,state))
    return state


def dashboard():
    city = location()
    with db() as con:
        sources = [dict(r) for r in con.execute("SELECT * FROM sources WHERE city=? ORDER BY name", (city,))]
    return dict(location=city, available_locations=list(calendars()), interests=interests(), events=events(city), sources=sources)
