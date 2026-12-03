# Scout

[Scout](scout/README.md) is a private local outings service for Omni. It monitors calendars in the city you select and stores interests on the owner’s Linux host, matches birding activities, and reports new outings to the daily digest.

## San Diego Show Calendar

Visit the [San Diego Show Calendar](https://jss367.github.io/scout/) or open `site/index.html` locally. Enter favorite artists one per line to filter the current lineup, including supporting acts. Use **Import artist list (.txt)** to add a plain text file with one name per line. The browser reads it locally and merges it with your existing favorites. By default the list stays in this browser profile. For cross-device use, open **Private sync** on each computer. Create a fine-grained token restricted to the separate private repository named in the form, with Contents read and write access. Connect to merge existing favorites. Use **Save and sync** after editing. Connected tabs refresh on return and periodically. **Remember on this device** stores that restricted token in local browser storage until disconnected or expired. Clearing the connection keeps the local artist list. The snapshot covers the San Diego area within 30 miles of downtown.

## Host on GitHub Pages

1. Copy the contents of this project into a repository on its `main` branch. Include the hidden `.github/workflows/pages.yml` file.
2. In the repository's **Settings → Pages**, set **Source** to **GitHub Actions**.
3. Open **Actions → Refresh and publish show calendar → Run workflow**. The deployment job shows the site URL.

The workflow rebuilds daily and on pushes to main. It collects public listings from Music Box, Belly Up Presents, Whistle Stop and Songkick's San Diego metro calendar. For Ticketmaster coverage, add an Actions secret named `TICKETMASTER_API_KEY`. The page shows its last refresh date and identifies unavailable sources. Its artist filter searches listings already collected in the regional calendar.

## Refresh locally

Install the dependencies with `python3 -m pip install -r requirements.txt`, then run `python3 build_calendar.py`. Reload the page to see the new snapshot.

For a city-specific search that also checks each named artist's tour calendar, run `python3 concert_finder.py "San Diego" "The James Hunter Six" --state CA --radius 30`.

Stage photograph from [Unsplash](https://images.unsplash.com/photo-1470229722913-7c0e2dbbafd3).
