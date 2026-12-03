"""Loopback MCP service and owner-only Scout dashboard behind Tailscale Serve."""
import html
import os
import secrets
from datetime import datetime
from urllib.parse import parse_qs

import uvicorn
from mcp.server.fastmcp import FastMCP
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse

import store

mcp = FastMCP("Scout", stateless_http=True, json_response=True)


@mcp.tool()
def set_interest(interest: str, enabled: bool = True) -> list[str]:
    """Watch or remove a birding interest for the selected location. Scout currently collects bird outings."""
    return store.interest(interest, enabled)


@mcp.tool()
def set_location(city: str) -> str:
    """Select a home city for the dashboard and digest. get_dashboard lists configured cities."""
    return store.set_location(city)


@mcp.tool()
def get_dashboard() -> dict:
    """Read Scout's private interests, dated matches, source links and current scan status."""
    return store.dashboard()


@mcp.tool()
def find_outings(query: str = "") -> list[dict]:
    """Find upcoming matching outings. Optionally narrow by title or place."""
    return [e for e in store.events() if e["state"] != "dismissed" and
            query.casefold() in (e["title"]+" "+e["venue"]).casefold()]


@mcp.tool()
def set_outing_state(event_id: str, state: str) -> str:
    """Save or dismiss an outing returned by find_outings, or clear its state with an empty string."""
    return store.mark(event_id, state)


def esc(text):
    return html.escape(str(text), quote=True)


@mcp.custom_route("/", methods=["GET"])
async def home(request):
    data = store.dashboard()
    city = data["location"]
    choices = "".join(f'<option {"selected" if name == city else ""}>{esc(name)}</option>' for name in data["available_locations"])
    rows = []
    for e in data["events"]:
        date = datetime.fromisoformat(e["starts"]).strftime("%a, %b %-d, %Y · %-I:%M %p")
        links = " · ".join(f'<a href="{esc(url)}">{esc(source)}</a>' for source,url in e["links"].items())
        buttons = ('<button name="state" value="">Restore</button>' if e["state"] == "dismissed" else
                   '<button name="state" value="">Unsave</button>' if e["state"] == "saved" else
                   '<button name="state" value="saved">Save</button><button name="state" value="dismissed">Dismiss</button>')
        row = f"""<article><small>{esc(date)} local time</small><h3>{esc(e['title'])}</h3>
        <p>{esc(e['venue'])} · {esc(e['reason'])}</p><p>{links}</p>
        <form method="post" action="/state"><input type="hidden" name="id" value="{esc(e['id'])}">{buttons}</form></article>"""
        rows.append((e["state"],row))
    def section(label, state, empty):
        content = "".join(row for tag,row in rows if tag==state) or f"<p>{empty}</p>"
        return f"<section><h2>{label}</h2>{content}</section>"
    terms = "".join(f'<form method="post" action="/interest"><input type="hidden" name="remove" value="{esc(t)}">{esc(t)} <button>Remove</button></form>' for t in data["interests"])
    sources = "".join(f"<li>{esc(s['name'])} · {esc(s['status'])} · {esc(s['checked'])}</li>" for s in data["sources"])
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Scout · Local outings</title><style>
    *{{box-sizing:border-box}}body{{margin:0;background:#f5f6ef;color:#1c332a;font:17px/1.5 system-ui,sans-serif}}
    header{{background:#194537;color:white;padding:2.5rem max(5vw,calc((100vw - 950px)/2))}}h1{{font: bold 4rem/1 Georgia;margin:0}}
    main{{max-width:1000px;margin:auto;padding:1rem 5vw 4rem}}article{{background:white;border-left:4px solid #638369;padding:1rem 1.4rem;margin:.8rem 0}}
    h2,h3,p{{margin:.55rem 0}}h2{{margin-top:1.8rem}}button,input{{font:inherit;padding:.35rem .7rem;margin:.25rem .25rem .25rem 0}}
    a{{color:#125c45}}small{{color:#40594d}}details{{margin-top:1.5rem}}</style>
    <header><h1>Scout</h1>{esc(city) if city else "Local outings"}</header><main>
    <h2>Home location</h2><form method="post" action="/location"><label>City <select required name="city"><option value="">Choose a city</option>{choices}</select></label> <button>Save location</button></form>
    {section("Upcoming matches","","No upcoming matches for your interests.")}
    {section("Saved outings","saved","No saved outings yet.")}
    <details><summary>Dismissed outings</summary>{''.join(r for tag,r in rows if tag=='dismissed') or 'No dismissed outings.'}</details>
    <h2>Your interests</h2>{terms}<form method="post" action="/interest">
    <label>Birding activity or venue <input name="interest" required maxlength="150"></label><button>Watch</button></form>
    <details><summary>Calendar sources</summary><ul>{sources}</ul></details></main></html>""")


@mcp.custom_route("/location", methods=["POST"])
@mcp.custom_route("/interest", methods=["POST"])
@mcp.custom_route("/state", methods=["POST"])
async def change(request):
    fields = parse_qs((await request.body()).decode(), keep_blank_values=True)
    try:
        if request.url.path == "/location":
            store.set_location(fields["city"][0])
        elif request.url.path == "/state":
            store.mark(fields["id"][0], fields["state"][0])
        elif "remove" in fields:
            store.interest(fields["remove"][0], False)
        else:
            store.interest(fields["interest"][0], True)
    except (ValueError,KeyError):
        return PlainTextResponse("Invalid change",status_code=400)
    return RedirectResponse("/",status_code=303)


class Access(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path.rstrip("/") == "/mcp":
            valid = secrets.compare_digest(request.headers.get("authorization","").encode(),
                                           ("Bearer "+os.environ["SCOUT_TOKEN"]).encode())
        else:
            host = os.environ["SCOUT_HOST"]
            valid = (request.headers.get("host") == host and
                     request.headers.get("tailscale-user-login","") == os.environ["SCOUT_LOGIN"] and
                     (request.method=="GET" or request.headers.get("origin")=="https://"+host))
        if not valid:
            return PlainTextResponse("Scout requires owner access.",status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response


if __name__ == "__main__":
    app = mcp.streamable_http_app()
    app.add_middleware(Access)
    uvicorn.run(app, host="127.0.0.1", port=4764, access_log=False)
