"use strict";
(() => {
  const repo = "https://api.github.com/repos/jss367/concert-calendar-favorites";
  const file = repo + "/contents/artists.json";
  const prefix = storeKey + ".private.";
  const editor = $("artists");
  const status = message => { $("sync-status").textContent = message; };
  let token = "";
  let busy = false;
  let baseline = [];
  let syncedOnce = false;

  function names(lines) {
    const result = new Map();
    for (const line of lines) {
      if (line.trim()) result.set(clean(line), line.trim());
    }
    return result;
  }

  function applyEdits(base, local, remote) {
    const previous = names(base);
    const edited = names(local);
    const merged = names(remote);
    for (const key of previous.keys()) if (!edited.has(key)) merged.delete(key);
    for (const [key, name] of edited) {
      if (previous.get(key) !== name) merged.set(key, name);
    }
    return [...merged.values()];
  }

  async function api(url, options = {}) {
    return fetch(url, {...options, cache:"no-store", redirect:"error", credentials:"omit",
      headers:{Authorization:"Bearer " + token, Accept:"application/vnd.github+json",
        "Content-Type":"application/json"}});
  }

  function check(response) {
    if (!response.ok) throw new Error("GitHub returned " + response.status + ". Check the token, repository selection, and Contents permission.");
  }

  function view() {
    $("sync-form").hidden = Boolean(token);
    $("disconnect").hidden = !token;
    $("sync-now").hidden = !token;
    $("storage").textContent = token ? "Local copy with private GitHub sync." : "Saved only in this browser.";
  }

  async function sync() {
    if (!token || busy) return;
    busy = true;
    $("disconnect").disabled = $("sync-now").disabled = true;
    status("Syncing favorites…");
    try {
      const meta = await api(repo);
      check(meta);
      const info = await meta.json();
      if (info.private !== true || info.id !== 1477474480) throw new Error("The configured private repository could not be verified.");
      const startText = editor.value;
      const local = startText.split("\n");
      for (let attempt = 0; attempt < 4; attempt++) {
        const response = await api(file);
        let remote = [], sha;
        if (response.status !== 404) {
          check(response);
          const entry = await response.json();
          sha = entry.sha;
          const bytes = Uint8Array.from(atob(entry.content), c => c.charCodeAt(0));
          remote = JSON.parse(new TextDecoder().decode(bytes));
          if (!Array.isArray(remote) || remote.some(n => typeof n !== "string")) throw new Error("The private artist file has an unexpected format.");
        }
        const merged = applyEdits(baseline, local, remote);
        if (JSON.stringify(merged) !== JSON.stringify(remote)) {
          const bytes = new TextEncoder().encode(JSON.stringify(merged, null, 2) + "\n");
          const content = btoa(Array.from(bytes, b => String.fromCharCode(b)).join(""));
          const saved = await api(file, {method:"PUT", body:JSON.stringify({message:"Update favorites", content, sha})});
          if ([409,422].includes(saved.status) && attempt < 3) continue;
          check(saved);
        }
        const editedDuringSync = editor.value !== startText;
        const current = editedDuringSync ? applyEdits(local, editor.value.split("\n"), merged) : merged;
        baseline = merged;
        syncedOnce = true;
        const text = current.join("\n");
        if (editor.value !== text) {
          editor.value = text;
          editor.dispatchEvent(new Event("input"));
        }
        localStorage.setItem(prefix+"base", JSON.stringify(merged));
        status(editedDuringSync ? "Local changes waiting to sync." : "Favorites synced.");
        return;
      }
    } catch (error) {
      status("Sync incomplete. " + error.message);
    } finally {
      busy = false;
      $("disconnect").disabled = $("sync-now").disabled = false;
    }
  }

  function refresh() {
    if (document.visibilityState === "visible" && document.activeElement !== editor) sync();
  }

  $("sync-form").onsubmit = async event => {
    event.preventDefault();
    token = $("sync-token").value.trim();
    if (!token) return;
    $("sync-token").value = "";
    view();
    await sync();
    if (!syncedOnce) { token = ""; view(); return; }
    try {
      ($("remember-token").checked ? localStorage : sessionStorage).setItem(prefix+"token", token);
    } catch { status("Connected for this visit."); }
  };
  $("disconnect").onclick = () => {
    token = "";
    syncedOnce = false;
    baseline = [];
    for (const storage of [localStorage, sessionStorage]) storage.removeItem(prefix+"token");
    localStorage.removeItem(prefix+"base");
    view();
    status("Disconnected.");
  };
  $("sync-now").onclick = sync;
  editor.addEventListener("input", () => { if (token) status("Local changes waiting to sync."); });
  editor.addEventListener("change", sync);
  window.addEventListener("focus", sync);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
  setInterval(refresh, 60000);
  try {
    token = sessionStorage.getItem(prefix+"token") || localStorage.getItem(prefix+"token") || "";
    baseline = JSON.parse(localStorage.getItem(prefix+"base") || "[]");
  } catch { baseline = []; }
  view();
  if (token) sync();
})();
