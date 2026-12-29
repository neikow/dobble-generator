const urls = document.getElementById("slots").dataset;
const notice = document.getElementById("notice");
const pickers = [...document.querySelectorAll(".picker")];
const ideas = [...document.querySelectorAll(".idea")];

// --- Messages: one bar at the bottom of the screen, visible wherever you scrolled ---

function show(messages, { error = false, action = null } = {}) {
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

const dismiss = { label: "Close", run: () => (notice.hidden = true) };

function showError(messages) {
  show(messages, { error: true, action: dismiss });
}

// --- Photos: upload one at a time, then reload to show them ---

for (const picker of pickers) {
  picker.addEventListener("change", () => uploadAll([...picker.files], picker.dataset.slot));
}

async function uploadAll(files, slot) {
  if (!files.length) return;
  pickers.forEach(picker => (picker.disabled = true));
  const failed = [];
  for (const [i, file] of files.entries()) {
    show(files.length > 1 ? `Uploading ${i + 1} of ${files.length}…` : "Uploading…");
    const error = await send(file, slot);
    if (error) failed.push(`${file.name}: ${error}`);
  }
  const added = files.length - failed.length;
  const saved = await saveAllIdeas();
  if (!failed.length && saved) return location.reload();
  pickers.forEach(picker => { picker.disabled = false; picker.value = ""; });
  if (!failed.length) return; // the unsaved idea is already reported
  if (!added) return showError(failed);
  const reload = { label: "Show them", run: () => location.reload() };
  show([`${added} of ${files.length} photos added.`, ...failed], { error: true, action: reload });
}

async function send(file, slot) {
  const body = new FormData();
  body.append("image", file);
  if (slot !== undefined) body.append("slot", slot);
  try {
    const response = await fetch(urls.upload, { method: "POST", body });
    if (response.ok) return null;
    if (response.status === 401) return "you were signed out, reload the page";
    if (response.status === 413) return "the file is too large (30 MB at most)";
    return (await response.json()).error;
  } catch {
    return "upload failed, try again";
  }
}

for (const form of document.querySelectorAll(".delete")) {
  form.addEventListener("submit", event => {
    if (!confirm("Remove this photo for everyone? Its idea stays.")) event.preventDefault();
  });
}

// --- Ideas: each is saved as soon as its field is left. One request per slot, so two
// people can fill in different slots at the same time. ---

const saving = new Set();

function startSaving(input) {
  const job = saveIdea(input).finally(() => saving.delete(job));
  saving.add(job);
}

for (const input of ideas) {
  input.addEventListener("change", () => startSaving(input));
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    const next = ideas[ideas.indexOf(input) + 1];
    input.blur();
    if (next?.checkVisibility()) next.focus();
  });
}

// Call before reloading, which would drop ideas still being typed.
async function saveAllIdeas() {
  ideas.filter(input => input.value !== input.defaultValue).forEach(startSaving);
  await Promise.allSettled(saving);
  return !document.querySelector(".idea.failed");
}

async function saveIdea(input) {
  const number = input.closest("li").dataset.slot;
  let saved = false;
  try {
    const body = new URLSearchParams({ idea: input.value });
    const response = await fetch(input.dataset.url, { method: "POST", body, keepalive: true });
    saved = response.ok;
    if (saved) input.defaultValue = (await response.json()).idea;
  } catch { /* offline: reported below */ }
  input.classList.toggle("failed", !saved);
  input.classList.toggle("saved", saved);
  if (!saved) showError(`The idea for #${number} was not saved. Check your connection, or reload the page to sign in.`);
}

// --- Categories ---

for (const form of document.querySelectorAll(".delete-category")) {
  form.addEventListener("submit", event => {
    if (!confirm("Delete this category? Its photos and ideas are kept, without a category.")) event.preventDefault();
  });
}

for (const select of document.querySelectorAll(".move")) {
  select.addEventListener("change", async () => {
    const moved = await move(select.closest("li"), select.value);
    if (!moved) select.selectedIndex = 0;
  });
}

// "Add a slot" brings in the first blank slot, ready for typing.
for (const button of document.querySelectorAll(".add")) {
  button.addEventListener("click", async () => {
    const blank = [...document.querySelectorAll("#blank li")].find(li => !li.querySelector(".idea").value.trim());
    if (!blank) return showError("No blank slot is left. Move one from another category instead.");
    sessionStorage.setItem("focus", blank.dataset.slot);
    const moved = await move(blank, button.closest(".category").dataset.category);
    if (!moved) sessionStorage.removeItem("focus");
  });
}

