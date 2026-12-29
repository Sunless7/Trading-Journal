// The things you can draw on the replay chart: how each one looks, and whether your mouse is on it.
// A drawing is {type, on, color, points: [[time, price], ...]}, where "on" is the market it belongs to.
// "chart" knows where a time and a price are on the screen: chart.xOf(time) and chart.yOf(price).
const FIB_LEVELS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
const COLORS = ["#8f7cff", "#3f8fe0", "#2fae93", "#ee6f5c", "#d9982b", "#8c889f"];

const isPlan = (drawing) => drawing.type === "long" || drawing.type === "short";  // A planned trade

function spotsOf(drawing, chart) {  // Every point of a drawing as [x, y] on the screen
  const exact = drawing.type === "brush";
  return drawing.points.map(([time, price]) => [chart.xOf(time, exact), chart.yOf(price)]);
}

function handlesOf(drawing, chart) {  // The round handles you can drag
  if (drawing.type === "brush" || drawing.type === "text") return [];
  if (drawing.type === "level" || drawing.type === "alert") return [[chart.plot.width / 2, chart.yOf(drawing.points[0][1])]];
  if (drawing.type === "upright") return [[chart.xOf(drawing.points[0][0]), chart.plot.height / 2]];
  return spotsOf(drawing, chart);
}

function paintDrawing(pen, drawing, chart, look) {
  const spots = spotsOf(drawing, chart);
  const [[x1, y1], [x2, y2] = []] = spots;
  const { width, height } = chart.plot;
  const line = (ax, ay, bx, by, thick = look.selected ? 2.5 : 1.8) => {
    pen.lineWidth = thick;
    pen.beginPath();
    pen.moveTo(ax, ay);
    pen.lineTo(bx, by);
    pen.stroke();
  };
  const fill = (color, strength, left, top, wide, high) => {
    pen.globalAlpha = strength;
    pen.fillStyle = color;
    pen.fillRect(left, top, wide, high);
    pen.globalAlpha = 1;
  };
  pen.strokeStyle = pen.fillStyle = drawing.color;
  pen.setLineDash([]);
  pen.lineJoin = pen.lineCap = "round";
  pen.textAlign = "left";

  if (drawing.type === "line") line(x1, y1, x2, y2);
  if (drawing.type === "level") line(0, y1, width, y1);
  if (drawing.type === "ray") line(x1, y1, width, y1);
  if (drawing.type === "alert" && look.alerts) {
    pen.strokeStyle = pen.fillStyle = look.alerts;
    pen.setLineDash([2, 4]);
    line(0, y1, width, y1);
    pen.setLineDash([]);
    pen.fillText(`Alert at ${look.price(drawing.points[0][1])}`, 8, y1 - 9);
  }
  if (drawing.type === "upright") line(x1, 0, x1, height);

  if (drawing.type === "box") {
    const [left, top, wide, high] = [Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1)];
    fill(drawing.color, 0.18, left, top, wide, high);
    pen.strokeStyle = drawing.color;
    pen.lineWidth = look.selected ? 2 : 1.2;
    pen.strokeRect(left, top, wide, high);
  }

  if (drawing.type === "brush") {
    pen.lineWidth = look.selected ? 3 : 2.2;
    pen.beginPath();
    spots.forEach(([x, y], i) => (i ? pen.lineTo(x, y) : pen.moveTo(x, y)));
    pen.stroke();
  }

  if (drawing.type === "fib") {
    const [left, right] = [Math.min(x1, x2), Math.max(x1, x2)];
    const [start, end] = [drawing.points[0][1], drawing.points[1][1]];
    pen.setLineDash([4, 4]);
    line(x1, y1, x2, y2, 1);
    pen.setLineDash([]);
    for (const level of FIB_LEVELS) {  // 0 is where you ended, 1 is where you started, like on TradingView
      const price = end + (start - end) * level;
      const y = chart.yOf(price);
      line(left, y, right, y, level === 0.5 ? 2 : 1.2);
      pen.fillText(`${level} (${look.price(price)})`, left + 4, y - 8);
    }
    fill(drawing.color, 0.07, left, Math.min(y1, y2), right - left, Math.abs(y2 - y1));
  }

  if (isPlan(drawing)) {
    const [entry, target, stop] = drawing.points.map(([, price]) => price);
    const [yEntry, yTarget, yStop] = spots.map(([, y]) => y);
    const wide = Math.max(4, x2 - x1);
    fill(look.win, 0.2, x1, Math.min(yEntry, yTarget), wide, Math.abs(yTarget - yEntry));
    fill(look.loss, 0.2, x1, Math.min(yEntry, yStop), wide, Math.abs(yStop - yEntry));
    pen.strokeStyle = look.text;
    line(x1, yEntry, x1 + wide, yEntry, 1.4);
    const [gain, risk] = [Math.abs(target - entry), Math.abs(entry - stop)];
    const write = (text, y, color) => {
      pen.fillStyle = color;
      pen.textAlign = "center";
      pen.fillText(text, x1 + wide / 2, y);
    };
    const up = drawing.type === "long" ? -1 : 1;
    write(`Target ${look.price(gain)}, ${look.money(gain)}`, yTarget + 11 * up, look.win);
    write(`Stop ${look.price(risk)}, ${look.money(risk)}`, yStop - 11 * up, look.loss);
    write(`${risk ? (gain / risk).toFixed(2) : "–"}R`, yEntry - 10, look.text);
  }

  if (drawing.type === "text") {
    pen.font = look.bigFont;
    pen.fillStyle = drawing.color;
    pen.fillText(drawing.text, x1, y1);
    drawing.wide = pen.measureText(drawing.text).width;
    if (look.selected) line(x1, y1 + 12, x1 + drawing.wide, y1 + 12, 1.2);
    pen.font = look.font;
  }

  if (look.selected) {
    for (const [x, y] of handlesOf(drawing, chart)) {
      pen.beginPath();
      pen.arc(x, y, 5, 0, 7);
      pen.fillStyle = look.panel;
      pen.fill();
      pen.strokeStyle = drawing.color;
      pen.lineWidth = 2;
      pen.stroke();
    }
  }
}

