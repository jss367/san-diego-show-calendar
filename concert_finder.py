"""Find upcoming shows by favorite artists within a radius of a city."""
import argparse
import json
import os
import sys
import time
import math
import re
from zoneinfo import ZoneInfo

from concert_sources import (Show, VENUES, belly_shows, calendar_shows, city_center, miles,
                             normalize, tour_calendars, whistle_shows)
from requests import RequestException
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen


def fetch_page(params):
    url = "https://app.ticketmaster.com/discovery/v2/events.json?" + urlencode(params)
    for attempt in range(3):
        try:
            with urlopen(url, timeout=25) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in {429, 502, 503, 504} and attempt < 2:
                time.sleep(2 ** (attempt + 1))
                continue
            hint = " Check your Ticketmaster API key." if error.code in {401, 403} else ""
            raise RuntimeError(f"Ticketmaster returned HTTP {error.code}.{hint}") from None


def search(artists, location, key):
    shows = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for artist in artists.values():
        params = dict(location, apikey=key, keyword=artist, startDateTime=now,
                      sort="date,asc", size=100)
        page = 0
        while True:
            data = fetch_page(dict(params, page=page))
            for event in data.get("_embedded", {}).get("events", []):
                details = event.get("_embedded", {})
                if not any(normalize(a["name"]) in artists for a in details.get("attractions", [])):
                    continue
                if event.get("dates", {}).get("status", {}).get("code") == "cancelled":
                    continue
                shows[event["id"]] = event
            page += 1
            if page >= data["page"]["totalPages"]:
                break
            if page >= 10:
                print(f"Ticketmaster's 1,000-result limit truncated the search for {artist}.",
                      file=sys.stderr)
                break
    return sorted(shows.values(), key=lambda e: (
        e["dates"]["start"].get("localDate", "9999"),
        e["dates"]["start"].get("localTime", ""), e["name"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("city", help='venue city, e.g. "Los Angeles"')
    parser.add_argument("artists", nargs="*", help="artist names, quoted individually")
    parser.add_argument("--artists-file", type=Path, help="UTF-8 file with one artist per line")
    parser.add_argument("--state", help="state or province code, e.g. CA")
    parser.add_argument("--country", help="two-letter country code, e.g. US")
    parser.add_argument("--radius", type=float, default=30, metavar="MILES", help="distance from city center (default 30 miles)")
    parser.add_argument("--calendar", action="append", default=[], metavar="URL",
                        help="additional artist or venue page with structured event listings (repeatable)")
    args = parser.parse_args()
    if not math.isfinite(args.radius) or args.radius <= 0:
        parser.error("--radius must be a positive distance in miles")
    names = list(args.artists)
    if args.artists_file:
        names.extend(args.artists_file.read_text(encoding="utf-8-sig").splitlines())
    artists = {normalize(n): n.strip() for n in names if n.strip()}
    if not artists:
        parser.error("supply at least one artist or --artists-file")
    key = os.getenv("TICKETMASTER_API_KEY") or os.getenv("TM_KEY")
    center = city_center(args.city.strip(), args.state, args.country)
    today = datetime.now(ZoneInfo(center["timezone"])).date().isoformat()
    print(f"Searching within {args.radius:g} miles of {center['name']}, {center.get('admin1','')}, "
          f"{center['country_code']}.", file=sys.stderr)
    results = []
    completed = 0

    def collect(label, events):
        nonlocal completed
        try:
            results.extend(events)
            completed += 1
        except (RequestException, OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
            print(f"{label} incomplete: {error}", file=sys.stderr)

    if key:
        collect("Ticketmaster", ticketmaster_shows(artists, center, args.radius, key))
    else:
        print("Ticketmaster skipped (no API key).", file=sys.stderr)
    for name in artists.values():
        collect(f"Tour dates for {name}", artist_shows(name, artists, center, args.radius, today))
    if miles(center, *VENUES["music box","san diego"]) <= args.radius:
        collect("Music Box", calendar_shows("https://musicboxsd.com/shows/", artists, center, args.radius, "Music Box", today))
    if any(miles(center, *pos) <= args.radius for pos in VENUES.values()):
        collect("Belly Up Presents", belly_shows(artists, center, args.radius, today))
    if miles(center, *VENUES["whistle stop","san diego"]) <= args.radius:
        collect("Whistle Stop", whistle_shows(artists, today))
    for url in args.calendar:
        collect(url, calendar_shows(url, artists, center, args.radius, url, today))
    if not completed and not results:
        sys.exit("No source could be checked successfully.")
    if not results:
        print("No matching upcoming shows found in the sources checked.")
    for show in merge(results):
        when = " ".join(filter(None, [show.day, show.time]))
        print(f"{when}  {show.title} — {show.venue}, {show.city}")
        print("  Matched: " + ", ".join(sorted(show.artists)))
        for label, link in show.links.items():
            print(f"  {label}: {link}")


def artist_shows(name, artists, center, radius, today):
    urls = tour_calendars(name)
    if not urls:
        raise ValueError("no Songkick artist calendar identified through Wikidata")
    for url in urls:
        yield from calendar_shows(url, artists, center, radius, "Songkick", today)


def ticketmaster_shows(artists, center, radius, key):
    # Discovery v2 accepts a center point and radius independent of municipal boundaries.
    location = {"latlong": f"{center['latitude']},{center['longitude']}", "radius": math.ceil(radius), "unit": "miles"}
    for event in search(artists, location, key):
        start = event["dates"]["start"]
        details = event["_embedded"]
        venue = next(iter(details.get("venues", [])), {})
        coords = venue.get("location", {})
        if "latitude" in coords and "longitude" in coords and miles(center, coords["latitude"], coords["longitude"]) > radius:
            continue
        matched = {artists[normalize(a["name"])] for a in details["attractions"] if normalize(a["name"]) in artists}
        yield Show(start.get("localDate","Date TBA"), start.get("localTime","")[:5], event["name"],
                   venue.get("name",""), venue.get("city",{}).get("name",""), matched, {"Ticketmaster":event.get("url","")})


def merge(shows):
    def venue_id(name):
        return re.sub(r"[^a-z0-9]", "", normalize(name).removeprefix("the ").removesuffix(" tavern"))

    merged = []
    for show in sorted(shows, key=lambda s: (s.day, s.time or "99", s.title)):
        matches = [prior for prior in merged if prior.day == show.day and venue_id(prior.venue)
                   and venue_id(prior.venue) == venue_id(show.venue) and normalize(prior.city) == normalize(show.city)
                   and prior.artists & show.artists and (not prior.time or not show.time or prior.time == show.time)
                   and (not prior.links.keys() & show.links.keys() or prior.links == show.links)]
        if len(matches) == 1:
            matches[0].artists.update(show.artists)
            matches[0].links.update(show.links)
        else:
            merged.append(show)
    return merged


if __name__ == "__main__":
    try:
        main()
    except (RequestException, OSError, URLError, ValueError, RuntimeError) as error:
        sys.exit(f"Search failed: {error}")
