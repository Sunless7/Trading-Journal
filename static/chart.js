// Shows the day under your mouse (or picked with the arrow keys) on the dashboard chart
for (const chart of document.querySelectorAll(".chart")) {
  const days = [...chart.querySelectorAll(".bar")];
  const crosshair = chart.querySelector(".crosshair");
  const tooltip = chart.querySelector(".tooltip");
  const dot = chart.querySelector(".dot");
  const [title, dayLine, totalLine] = tooltip.children;
  let current = days.length;

  function show(index) {
    current = Math.max(0, Math.min(days.length - 1, index));
    const day = days[current].dataset;
    title.textContent = day.day;
    dayLine.textContent = "Day: " + day.pnl;
    totalLine.textContent = "Running total: " + day.total;
    crosshair.style.left = day.x + "%";
    dot.style.left = day.x + "%";
    dot.style.top = day.y + "%";
    crosshair.hidden = tooltip.hidden = false;

    // Keep the box inside the chart
    const middle = chart.clientWidth * day.x / 100;
    const left = middle > chart.clientWidth / 2 ? middle - tooltip.offsetWidth - 12 : middle + 12;
    tooltip.style.left = Math.max(0, left) + "px";
  }

  function hide() {
    crosshair.hidden = tooltip.hidden = true;
    const last = days[days.length - 1].dataset;
    dot.style.left = last.x + "%";
    dot.style.top = last.y + "%";
    current = days.length;
  }

  chart.addEventListener("pointermove", (event) => {
    const box = chart.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width * 100;
    let nearest = 0;
    days.forEach((day, index) => {
      if (Math.abs(day.dataset.x - x) < Math.abs(days[nearest].dataset.x - x)) nearest = index;
    });
    show(nearest);
  });
  chart.addEventListener("pointerleave", hide);
  chart.addEventListener("blur", hide);
  chart.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") show(current - 1);
    else if (event.key === "ArrowRight") show(current + 1);
    else if (event.key === "Escape") hide();
    else return;
    event.preventDefault();
  });
}
