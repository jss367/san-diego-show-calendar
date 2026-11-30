"use strict";
const $ = id => document.getElementById(id);
const clean = name => name.normalize("NFKD").replace(/\p{M}/gu, "").trim().toLowerCase().replace(/\s+/g, " ");
const data = window.concertCalendar;
const storeKey = "san-diego-show-calendar.artists";
let onlyMine = false;
let limit = 30;

function element(tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  return node;
}

function showRow(show, matches) {
  const row = element("article", "");
  row.className = "show";
  const date = new Date(show.day + "T12:00:00");
  const stamp = element("time", date.toLocaleDateString("en-US", {month:"short"}));
  stamp.dateTime = show.day;
  stamp.className = "date";
  stamp.append(element("b", String(date.getDate())), element("span", date.getFullYear()));
  const info = element("div", "");
  info.append(element("h3", show.title));
  const localTime = show.time && new Date(show.day + "T" + show.time).toLocaleTimeString("en-US", {hour:"numeric", minute:"2-digit"});
  info.append(element("p", [show.venue, show.city, localTime].filter(Boolean).join(" · ")));
  if (matches.length) info.append(element("p", "Your artists: " + matches.join(", ")));
  for (const [label, url] of Object.entries(show.links)) {
    if (!/^https?:\/\//i.test(url)) continue;
    const a = element("a", label);
    a.href = url;
    info.append(a);
  }
  row.append(stamp, info);
  return row;
}

function render() {
  const artists = new Set($("artists").value.split(/\n/).map(clean).filter(Boolean));
  const today = new Intl.DateTimeFormat("en-CA", {timeZone:"America/Los_Angeles", year:"numeric", month:"2-digit", day:"2-digit"}).format(new Date());
  const results = [];
  for (const show of data.shows) {
    if (show.day < today || ($("venue").value && show.venue !== $("venue").value)) continue;
    const matches = show.artists.filter(name => artists.has(clean(name)));
    if (!onlyMine || matches.length) results.push({show, matches});
  }
  $("all").setAttribute("aria-pressed", String(!onlyMine));
  $("favorites").setAttribute("aria-pressed", String(onlyMine));
  $("count").textContent = results.length + (results.length === 1 ? " show" : " shows");
  $("results").replaceChildren(...results.slice(0, limit).map(({show,matches}) => showRow(show, matches)));
  if (!results.length) $("results").append(element("p", onlyMine && !artists.size ? "Add a favorite artist to see their upcoming shows." : "No upcoming shows match these filters."));
  $("more").hidden = results.length <= limit;
}

function init() {
  if (!data) { $("results").textContent = "Calendar data could not be loaded. Reload to try again."; return; }
  try { $("artists").value = localStorage.getItem(storeKey) || ""; } catch { $("storage").textContent = "Favorites apply to this visit."; }
  onlyMine = Boolean($("artists").value.trim());
  for (const venue of [...new Set(data.shows.map(s => s.venue).filter(Boolean))].sort())
    $("venue").add(new Option(venue, venue));
  $("sources").textContent = Object.entries(data.sources).map(([name,n]) => name + (n === null ? " (unavailable)" : "")).join(" · ");
  $("updated").textContent = "Calendar updated " + data.updated + ".";
  $("artists").oninput = () => {
    try { localStorage.setItem(storeKey, $("artists").value); } catch { $("storage").textContent = "Favorites apply to this visit."; }
    onlyMine = Boolean($("artists").value.trim()); limit = 30; render();
  };
  $("import").onclick = () => $("artist-file").click();
  $("artist-file").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    try {
      const names = new Map();
      const existing = $("artists").value.split(/\r?\n/);
      const incoming = (await file.text()).split(/\r?\n/);
      for (const name of [...existing, ...incoming]) {
        const key = clean(name);
        if (key && !names.has(key)) names.set(key, name.trim());
      }
      $("artists").value = [...names.values()].join("\n");
      $("artists").dispatchEvent(new Event("input"));
      $("import-status").textContent = names.size + " artists in your list.";
    } catch {
      $("import-status").textContent = "Could not read the file. Try a plain text file.";
    } finally {
      event.target.value = "";
    }
  };
  $("venue").onchange = () => { limit = 30; render(); };
  for (const id of ["all","favorites"]) $(id).onclick = () => { onlyMine = id === "favorites"; limit = 30; render(); };
  $("more").onclick = () => { limit += 30; render(); };
  render();
}
init();
