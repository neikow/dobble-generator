// Select two cards to highlight the symbol they share.
const match = document.getElementById("match");
const cards = [...document.querySelectorAll(".card")];
let picked = [];

for (const card of cards) {
  card.addEventListener("click", () => {
    picked = picked.includes(card) ? picked.filter(c => c !== card) : [...picked.slice(-1), card];
    showMatch();
  });
}
document.addEventListener("keydown", event => {
  if (event.key !== "Escape") return;
  picked = [];
  showMatch();
});

function showMatch() {
  document.querySelectorAll(".hit").forEach(g => g.classList.remove("hit"));
  for (const card of cards) {
    card.setAttribute("aria-pressed", picked.includes(card));
    card.classList.remove("dim");
  }
  match.hidden = !picked.length;
  if (picked.length === 1) match.textContent = `Card ${picked[0].dataset.card} picked. Pick another one.`;
  if (picked.length < 2) return;
  const [first, second] = picked.map(card => [...card.querySelectorAll("g")]);
  const shared = first.filter(a => second.some(b => b.dataset.symbol === a.dataset.symbol));
  const numbers = shared.map(g => g.dataset.symbol);
  [...first, ...second].forEach(g => g.classList.toggle("hit", numbers.includes(g.dataset.symbol)));
  picked.forEach(card => card.classList.add("dim"));
  const names = shared.map(g => `#${g.dataset.symbol} ${g.dataset.name}`.trim());
  match.textContent = `Cards ${picked.map(c => c.dataset.card).join(" and ")} share ${names.join(", ")}`;
}
