"""Refresh birding sources and deliver new matches through the local Omni hub."""
import hashlib
import json
import os
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup
from store import BIRD, db, events, now, outing

BASE = "https://aroundsd.events"
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "Scout/1.0 (personal San Diego event calendar)"


def get(url, **params):
    response = SESSION.get(url, params=params, timeout=20)
    response.raise_for_status()
    return response


def around():
    tree = ET.fromstring(get(BASE+"/sitemap.xml").content)
    urls = {node.text for node in tree.findall(".//{*}loc") if node.text and
            node.text.startswith(BASE+"/events/") and BIRD.search(node.text.replace("-"," "))}
    browse = BeautifulSoup(get(BASE+"/browse").content, "html.parser")
    for link in browse.select('a[href^="/events/"]'):
        if BIRD.search(link.get_text(" ", strip=True)):
            urls.add(BASE+link["href"])
    for url in sorted(urls):
        page = BeautifulSoup(get(url).content, "html.parser")
        for tag in page.select('script[type="application/ld+json"]'):
            data = json.loads(tag.get_text())
            for item in data if isinstance(data,list) else data.get("@graph",[data]):
                if item.get("@type") != "Event" or "Cancelled" in item.get("eventStatus",""):
                    continue
                yield outing("AroundSD", url, item.get("startDate"), (item.get("location") or {}).get("name",""),
                             item["name"], item.get("description",""))


def ucsd():
    page = 1
    while page:
        data = get("https://calendar.ucsd.edu/api/2/events", keyword="birding", days=90, pp=100, page=page).json()
        for record in data["events"]:
            e = record["event"]
            if e.get("status") != "live":
                continue
            for instance in e["event_instances"]:
                yield outing("UC San Diego", e["localist_url"], instance["event_instance"]["start"],
                             e.get("location_name") or "", e["title"], e.get("description_text") or "")
        page = data["page"].get("next_page")


def refresh():
    successes = 0
    for source, read in [("AroundSD",around),("UC San Diego",ucsd)]:
        try:
            rows = [row for row in read() if row]
            with db() as con:
                con.execute("DELETE FROM listings WHERE source=?", (source,))
                con.executemany("INSERT OR REPLACE INTO listings VALUES(?,?,?,?,?,?,?)",rows)
            status = f"{len(rows)} upcoming listings"
            successes += 1
        except (requests.RequestException, ValueError, KeyError, ET.ParseError) as error:
            status = f"Refresh failed ({type(error).__name__}); retaining last successful scan"
        with db() as con:
            con.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?)", (source,now(),status))
        print(source, status, flush=True)
    if not successes:
        raise RuntimeError("All Scout sources failed")
    for e in events():
        if not e["interests"] or e["state"] == "dismissed":
            continue
        with db() as con:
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
