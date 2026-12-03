"""Refresh birding sources and deliver new matches through the local Omni hub."""
import hashlib
import json
import os
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup
from store import BIRD, db, events, now, outing, location, calendars

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "Scout/1.0 (personal event calendar)"


def get(url, **params):
    response = SESSION.get(url, params=params, timeout=20)
    response.raise_for_status()
    return response


def around(city, calendar, source, base):
    tree = ET.fromstring(get(base+"/sitemap.xml").content)
    urls = {node.text for node in tree.findall(".//{*}loc") if node.text and
            node.text.startswith(base+"/events/") and BIRD.search(node.text.replace("-"," "))}
    browse = BeautifulSoup(get(base+"/browse").content, "html.parser")
    for link in browse.select('a[href^="/events/"]'):
        if BIRD.search(link.get_text(" ", strip=True)):
            urls.add(base+link["href"])
    for url in sorted(urls):
        page = BeautifulSoup(get(url).content, "html.parser")
        for tag in page.select('script[type="application/ld+json"]'):
            data = json.loads(tag.get_text())
            for item in data if isinstance(data,list) else data.get("@graph",[data]):
                if item.get("@type") != "Event" or "Cancelled" in item.get("eventStatus",""):
                    continue
                yield outing(city, calendar, source, url, item.get("startDate"), (item.get("location") or {}).get("name",""),
                             item["name"], item.get("description",""))


def localist(city, calendar, source, base):
    page = 1
    while page:
        data = get(base+"/api/2/events", keyword="birding", days=90, pp=100, page=page).json()
        for record in data["events"]:
            e = record["event"]
            if e.get("status") != "live":
                continue
            for instance in e["event_instances"]:
                yield outing(city, calendar, source, e["localist_url"], instance["event_instance"]["start"],
                             e.get("location_name") or "", e["title"], e.get("description_text") or "")
        page = data["page"].get("next_page")


def refresh():
    city = location()
    if not city:
        print("Select a location in Scout to start monitoring.")
        return
    calendar = calendars()[city]
    readers = {"eventsignal": around, "localist": localist}
    successes = 0
    for source, kind, base in calendar["sources"]:
        try:
            rows = [row for row in readers[kind](city, calendar, source, base.rstrip("/")) if row]
            with db() as con:
                con.execute("DELETE FROM listings WHERE source=? AND city=?", (source,city))
                con.executemany("INSERT OR REPLACE INTO listings VALUES(?,?,?,?,?,?,?,?)",rows)
            status = f"{len(rows)} upcoming listings"
            successes += 1
        except (requests.RequestException, ValueError, KeyError, ET.ParseError) as error:
            status = f"Refresh failed ({type(error).__name__}); retaining last successful scan"
        with db() as con:
            con.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?,?)", (source,now(),status,city))
        print(source, status, flush=True)
    if not successes:
        raise RuntimeError("All Scout sources failed")
    for e in events(city):
        if not e["interests"] or e["state"] == "dismissed":
            continue
        with db() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT city FROM location").fetchone()[0] != city:
                return
            if con.execute("SELECT 1 FROM delivered WHERE occurrence=?", (e["id"],)).fetchone():
                continue
            payload = {"source":"scout","urgency":"digest","title":e["title"][:300],
                       "body":f"{e['starts']} at {e['venue']}. {e['reason']} {next(iter(e['links'].values()))}",
                       "dedupe_key":"outing-"+hashlib.sha256(e["id"].encode()).hexdigest()}
            response = requests.post("http://127.0.0.1:4747/events",json=payload,timeout=20,
                headers={"Authorization":"Bearer "+os.environ["HUB_TOKEN"]})
            response.raise_for_status()
            con.execute("INSERT OR IGNORE INTO delivered VALUES(?)",(e["id"],))


if __name__ == "__main__":
    refresh()
