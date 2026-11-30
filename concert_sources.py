"""Geography, tour dates, and venue calendar readers for concert_finder."""
import html
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import urljoin


import requests
from bs4 import BeautifulSoup

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "ConcertFinder/0.1 (personal concert calendar; https://github.com/jss367)"
REGIONS = dict(pair.split(":") for pair in (
    "AL:Alabama|AK:Alaska|AZ:Arizona|AR:Arkansas|CA:California|CO:Colorado|CT:Connecticut|DE:Delaware|"
    "DC:District of Columbia|FL:Florida|GA:Georgia|HI:Hawaii|ID:Idaho|IL:Illinois|IN:Indiana|IA:Iowa|"
    "KS:Kansas|KY:Kentucky|LA:Louisiana|ME:Maine|MD:Maryland|MA:Massachusetts|MI:Michigan|MN:Minnesota|"
    "MS:Mississippi|MO:Missouri|MT:Montana|NE:Nebraska|NV:Nevada|NH:New Hampshire|NJ:New Jersey|"
    "NM:New Mexico|NY:New York|NC:North Carolina|ND:North Dakota|OH:Ohio|OK:Oklahoma|OR:Oregon|"
    "PA:Pennsylvania|RI:Rhode Island|SC:South Carolina|SD:South Dakota|TN:Tennessee|TX:Texas|UT:Utah|"
    "VT:Vermont|VA:Virginia|WA:Washington|WV:West Virginia|WI:Wisconsin|WY:Wyoming|PR:Puerto Rico|"
    "AB:Alberta|BC:British Columbia|MB:Manitoba|NB:New Brunswick|NL:Newfoundland and Labrador|"
    "NS:Nova Scotia|NT:Northwest Territories|NU:Nunavut|ON:Ontario|PE:Prince Edward Island|"
    "QC:Quebec|SK:Saskatchewan|YT:Yukon").split("|"))


def normalize(name):
    folded = unicodedata.normalize("NFKD", name.casefold())
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


def get(url, **params):
    response = SESSION.get(url, params=params, timeout=20)
    response.raise_for_status()
    return response


def city_center(city, state, country):
    params = dict(name=city, count=100, language="en")
    if country:
        params["countryCode"] = country.upper()
    places = get("https://geocoding-api.open-meteo.com/v1/search", **params).json().get("results", [])
    region = REGIONS.get(state.upper(), state) if state else None
    for place in places:
        if normalize(place['name']) != normalize(city):
            continue
        if region and normalize(place.get('admin1', '')) != normalize(region):
            continue
        if country and place.get('country_code') != country.upper():
            continue
        return place
    raise ValueError(f"Could not locate {city} with the specified region and country.")


