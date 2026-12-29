import { hide, hold, refresh, release, show, showError, showSignedOut } from "./live.js";

// Listeners sit on <main> rather than on each slot: updates add, move and remove slots.
const main = document.querySelector("main");
const urls = document.getElementById("slots").dataset;

// --- Photos: uploaded one at a time ---

let uploading = false;

main.addEventListener("click", event => {
  if (uploading && event.target.matches(".picker")) event.preventDefault();
});
main.addEventListener("change", event => {
  if (event.target.matches(".picker")) uploadAll([...event.target.files], event.target);
});

async function uploadAll(files, picker) {
  if (!files.length || uploading) return;
  uploading = true;
  const slot = picker.dataset.slot;
  picker.value = ""; // so the same file can be chosen again
  const failed = [];
  for (const [i, file] of files.entries()) {
    show(files.length > 1 ? `Uploading ${i + 1} of ${files.length}…` : "Uploading…");
    const error = await send(file, slot);
    if (error) failed.push(`${file.name}: ${error}`);
  }
  uploading = false;
  await refresh();
  if (!failed.length) return hide();
  const added = files.length - failed.length;
  showError(added ? [`${added} of ${files.length} photos added.`, ...failed] : failed);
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

// --- Ideas: each is saved as soon as its field is left ---

const saving = new Set();

main.addEventListener("change", event => {
  if (event.target.matches(".idea")) startSaving(event.target);
});
main.addEventListener("keydown", event => {
  if (!event.target.matches(".idea") || event.key !== "Enter" || event.isComposing) return;
  event.preventDefault();
  const ideas = [...main.querySelectorAll(".idea")];
  const next = ideas[ideas.indexOf(event.target) + 1];
  event.target.blur();
  if (next?.checkVisibility()) next.focus();
});

function startSaving(input) {
  const job = saveIdea(input).finally(() => saving.delete(job));
  saving.add(job);
}

// Call before moving slots: a half-typed idea would otherwise end up in the wrong one.
async function saveAllIdeas() {
  for (const input of main.querySelectorAll(".idea")) {
    if (input.value !== input.defaultValue) startSaving(input);
  }
  await Promise.allSettled(saving);
  return !main.querySelector(".idea.failed");
}

async function saveIdea(input) {
  const number = input.closest("li").dataset.slot;
  const typed = input.value;
  let saved = false;
  try {
    const body = new URLSearchParams({ idea: typed });
    const response = await fetch(input.dataset.url, { method: "POST", body, keepalive: true });
    saved = response.ok;
    if (saved) {
      const { idea } = await response.json();
      if (input.value === typed) input.value = idea; // unless they typed on meanwhile
      input.defaultValue = idea;
    }
  } catch { /* offline: reported below */ }
  input.classList.toggle("failed", !saved);
  input.classList.toggle("saved", saved);
  if (!saved) showError(`The idea for #${number} was not saved. Check your connection, or reload the page to sign in.`);
}

// --- Categories ---

main.addEventListener("change", async event => {
  const select = event.target;
  if (!select.matches(".move")) return;
  const category = select.value;
  select.selectedIndex = 0;
  select.blur();
  move(select.closest("li"), category);
});

// "Add a slot" brings in the first blank slot, ready for typing.
main.addEventListener("click", async event => {
  const button = event.target.closest(".add");
  if (!button) return;
  const blank = [...main.querySelectorAll("#blank li")].find(li => !li.querySelector(".idea").value.trim());
  if (!blank) return showError("No blank slot is left. Move one from another category instead.");
  const { slot } = blank.dataset;
  if (await move(blank, button.closest(".category").dataset.category)) {
    main.querySelector(`li[data-slot="${slot}"] .idea`)?.focus();
  }
});

// --- Drag a slot onto another in its category to swap them, or anywhere in another
// category to move it there. Pointer events work for both mouse and touch, unlike the
// browser's own drag and drop. ---

main.addEventListener("pointerdown", event => {
  const thumb = event.target.closest(".thumb");
  const canDrag = event.pointerType === "mouse" || event.target.closest(".handle");
  if (thumb && canDrag && event.isPrimary && event.button === 0) drag(thumb, event);
});

function drag(thumb, start) {
  const source = thumb.closest("li");
  const listeners = new AbortController();
  let { clientX: x, clientY: y } = start;
  let ghost = null, target = null, frame = 0;
  hold();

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
    if (drop && target) {
      if (target.matches(".category")) move(source, target.dataset.category);
      else swap(source, target);
    }
    release();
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

// Returns whether the change was made.
async function change(action, fields) {
  if (!(await saveAllIdeas())) return false;
  let status = 0;
  try {
    const response = await fetch(urls[action], { method: "POST", body: new URLSearchParams(fields) });
    status = response.status;
  } catch { /* offline: reported below */ }
  if (status === 401) return showSignedOut(), false;
  if (status === 200 || status === 409) await refresh();
  if (status === 409) showError("Nothing was moved: someone else changed this at the same moment.");
  else if (status !== 200) showError("Nothing was moved. Try again.");
  return status === 200;
}
