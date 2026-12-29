// The settings window of the replay chart: what you can change, and the looks you can start from.
// Everything you change shows on the chart right away. Cancel puts it back.

const BLACK = "#000000";
// A colour that is null follows the journal's dark or light mode
const JOURNAL_LOOK = {
  previousClose: false, body: true, bodyUp: null, bodyDown: null, border: false, borderUp: null, borderDown: null,
  wick: true, wickUp: null, wickDown: null,
  title: true, values: true, change: true, volume: false, dayChange: false, sides: false, shade: 0,
  price: "both", priceColor: null, countdown: true, dayClose: false, extremes: false,
  weekday: true, date: "us", hours: 24, keepLeft: false, smooth: true,
  background: null, grid: "both", gridColor: null, mouse: null, text: null, textSize: 12, top: 9, bottom: 9, right: 16,
  sound: true, volumeOf: 50, tone: "Bell", orders: true, reverse: true, preview: false,
  positionText: "money", bracketText: "money", marks: true, markText: false, wide: true, side: "right",
  alertLines: true, alertColor: "#d9982b", alertSound: true, alertVolume: 50, alertPause: true, hideMessages: true,
  breaks: false, breakColor: "#3f6fd0", asia: "#6a4bf0", london: "#6a4bf0", am: "#d9982b", lunch: "#8c889f", pm: "#d9982b",
};
// Gray canvas, light blue and gray candles with black edges, no grid
const TRADINGVIEW_LOOK = {
  ...JOURNAL_LOOK, bodyUp: "#bbd9fb", bodyDown: "#787b86", border: true, borderUp: BLACK, borderDown: BLACK, wickUp: BLACK, wickDown: BLACK,
  values: false, change: false, background: "#dbdbdb", grid: "none", text: "#6a6d78", mouse: "#787b86", priceColor: "#d6404e",
  date: "eu", top: 10, bottom: 8, right: 10, tone: "Alarm", london: "#81b88b", am: "#e8a35c", lunch: "#8b93a5", pm: "#e8a35c", asia: "#8b93a5",
};
const LOOKS = { TradingView: TRADINGVIEW_LOOK, "Journal colors": JOURNAL_LOOK };

