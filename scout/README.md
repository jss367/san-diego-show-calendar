# Scout

Scout finds upcoming bird outings in your selected city. Choose **Home location** on the dashboard or ask Omni to set your location. The selection is stored in your private SQLite database. New installations start with no city selected. The owner's dashboard and Omni share a SQLite database under `~/.local/share/scout`. Only the application code belongs in the repository.

The dashboard shows local times, matching language, organizer links, saved outings, and source health. Omni can call `set_location`, `set_interest`, `find_outings`, `set_outing_state`, and `get_dashboard`. The first release covers birding. Interests may also narrow the birding listings by title or venue. The existing concert calendar has its own storage.

## Calendar coverage

The bundled catalog includes Atlanta, Austin, and San Diego. To add a location, create `~/.config/scout/calendars.json` on the host with the same format as the [bundled catalog](calendars.json). Each entry supplies a display name, an IANA time zone, and a list of calendar sources. Each source has a display name, a reader type (`eventsignal` or `localist`), and the HTTPS base URL of a calendar covering that area. A local entry overrides a bundled entry of the same name.

Changing the location switches the dashboard immediately. The next scan refreshes the selected area. Interests follow you; cached listings, saved outings and delivery history remain associated with the area where they originated.

## Running the service

Install the files in this directory under `~/.local/opt/scout` on the Omni host. Create a Python 3.12 virtual environment named `.venv` there and install `requirements.txt`. Create `~/.config/scout` with mode 0700. Store the following in mode-0600 environment files:

- `service.env` contains `SCOUT_TOKEN` (a random service-specific token), `SCOUT_HOST` (the exact HTTPS dashboard hostname and port), and `SCOUT_LOGIN` (the owner's Tailscale login).
- `refresh.env` contains `HUB_TOKEN` for the local Omni hub.

Install the units in `deploy/` under `~/.config/systemd/user/`. Run `systemctl --user daemon-reload` and enable `scout.service` and `scout-refresh.timer` with `--now`. Set up a private Tailscale Serve HTTPS listener pointing to `http://127.0.0.1:4764`. Scout relies on Tailscale Serve to supply its authenticated user header; keep the backend on loopback.

Register the service as `scout` in Omni's private services registry using HTTP transport, URL `http://127.0.0.1:4764/mcp`, and an `authorization` header with `Bearer` and the service token. Reload Omni. Add an interest through the dashboard or Omni, then run `systemctl --user start scout-refresh` for the first scan.

## Refresh and delivery

The timer scans daily at 8:15 a.m. in the Linux host’s time zone and catches up after downtime. EventSignal discovery uses bird-related event names in its public sitemap and browse page. The Localist reader requests up to 90 days of keyword results. Scout checks the title and description for birding language and uses dated occurrences from the sources. It retains a source's previous results if the refresh fails.

Scout merges matching venue, start time, and normalized title, including an alias for the recurring Wander the Wetlands series. A changed title or time can produce a separate match. Saved preferences and delivery receipts persist across restarts. Every digest submission has a stable Omni deduplication key, including retries after interrupted writes.

Back up the SQLite database using SQLite's backup command or API. Keep backups private.
