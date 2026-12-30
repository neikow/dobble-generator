import { hide, refresh, sendPicture, show, showError, showSignedOut } from "./live.js";

// Select two cards to highlight the symbol they share.
const main = document.querySelector("main");
const match = document.getElementById("match");
let deck = main.querySelector(".cards").dataset.deck;
let picked = []; // card numbers

main.addEventListener("click", event => {
  const number = event.target.closest(".card")?.dataset.card;
  if (!number) return;
  picked = picked.includes(number) ? picked.filter(n => n !== number) : [...picked.slice(-1), number];
  showMatch();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") clear();
});
main.addEventListener("refreshed", () => {
  const current = main.querySelector(".cards").dataset.deck;
  if (current === deck) return showMatch();
  deck = current; // the cards were shuffled
  clear();
});

function clear() {
  picked = [];
  showMatch();
}

function showMatch() {
  main.querySelectorAll(".hit").forEach(g => g.classList.remove("hit"));
  for (const card of main.querySelectorAll(".card")) {
    card.setAttribute("aria-pressed", picked.includes(card.dataset.card));
    card.classList.remove("dim");
  }
  match.hidden = !picked.length;
  if (picked.length === 1) match.textContent = `Card ${picked[0]} picked. Pick another one.`;
  if (picked.length < 2) return;
  const cards = picked.map(number => main.querySelector(`.card[data-card="${number}"]`));
  const [first, second] = cards.map(card => [...card.querySelectorAll("g")]);
  const shared = first.filter(a => second.some(b => b.dataset.symbol === a.dataset.symbol));
  const numbers = shared.map(g => g.dataset.symbol);
  [...first, ...second].forEach(g => g.classList.toggle("hit", numbers.includes(g.dataset.symbol)));
  cards.forEach(card => card.classList.add("dim"));
  const names = shared.map(g => `#${g.dataset.symbol} ${g.dataset.name}`.trim());
  match.textContent = `Cards ${picked.join(" and ")} share ${names.join(", ")}`;
}

// --- The back of the cards ---

let uploading = false;

main.addEventListener("click", event => {
  if (uploading && event.target.matches(".picker")) event.preventDefault();
});
main.addEventListener("change", async event => {
  const picker = event.target;
  if (!picker.matches(".picker") || !picker.files.length || uploading) return;
  uploading = true;
  const [file] = picker.files;
  picker.value = ""; // so the same file can be chosen again
  show("Uploading…");
  const error = await sendPicture(main.querySelector(".print").dataset.back, file);
  uploading = false;
  await refresh();
  if (error) showError(`${file.name}: ${error}`);
  else hide();
});

// --- Printing: say what the PDF will contain before it is made ---

let asked = 0;

async function showPlan() {
  const form = document.getElementById("print");
  const number = ++asked;
  const custom = form.elements.paper.value === "custom";
  for (const field of form.querySelectorAll(".custom")) {
    field.hidden = !custom;
    field.querySelector("input").disabled = !custom; // hidden fields must not block the export
  }
  let text, failed = false;
  try {
    const url = `${main.querySelector(".print").dataset.plan}?${new URLSearchParams(new FormData(form))}`;
    const response = await fetch(url, { cache: "no-store" });
    if (response.redirected) return showSignedOut();
    const plan = await response.json();
    failed = !response.ok;
    text = failed ? plan.error : describe(plan);
  } catch {
    failed = true;
    text = "Can't reach the server. Check your connection.";
  }
  if (number !== asked) return; // the settings changed meanwhile
  const line = document.getElementById("plan");
  line.textContent = text;
  line.classList.toggle("error", failed);
}

function describe({ per_sheet, sheets, back, missing }) {
  const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const parts = [`${count(per_sheet, "card")} per sheet, ${count(sheets, "sheet")}.`];
  parts.push(back ? "Print on both sides, flipped on the long edge." : "No back image: fronts only.");
  if (missing) parts.push(`${count(missing, "photo")} missing: numbered colors are printed instead.`);
  return parts.join(" ");
}

main.addEventListener("input", event => {
  if (event.target.closest("#print")) showPlan();
});
main.addEventListener("refreshed", showPlan);
showPlan();