function distanceToLine([ax, ay], [bx, by], x, y) {
  const long = (bx - ax) ** 2 + (by - ay) ** 2;
  const along = long ? Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / long)) : 0;
  return Math.hypot(x - ax - along * (bx - ax), y - ay - along * (by - ay));
}

function touches(drawing, chart, x, y) {  // Is the mouse on this drawing?
  const near = 6;
  const spots = spotsOf(drawing, chart);
  const [[x1, y1], [x2, y2] = []] = spots;
  const inside = (ax, ay, bx, by) => x >= Math.min(ax, bx) - near && x <= Math.max(ax, bx) + near
    && y >= Math.min(ay, by) - near && y <= Math.max(ay, by) + near;
  switch (drawing.type) {
    case "line": return distanceToLine(spots[0], spots[1], x, y) < near;
    case "level": case "alert": return Math.abs(y - y1) < near;
    case "ray": return Math.abs(y - y1) < near && x > x1 - near;
    case "upright": return Math.abs(x - x1) < near;
    case "box": case "fib": return inside(x1, y1, x2, y2);
    case "text": return inside(x1, y1 - 10, x1 + (drawing.wide || 40), y1 + 10);
    case "brush": return spots.some((spot, i) => i && distanceToLine(spots[i - 1], spot, x, y) < near);
    default: return inside(x1, spots[1][1], x2, spots[2][1]);
  }
}

// Moves one handle of a drawing to a new time and price
function moveHandle(drawing, handle, time, price, tick) {
  const { points } = drawing;
  if (!isPlan(drawing)) {
    points[handle] = [time, price];
    return;
  }
  // The target stays on the winning side of the entry, and the stop on the losing side
  const up = drawing.type === "long" ? 1 : -1;
  const keep = (value, from, way) => (way > 0 ? Math.max(value, from + tick) : Math.min(value, from - tick));
  if (handle === 0) {
    const limit = [points[1][1] - tick * up, points[2][1] + tick * up];
    points[0] = [Math.min(time, points[1][0] - 60), Math.max(Math.min(...limit), Math.min(Math.max(...limit), price))];
  } else {
    points[handle][1] = keep(price, points[0][1], handle === 1 ? up : -up);
    points[1][0] = points[2][0] = Math.max(time, points[0][0] + 60);
  }
}
