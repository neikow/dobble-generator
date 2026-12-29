import "./live.js";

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
