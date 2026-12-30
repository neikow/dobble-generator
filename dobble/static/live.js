// Shared by both pages: messages, forms sent in place, and live updates.
//
// The server says when anything changed (/events). The page then fetches itself again and
// applies only the differences, so scrolling, focus and half-typed text survive.

const main = document.querySelector("main");
const notice = document.getElementById("notice");

// --- Messages: one bar at the bottom of the screen, visible wherever you scrolled ---

export function show(messages, { error = false, action = null } = {}) {
  notice.replaceChildren(...[messages].flat().map(text => {
    const line = document.createElement("p");
    line.textContent = text;
    return line;
  }));
  if (action) {
    const button = document.createElement("button");
    button.textContent = action.label;
    button.onclick = action.run;
    notice.append(button);
  }
  notice.classList.toggle("error", error);
  notice.hidden = false;
}

export function hide() {
  notice.hidden = true;
}

export function showError(messages) {
  show(messages, { error: true, action: { label: "Close", run: hide } });
}

const reload = { label: "Reload", run: () => location.reload() };

export function showSignedOut() {
  show("You were signed out. Reload the page to sign in.", { error: true, action: reload });
}

// --- Refreshing the page in place ---

let running = null, wanted = false, held = false;

export function refresh() {
  wanted = true;
  if (held) return Promise.resolve();
  running ??= run().finally(() => {
    running = null;
    if (wanted) return refresh();
  });
  return running;
}

// While something is being dragged, the page must not change under it.
export function hold() {
  held = true;
}

export function release() {
  held = false;
  if (wanted) refresh();
}

async function run() {
  while (wanted && !held) {
    wanted = false;
    let response, html;
    try {
      response = await fetch(location.pathname, { cache: "no-store" });
      html = await response.text();
    } catch {
      return; // offline: reconnecting to /events refreshes again
    }
    if (response.redirected) return showSignedOut();
    if (!response.ok) return;
    if (held) {
      wanted = true;
      return;
    }
    const next = new DOMParser().parseFromString(html, "text/html").querySelector("main");
    if (next.dataset.version !== main.dataset.version) return updateApp();
    Idiomorph.morph(main, next.innerHTML, {
      morphStyle: "innerHTML",
      callbacks: {
        beforeNodeMorphed: node => !inUse(node),
        // Whether the blank slots are unfolded is this person's choice, not the server's.
        beforeAttributeUpdated: name => name !== "open",
      },
    });
    main.dataset.revision = next.dataset.revision;
    main.dispatchEvent(new Event("refreshed"));
  }
}

// Fields holding something not sent yet, or an open menu, are left alone.
function inUse(node) {
  if (node.matches?.("textarea, input:not([type=file])")) return node.value !== node.defaultValue;
  if (!node.matches?.("select")) return false;
  return node === document.activeElement || [...node.options].some(o => o.selected !== o.defaultSelected);
}

// A new version of the app was deployed: its page needs its own scripts.
function updateApp() {
  const typing = [...main.querySelectorAll("textarea, input:not([type=file])")].some(inUse);
  if (!typing) return location.reload();
  show("The app was updated. Reload once you have finished typing.", { action: reload });
}

// --- Listening for changes, from this page or anyone else's ---

let events = null, retry = 0;

function listen() {
  clearTimeout(retry);
  events?.close();
  events = new EventSource(main.dataset.events);
  events.onmessage = event => {
    if (event.data !== main.dataset.revision) refresh();
  };
  events.onerror = () => {
    // The browser reconnects by itself, except after an error page (a restarting server).
    if (events.readyState !== EventSource.CLOSED) return;
    refresh();
    retry = setTimeout(listen, 3000);
  };
}

listen();
// Phones cut the connection of a page in the background, not always telling it.
document.addEventListener("visibilitychange", () => { if (!document.hidden) listen(); });
addEventListener("pagehide", () => events.close());
addEventListener("pageshow", event => { if (event.persisted) listen(); });

// --- Sending one picture. Returns what went wrong, or null. ---

export async function sendPicture(url, file, fields = {}) {
  const body = new FormData();
  body.append("image", file);
  for (const [name, value] of Object.entries(fields)) body.append(name, value);
  try {
    const response = await fetch(url, { method: "POST", body });
    if (response.ok) return null;
    if (response.status === 401) return "you were signed out, reload the page";
    if (response.status === 413) return "the file is too large (30 MB at most)";
    return (await response.json()).error;
  } catch {
    return "upload failed, try again";
  }
}

// --- Forms are sent in place, so the page doesn't jump back to the top ---

main.addEventListener("submit", async event => {
  const form = event.target;
  if (form.method === "get") return; // a download
  event.preventDefault();
  if (form.dataset.confirm && !confirm(form.dataset.confirm)) return;
  const body = new URLSearchParams(new FormData(form, event.submitter));
  try {
    const response = await fetch(form.action, { method: "POST", body });
    if (response.status === 401) return showSignedOut();
    if (!response.ok) return showError("That didn't work. Check what you entered and try again.");
  } catch {
    return showError("That didn't work. Check your connection and try again.");
  }
  form.reset(); // what was typed is saved: let the refresh show the result
  await refresh();
});