const added = sessionStorage.getItem("focus");
sessionStorage.removeItem("focus");
if (added) document.querySelector(`li[data-slot="${added}"] .idea`)?.focus();

// Keep the blank slots open across reloads.
const blanks = document.getElementById("blank");
if (blanks) {
  blanks.open = sessionStorage.getItem("blank") === "open";
  blanks.addEventListener("toggle", () => sessionStorage.setItem("blank", blanks.open ? "open" : ""));
}

// --- Drag a slot onto another in its category to swap them, or anywhere in another
// category to move it there. Pointer events work for both mouse and touch, unlike the
// browser's own drag and drop. ---

let busy = false;

for (const thumb of document.querySelectorAll(".thumb")) {
  thumb.addEventListener("pointerdown", event => {
    const canDrag = event.pointerType === "mouse" || event.target.closest(".handle");
    if (busy || !canDrag || !event.isPrimary || event.button !== 0) return;
    drag(thumb, event);
  });
}

function drag(thumb, start) {
  const source = thumb.closest("li");
  const listeners = new AbortController();
  let { clientX: x, clientY: y } = start;
  let ghost = null, target = null, frame = 0;
  busy = true;

  const lift = () => {
    // Not earlier: capturing would stop a plain click from opening the file picker.
    thumb.setPointerCapture(start.pointerId);
    ghost = thumb.cloneNode(true);
    ghost.classList.add("ghost");
    ghost.style.width = `${thumb.offsetWidth}px`;
    document.body.append(ghost);
    source.classList.add("dragged");
    frame = requestAnimationFrame(follow);
  };
  const follow = () => {
    // Scroll when near the top or bottom edge, faster the closer it gets.
    const edge = 90;
    if (y < edge) scrollBy(0, (y - edge) / 5);
    else if (y > innerHeight - edge) scrollBy(0, (y - innerHeight + edge) / 5);
    ghost.style.left = `${x}px`;
    ghost.style.top = `${y}px`;
    const over = findTarget(document.elementFromPoint(x, y));
    if (over !== target) {
      target?.classList.remove("target");
      target = over;
      target?.classList.add("target");
    }
    frame = requestAnimationFrame(follow);
  };
  const findTarget = element => {
    const category = element?.closest(".category") ?? null;
    if (category !== source.closest(".category")) return category;
    const slot = element?.closest("li[data-slot]") ?? null;
    return slot === source ? null : slot;
  };
  const end = drop => {
    listeners.abort();
    cancelAnimationFrame(frame);
    if (ghost) ignoreNextClick();
    ghost?.remove();
    source.classList.remove("dragged");
    target?.classList.remove("target");
    busy = false;
    if (!drop || !target) return;
    if (target.matches(".category")) move(source, target.dataset.category);
    else swap(source, target);
  };

  const on = (type, handler) => document.addEventListener(type, handler, { signal: listeners.signal });
  on("pointermove", event => {
    ({ clientX: x, clientY: y } = event);
    if (!ghost && Math.hypot(x - start.clientX, y - start.clientY) > 5) lift();
  });
  on("selectstart", event => event.preventDefault());
  on("pointerup", () => end(true));
  on("pointercancel", () => end(false));
  on("keydown", event => { if (event.key === "Escape") end(false); });
}

// Releasing the mouse after a drag also counts as a click, which would open the file picker.
function ignoreNextClick() {
  const block = event => event.preventDefault();
  const stop = () => removeEventListener("click", block, true);
  addEventListener("click", block, true);
  addEventListener("pointerdown", stop, { capture: true, once: true });
}

function swap(source, target) {
  return change("swap", {
    a: source.dataset.slot, a_image: source.dataset.image,
    b: target.dataset.slot, b_image: target.dataset.image,
  });
}

function move(slot, category) {
  return change("move", { slot: slot.dataset.slot, image: slot.dataset.image, category });
}

// Send a change to the server and reload to show it. Returns false if it failed.
async function change(action, fields) {
  if (busy) return false;
  busy = true;
  let status = 0;
  // Reloading would lose an idea that failed to save.
  if (!(await saveAllIdeas())) {
    busy = false;
    return false;
  }
  try {
    const response = await fetch(urls[action], { method: "POST", body: new URLSearchParams(fields) });
    if (response.ok) {
      location.reload();
      return true;
    }
    status = response.status;
  } catch { /* offline: reported below */ }
  busy = false;
  showError(
    status === 409 ? "Nothing was moved: someone else changed this. Reload the page to see the latest version."
    : status === 401 ? "Nothing was moved: you were signed out. Reload the page."
    : "Nothing was moved. Try again.");
  return false;
}