// Every line of the window: [kind, key, name, more]. "colors" sits on the same line as its box
const SETTINGS = {
  Symbol: [
    ["title", "Candles"],
    ["check", "previousClose", "Color candles based on the previous close"],
    ["check", "body", "Body", { colors: ["bodyUp", "bodyDown"] }],
    ["check", "border", "Borders", { colors: ["borderUp", "borderDown"] }],
    ["check", "wick", "Wick", { colors: ["wickUp", "wickDown"] }],
    ["note", "The first color is for candles that go up, the second for candles that go down. All times are New York time."],
  ],
  "Status line": [
    ["title", "Text on top of the chart"],
    ["check", "title", "Title"],
    ["check", "values", "Chart values: open, high, low, close"],
    ["check", "change", "Bar change values"],
    ["check", "volume", "Volume"],
    ["check", "dayChange", "Last day change values"],
    ["check", "sides", "Buy and sell buttons on the chart"],
    ["range", "shade", "Background"],
  ],
  "Scales and lines": [
    ["title", "Price scale"],
    ["pick", "price", "Current price", { options: { both: "Value and line", value: "Value", line: "Line", none: "Hidden" }, colors: ["priceColor"] }],
    ["check", "countdown", "Time left in this candle"],
    ["check", "dayClose", "Previous day close"],
    ["check", "extremes", "High and low of what you see"],
    ["title", "Time scale"],
    ["check", "weekday", "Day of the week on labels"],
    ["pick", "date", "Date format", { options: { us: "Sep 29", eu: "29 Sep '26", iso: "2026-09-29" } }],
    ["pick", "hours", "Time format", { number: true, options: { 24: "24 hours", 12: "12 hours" } }],
    ["check", "keepLeft", "Keep the left edge when you change the candle size"],
    ["title", "Animations"],
    ["check", "smooth", "Smooth zoom and scroll"],
  ],
  Canvas: [
    ["title", "Chart"],
    ["color", "background", "Background"],
    ["pick", "grid", "Grid lines", { options: { both: "Both", up: "Vertical", across: "Horizontal", none: "None" }, colors: ["gridColor"] }],
    ["color", "mouse", "Crosshair"],
    ["title", "Scales"],
    ["pick", "textSize", "Text", { number: true, options: { 10: "10", 11: "11", 12: "12", 13: "13", 14: "14", 16: "16" }, colors: ["text"] }],
    ["title", "Margins"],
    ["number", "top", "Top", { unit: "%", most: 40 }],
    ["number", "bottom", "Bottom", { unit: "%", most: 40 }],
    ["number", "right", "Right", { unit: "candles", most: 100 }],
  ],
  Trading: [
    ["check", "sound", "Sound when an order gets filled"],
    ["range", "volumeOf", "Volume"],
    ["pick", "tone", "Sound", { options: { Bell: "Bell", Click: "Click", Alarm: "Alarm clock" }, listen: true }],
    ["title", "Appearance"],
    ["check", "orders", "Positions and orders"],
    ["check", "reverse", "Reverse position button"],
    ["check", "preview", "Show a market order on the chart before you send it"],
    ["pick", "positionText", "Profit of a position", { options: { money: "Money", points: "Points", none: "Hidden" } }],
    ["pick", "bracketText", "Stop loss and take profit", { options: { money: "Money", points: "Points", none: "Hidden" } }],
    ["check", "marks", "Marks where you got in and out"],
    ["check", "markText", "Text at those marks"],
    ["check", "wide", "Lines across the whole chart"],
    ["pick", "side", "Order and position labels", { options: { left: "Left", center: "Center", right: "Right" } }],
  ],
  Alerts: [
    ["title", "Lines"],
    ["check", "alertLines", "Alert lines", { colors: ["alertColor"] }],
    ["title", "When an alert goes off"],
    ["check", "alertPause", "Pause the replay"],
    ["check", "alertSound", "Play a sound"],
    ["range", "alertVolume", "Volume"],
    ["check", "hideMessages", "Hide messages after a few seconds"],
    ["note", "Right-click the chart to add an alert at that price."],
  ],
  Events: [
    ["title", "On the chart"],
    ["check", "breaks", "Session breaks: a line at 18:00", { colors: ["breakColor"] }],
    ["check", "smt", "SMT divergences"],
    ["check", "opens", "Opening prices: WO, NYM, 8:30, 9:30"],
    ["check", "sessions", "Session boxes"],
    ["title", "Session box colors"],
    ["color", "asia", "Asia"], ["color", "london", "London"], ["color", "am", "AM"], ["color", "lunch", "Lunch"], ["color", "pm", "PM"],
  ],
};

// ---------- Sounds, made by the browser itself ----------

let speaker = null;
function playSound(tone, volume) {
  if (!volume) return;
  try {
    speaker = speaker || new AudioContext();
    speaker.resume();
    // Each sound is a few notes: [start, length, pitch]
    const notes = { Bell: [[0, 0.5, 880], [0.12, 0.6, 1320]], Click: [[0, 0.05, 1500]],
      Alarm: [0, 0.12, 0.24, 0.5, 0.62, 0.74].map((start) => [start, 0.08, 1760]) }[tone];
    for (const [start, length, pitch] of notes) {
      const [note, loudness, from] = [speaker.createOscillator(), speaker.createGain(), speaker.currentTime + start];
      note.type = tone === "Alarm" ? "square" : "sine";
      note.frequency.value = pitch;
      loudness.gain.setValueAtTime(volume / 100 * (tone === "Alarm" ? 0.12 : 0.4), from);
      loudness.gain.exponentialRampToValueAtTime(0.0001, from + length);
      note.connect(loudness).connect(speaker.destination);
      note.start(from);
      note.stop(from + length);
    }
  } catch { /* No sound on this computer. The message still shows */ }
}

// ---------- The window ----------