def miles(center, lat, lon):
    lat1, lat2 = map(math.radians, (center['latitude'], float(lat)))
    dlon = math.radians(float(lon) - center['longitude'])
    a = math.sin((lat2 - lat1) / 2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 7917.52 * math.asin(min(1, math.sqrt(a)))


@dataclass
class Show:
    day: str
    time: str
    title: str
    venue: str
    city: str
    artists: set
    links: dict


def tour_calendars(name):
    api = "https://www.wikidata.org/w/api.php"
    hits = get(api, action="wbsearchentities", search=name, language="en", format="json").json()["search"]
    ids = [hit["id"] for hit in hits if normalize(hit["label"]) == normalize(name)]
    if not ids:
        return []
    entities = get(api, action="wbgetentities", ids="|".join(ids), props="claims", format="json").json()
    ids = {claim["mainsnak"]["datavalue"]["value"] for entity in entities["entities"].values()
           for claim in entity.get("claims", {}).get("P3478", []) if "datavalue" in claim["mainsnak"]}
    if len(ids) > 1:
        raise ValueError(f"Multiple artists named {name}. Specify their page with --calendar.")
    return [f"https://www.songkick.com/artists/{value}/calendar" for value in ids]


def nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from nodes(item)
    elif isinstance(value, dict):
        yield value
        for item in value.values():
            if isinstance(item, (dict, list)):
                yield from nodes(item)


def calendar_shows(url, artists, center, radius, source, today):
    seen = set()
    while url and url not in seen:
        seen.add(url)
        response = get(url)
        soup = BeautifulSoup(response.content, "html.parser")
        found = False
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.get_text())
            except ValueError:
                continue
            for event in nodes(data):
                kinds = event.get("@type", [])
                if isinstance(kinds, str):
                    kinds = [kinds]
                if not any(t in ("MusicEvent", "Event", "Festival") for t in kinds):
                    continue
                found = True
                start = event.get("startDate") or ""
                if not start or start[:10] < today or "Cancelled" in str(event.get("eventStatus")):
                    continue
                performers = event.get("performer") or event.get("performers") or []
                if not isinstance(performers, list):
                    performers = [performers]
                names = [p.get("name","") if isinstance(p,dict) else str(p) for p in performers]
                if not names:
                    names = [event.get("name", "")]
                matched = ({n for n in names if n} if artists is None else
                           {artists[normalize(n)] for n in names if normalize(n) in artists})
                if not matched:
                    continue
                loc = event.get("location") or {}
                if not isinstance(loc, dict):
                    continue
                geo = loc.get("geo") or {}
                addr = loc.get("address") or {}
                city = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                venue_key = (normalize(loc.get("name", "")).removesuffix(" tavern"), normalize(city))
                if not geo and venue_key in VENUES:
                    lat, lon = VENUES[venue_key]
                    geo = {"latitude": lat, "longitude": lon}
                if geo.get("latitude") is None or geo.get("longitude") is None:
                    continue
                if miles(center, geo["latitude"], geo["longitude"]) > radius:
                    continue
                yield Show(start[:10], start[11:16], event.get("name", ""), loc.get("name",""), city,
                           matched, {source: urljoin(response.url, event.get("url") or response.url)})
        if not found and source != "Songkick":
            raise ValueError("No supported event markup on this calendar page")
        link = soup.select_one('a[rel~="next"]')
        url = urljoin(response.url, link["href"]) if link and link.get("href") else None


# Approximate venue positions for calendars that publish street addresses without GPS.
VENUES = {
    ("music box", "san diego"): (32.7195, -117.1685),
    ("belly up", "solana beach"): (32.9900, -117.2709),
    ("the sound", "del mar"): (32.9758, -117.2616),
    ("whistle stop", "san diego"): (32.7291, -117.1295),
}


def belly_shows(artists, center, radius, today):
    listing = BeautifulSoup(get("https://bellyup.com/shows/").content, "html.parser")
    cards = listing.select(".showBox")
    if not cards:
        raise ValueError("Calendar layout unrecognized")
    pages = set()
    for card in cards:
        if any(normalize(n.get_text(strip=True)) in artists for n in card.select(".tw-artist")):
            link = card.select_one('a[href*="/calendar/"]')
            if link:
                pages.add(link["href"])
    for page in sorted(pages):
        yield from calendar_shows(page, artists, center, radius, "Belly Up Presents", today)


def whistle_shows(artists, today):
    url = "https://whistlestopbar.com/wp-json/tribe/events/v1/events"
    page = 1
    while True:
        data = get(url, per_page=50, start_date=today, page=page).json()
        for event in data["events"]:
            title = html.unescape(event["title"])
            parts = re.split(r"\s+(?:with|w/|feat\.)\s+|\s+\+\s+|,\s*", title, flags=re.I)
            matched = (set(parts) if artists is None else
                       {artists[normalize(n)] for n in [title, *parts] if normalize(n) in artists})
            venue = event.get("venue") or {}
            if venue and "whistle stop" not in normalize(venue.get("venue","")):
                continue
            if matched and "cancelled" not in title.casefold() and event["start_date"][:10] >= today:
                yield Show(event["start_date"][:10], event["start_date"][11:16], title,
                           "Whistle Stop", "San Diego", matched, {"Whistle Stop":event["url"]})
        if page >= data["total_pages"]:
            break
        page += 1
