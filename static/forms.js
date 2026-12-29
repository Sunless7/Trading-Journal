// Small helpers for the forms. Each part only runs on pages that have what it needs

// ---------- Rules: saves as soon as you tick something ----------
for (const form of document.querySelectorAll(".rule-list")) {
  let waiting = Promise.resolve();  // One at a time, so the last tick always wins
  form.addEventListener("change", () => {
    const body = new FormData(form);
    waiting = waiting.then(async () => {
      const status = form.querySelector("[role=status]");
      try {
        const answer = await fetch(form.action, {method: "POST", body, headers: {"X-Quiet": "1"}});
        if (!answer.ok) throw new Error();
        const {kept, total, streak} = await answer.json();
        status.textContent = kept === total ? "All kept" : `${kept} of ${total} kept`;
        for (const place of document.querySelectorAll("[data-streak]")) place.textContent = streak;
      } catch {
        status.textContent = "Not saved. Is the journal still running?";
      }
    });
  });
}

// On a narrow screen the squares start at the newest day
const squares = document.querySelector(".heat")?.parentElement;
if (squares) squares.scrollLeft = squares.scrollWidth;

// Click an idea to add it to your rules
document.querySelector("[data-ideas]")?.addEventListener("click", (event) => {
  if (event.target.tagName !== "BUTTON") return;
  const box = event.target.closest("form").elements.text;
  box.value = (box.value.trim() ? box.value.trimEnd() + "\n" : "") + event.target.textContent;
  event.target.hidden = true;
});

// ---------- Daily note: questions to answer ----------
const template = document.querySelector("[data-template]");
if (template) {
  const note = document.querySelector("#note");
  const update = () => { template.hidden = note.value.trim() !== ""; };
  template.addEventListener("click", () => {
    note.value = "My plan:\n\nWhat went well:\n\nWhat I would change:\n\nHow I felt:\n";
    note.focus();
    note.setSelectionRange(9, 9);
    update();
  });
  note.addEventListener("input", update);
  update();
}

// ---------- Trades: filters work as soon as you pick one ----------
const filters = document.querySelector(".filters");
filters?.addEventListener("change", (event) => {
  if (event.target.matches("select, [type=date]")) filters.requestSubmit();
});
filters?.addEventListener("submit", () => {  // Keeps empty boxes out of the address
  for (const box of filters.elements) if (box.name && !box.value) box.disabled = true;
});
addEventListener("pageshow", () => {  // They come back on when you use your browser's back button
  for (const box of filters?.elements ?? []) box.disabled = false;
});

// ---------- Trades: tick a few and change them together ----------
const bar = document.querySelector(".pick-bar");
if (bar) {
  const boxes = [...document.querySelectorAll("[data-pick]")];
  const all = document.querySelector("[data-pick-all]");
  let last = null;
  function update() {
    const picked = boxes.filter((box) => box.checked);
    bar.hidden = !picked.length;
    bar.elements.ids.value = picked.map((box) => box.dataset.pick).join(",");
    bar.querySelector("[role=status]").textContent = `${picked.length} selected`;
    all.checked = picked.length === boxes.length;
    all.indeterminate = picked.length > 0 && !all.checked;
  }
  boxes.forEach((box, index) => box.addEventListener("click", (event) => {
    if (event.shiftKey && last !== null) {  // Shift and click ticks everything in between
      for (let i = Math.min(last, index); i <= Math.max(last, index); i++) boxes[i].checked = box.checked;
    }
    last = index;
    update();
  }));
  all.addEventListener("change", () => {
    for (const box of boxes) box.checked = all.checked;
    update();
  });
  bar.querySelector("[data-clear]").addEventListener("click", () => {
    for (const box of boxes) box.checked = false;
    update();
  });
  bar.addEventListener("submit", (event) => {
    const count = bar.elements.ids.value.split(",").length;
    const action = event.submitter?.value;
    const box = bar.elements[action];
    if (action === "delete") {
      if (!confirm(`Delete ${count} trade${count === 1 ? "" : "s"}, with their screenshots? You can't undo this.`)) event.preventDefault();
    } else if (!box?.value.trim()) {
      event.preventDefault();
      box?.focus();
    }
  });
  bar.addEventListener("keydown", (event) => {  // Enter does the button next to the box you are in, never Delete
    if (event.key !== "Enter" || event.target.tagName === "BUTTON") return;
    event.preventDefault();
    bar.requestSubmit(bar.querySelector(`button[value="${event.target.name}"]`));
  });
  update();
}

// ---------- Trade form: works out the P&L of a futures trade from its prices ----------
const tradeForm = document.querySelector("[data-points]");
if (tradeForm) {
  const points = JSON.parse(tradeForm.dataset.points);
  const {symbol, side, size, entry, exit, pnl} = tradeForm.elements;
  const hint = tradeForm.querySelector("[data-pnl-hint]");
  const usual = hint.textContent;
  let filled = null;  // What was filled in for you. Your own number is never changed

  function pointValue() {  // Knows NQ, but also CME_MINI:NQ1!, NQZ2026 and NQH7
    const name = symbol.value.trim().toUpperCase().split(":").pop();
    const match = name.match(/^([A-Z0-9]+?)(?:[FGHJKMNQUVXZ]\d{1,4}|\d!)?$/);
    return points[name] ?? (match && points[match[1]]);
  }
  function workOut() {
    if (pnl.value !== "" && pnl.value !== filled) return;
    const point = pointValue();
    const ready = point && side.value && size.value > 0 && entry.value !== "" && exit.value !== "";
    if (ready) {
      const moved = (exit.value - entry.value) * (side.value === "Long" ? 1 : -1);
      pnl.value = filled = String(Math.round(moved * size.value * point * 100) / 100);
      hint.textContent = `Worked out from your prices, at $${point} a point. Take off your fees.`;
    } else if (filled !== null) {
      pnl.value = "";
      filled = null;
      hint.textContent = usual;
    }
  }
  for (const box of [symbol, side, size, entry, exit]) box.addEventListener("input", workOut);
  pnl.addEventListener("input", () => { hint.textContent = usual; });
  workOut();
}