// "picks" holds every choice. "shownColor" tells which colour is used now, "change" redraws the chart,
// "done" saves, and "account" is the Account tab: {fill(), changed(), start()}
function settingsWindow(box, picks, { shownColor, change, done, account }) {
  const find = (selector) => box.querySelector(selector);
  const [tabs, pages, error] = [find(".settings-tabs"), find(".settings-pages"), find(".settings-error")];
  let before = "";

  const element = (name, more = {}, ...inside) => {
    const made = Object.assign(document.createElement(name), more);
    made.append(...inside);
    return made;
  };
  const set = (key, value) => { picks[key] = value; change(); };

  function colorField(key, name) {
    const field = element("input", { type: "color", value: shownColor(key), title: name });
    field.setAttribute("aria-label", name);
    field.oninput = () => set(key, field.value);
    return field;
  }

  function row([kind, key, name, more = {}]) {
    if (kind === "title") return element("h3", { textContent: key });
    if (kind === "note") return element("p", { className: "hint", textContent: key });
    const colors = (kind === "color" ? [key] : more.colors || []).map((color, i, list) =>
      colorField(color, list.length > 1 ? `${name}, ${i ? "down" : "up"}` : `${name} color`));
    const line = element("div", { className: "setting" });
    if (kind === "color") return line.append(element("span", { textContent: name }), ...colors), line;

    let field;
    if (kind === "pick") {
      field = element("select", {}, ...Object.entries(more.options).map(([value, text]) => new Option(text, value)));
      field.value = picks[key];
      field.onchange = () => {
        set(key, more.number ? Number(field.value) : field.value);
        if (more.listen) playSound(picks.tone, picks.volumeOf);
      };
    } else if (kind === "check") {
      field = element("input", { type: "checkbox", checked: picks[key] });
      field.onchange = () => set(key, field.checked);
    } else {
      field = element("input", { type: kind, min: 0, max: more.most || 100, value: picks[key] });
      field.oninput = () => { if (field.value !== "" && field.checkValidity()) set(key, Number(field.value)); };
      if (kind === "range") field.onchange = () => { if (key !== "shade") playSound(picks.tone, picks[key]); };
    }
    const label = element("label", { className: kind === "check" ? "check" : "" });
    label.append(...(kind === "check" ? [field, name] : [element("span", { textContent: name }), field]));
    line.append(label, ...(more.unit ? [element("span", { textContent: more.unit })] : []), ...colors);
    return line;
  }

  function fill() {  // Makes every page again, for example after you pick another look
    for (const page of pages.querySelectorAll("[data-made]")) {
      page.replaceChildren(...SETTINGS[page.dataset.tab].map(row));
    }
  }
  function open(tab) {
    for (const button of tabs.children) button.setAttribute("aria-selected", button.dataset.tab === tab);
    for (const page of pages.children) page.hidden = page.dataset.tab !== tab;
    tabs.querySelector("[aria-selected=true]").scrollIntoView({ block: "nearest", inline: "nearest" });  // On a phone the tabs are in one long row
    pages.scrollTop = 0;
  }

  for (const name of Object.keys(SETTINGS)) {
    const page = element("div", { hidden: true });
    page.dataset.tab = name;
    page.dataset.made = "";
    pages.lastElementChild.before(page);  // The Account tab comes last
  }
  for (const page of pages.children) {
    page.setAttribute("role", "tabpanel");
    page.setAttribute("aria-label", page.dataset.tab);
    const button = element("button", { type: "button", textContent: page.dataset.tab });
    button.dataset.tab = page.dataset.tab;
    button.setAttribute("role", "tab");
    button.onclick = () => open(page.dataset.tab);
    tabs.append(button);
  }

  const template = find(".settings-look");
  function fillLooks() {
    template.replaceChildren(new Option("Template", ""), ...Object.keys(LOOKS).map((name) => new Option(name)),
      ...(picks.myLook ? [new Option("My template")] : []), new Option("Save this as my template", "save"));
  }
  template.onchange = () => {
    if (template.value === "save") picks.myLook = Object.fromEntries(Object.keys(JOURNAL_LOOK).map((key) => [key, picks[key]]));
    else Object.assign(picks, template.value === "My template" ? picks.myLook : LOOKS[template.value]);
    change();
    fill();
    fillLooks();
  };

  function cancel() {
    const old = JSON.parse(before);
    for (const key of Object.keys(picks)) if (!(key in old)) delete picks[key];
    Object.assign(picks, old);
    change();
    box.close();
  }
  async function finish(always) {
    const problem = always || account.changed() ? await account.start() : "";
    error.textContent = problem;
    if (problem) return open("Account");
    done();
    box.close();
  }
  find(".settings-ok").onclick = () => finish(false);
  find(".settings-cancel").onclick = find(".settings-close").onclick = cancel;
  find(".settings-fresh").onclick = () => finish(true);
  box.addEventListener("cancel", (event) => { event.preventDefault(); cancel(); });

  return (tab = "Symbol") => {
    before = JSON.stringify(picks);
    error.textContent = "";
    fill();
    fillLooks();
    account.fill();
    box.showModal();
    open(tab);
  };
}
