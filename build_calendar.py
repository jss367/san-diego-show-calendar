"""Refresh the public San Diego calendar for the static website."""
import json
import os
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from concert_finder import fetch_page, merge
from concert_sources import Show, VENUES, calendar_shows, get, miles, whistle_shows

CENTER = {"latitude": 32.71571, "longitude": -117.16472}
ZONE = ZoneInfo("America/Los_Angeles")
TODAY = datetime.now(ZONE).date()
SITE = Path(__file__).parent / "site"


def belly_calendar():
    page = BeautifulSoup(get("https://bellyup.com/shows/").content, "html.parser")
    cards = page.select(".showBox")
    if not cards:
        raise ValueError("Belly Up calendar unavailable")
    locations = {venue: city for venue, city in VENUES}
    for card in cards:
        line = card.select_one(".dateText")
        link = card.select_one('a[href*="/calendar/"]')
        if not line or not link:
            continue
        venue = line.get_text(" ", strip=True).split("|")[-1].strip()
        city = locations.get(venue.lower())
        if not city:
            continue
        month_day = line.select_one(".tw-event-date").get_text(strip=True)
        weekday = line.select_one(".tw-day-of-week").get_text(strip=True).strip(",")
        # The calendar gives the weekday, month, and day. Resolve the year within its booking horizon.
        for year in (TODAY.year, TODAY.year + 1):
            try:
                day = datetime.strptime(f"{year} {month_day}", "%Y %b %d").date()
            except ValueError:
                continue
            if day >= TODAY and day.strftime("%a") == weekday:
                names = [n.get_text(" ", strip=True) for n in card.select(".tw-artist")]
                if names:
                    yield Show(day.isoformat(), "", ", ".join(names), venue, city.title(),
                               set(names), {"Belly Up Presents": link["href"]})
                break


def ticketmaster(key):
    start = TODAY
    # Short windows avoid the API's 1,000-result pagination limit in larger cities.
    for _ in range(26):
        end = start + timedelta(days=7)
        params = dict(apikey=key, latlong="32.71571,-117.16472", radius=30, unit="miles",
                      classificationName="music", size=100, sort="date,asc",
                      localStartEndDateTime=f"{start}T00:00:00,{end-timedelta(days=1)}T23:59:59")
        for page in range(10):
            data = fetch_page(dict(params, page=page))
            for e in data.get("_embedded", {}).get("events", []):
                d = e["_embedded"]
                v = next(iter(d.get("venues", [])), {})
                start_info = e["dates"]["start"]
                if not start_info.get("localDate") or e["dates"].get("status", {}).get("code") == "cancelled":
                    continue
                names = {a["name"] for a in d.get("attractions", [])}
                yield Show(start_info["localDate"], start_info.get("localTime", "")[:5], e["name"],
                           v.get("name",""), v.get("city",{}).get("name",""), names, {"Ticketmaster":e["url"]})
            if page + 1 >= data["page"]["totalPages"]:
                break
        start = end


def main():
    today = TODAY.isoformat()
    readers = {
        "Music Box": calendar_shows("https://musicboxsd.com/shows/", None, CENTER, 30, "Music Box", today),
        "Belly Up Presents": belly_calendar(),
        "Whistle Stop": whistle_shows(None, today),
        "Songkick": calendar_shows("https://www.songkick.com/metro-areas/11086-us-san-diego", None,
                                  CENTER, 30, "Songkick", today),
    }
    key = os.environ.get("TICKETMASTER_API_KEY")
    if key:
        readers["Ticketmaster"] = ticketmaster(key)
    shows = []
    status = {}
    for label, reader in readers.items():
        try:
            rows = list(reader)
            status[label] = len(rows)
            shows.extend(rows)
        except Exception as error:
            status[label] = None
            print(label, type(error).__name__, flush=True)
        print(label, status[label], flush=True)
    if not shows:
        raise SystemExit("No listings retrieved. Keeping the previous site.")
    data = {"updated": today, "sources": status, "shows": []}
    for show in merge(shows):
        row = asdict(show)
        row["artists"] = sorted(show.artists)
        data["shows"].append(row)
    (SITE / "calendar.js").write_text("window.concertCalendar = " + json.dumps(data, ensure_ascii=True) + ";\n")


if __name__ == "__main__":
    main()
