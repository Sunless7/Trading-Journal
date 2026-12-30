// The replay page: the chart, the buttons around it, and your practice trades.
// market.js has the rules of the market, drawings.js the shapes you can draw, and settings.js the settings window.
const desk = document.querySelector(".desk");
if (desk) startReplay(desk, JSON.parse(document.querySelector("#setup").textContent));

function startReplay(desk, setup) {
  const find = (id) => document.getElementById(id);
  const all = (selector) => [...desk.querySelectorAll(selector)];
  const { tick, point, size: barSize } = setup;

  // ----- Words and numbers -----
  const decimals = tick >= 1 ? 0 : tick === 0.1 ? 1 : 2;
  const priceText = (value) => value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  const dollars = (value) => "$" + Math.abs(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const money = (value) => (value > 0.004 ? "+" : value < -0.004 ? "-" : "") + dollars(value);
  const timeText = (time, seconds) => new Date(time * 1000).toISOString().slice(11, seconds ? 19 : 16);
  function clockText(time, seconds) {  // The same with 12 hours, if you picked that
    const text = timeText(time, seconds), hour = Number(text.slice(0, 2));
    return picks.hours === 24 ? text : `${hour % 12 || 12}${text.slice(2)} ${hour < 12 ? "AM" : "PM"}`;
  }
  const nameOf = (part) => { const format = new Intl.DateTimeFormat("en-US", { timeZone: "UTC", [part]: "short" }); return (time) => format.format(time * 1000); };
  const [weekdayOf, monthOf] = [nameOf("weekday"), nameOf("month")];
  function dayText(time) {
    const date = new Date(time * 1000), day = date.getUTCDate(), month = monthOf(time);
    const text = { us: `${month} ${day}`, eu: `${day} ${month} '${String(date.getUTCFullYear()).slice(2)}`, iso: date.toISOString().slice(0, 10) }[picks.date];
    return picks.weekday ? `${weekdayOf(time)}${picks.date === "us" ? "," : ""} ${text}` : text;
  }
  const shortContract = (feed, time) => feed.contractAt(time).replace(/, (...)\w*/, " $1");  // "H27 Mar 2027"

  let hideMessage = null;
  function say(text) {
    const box = find("message");
    box.textContent = text;
    clearTimeout(hideMessage);
    if (text && picks.hideMessages) hideMessage = setTimeout(() => { box.textContent = ""; }, 7000);
  }

  // ----- What is going on -----
  const main = new Feed(setup.market, barSize);
  let other = null;       // The market you compare with
  let moving = null;      // The candle that is still moving: {bar, way, path, at}
  let otherPath = null;   // The same minute in the other market
  let position = setup.position, order = setup.order;
  const trades = [...setup.trades];
  let drawings = setup.drawings;
  let loaded = false, playing = false, stepping = false, busy = false, budget = 0;

  const symbolOf = (market) => (market === setup.market ? setup.contract : market);  // You trade MNQ on the prices of NQ

  // What you picked last time
  const saved = JSON.parse(localStorage.getItem("replay") || "{}");
  const picks = { frame: 5, speed: "3", smt: true, opens: true, sessions: true, magnet: false, goal: "09:30", ...TRADINGVIEW_LOOK, ...saved };
  const keep = () => localStorage.setItem("replay", JSON.stringify(picks));
  if (!find("frames").querySelector(`[value="${picks.frame}"]`)) picks.frame = Number(find("frames").querySelector("button").value);

  const live = () => (moving ? moving.path[moving.at] : main.now[CLOSE]);
  const marketTime = () => (moving ? moving.bar[TIME] + Math.round(moving.at / LAST_MOVE * barSize * 60) : main.now[TIME] + barSize * 60);
  const profit = (exit, held = position, count = held.size) =>
    (exit - held.entry) * (held.side === "Long" ? 1 : -1) * count * point - setup.fees * count;

  // ----- Saving -----
  let waiting = [];  // Closed trades that aren't saved yet
  let saving = Promise.resolve(), saveTimer = null, drawTimer = null;
  const post = (what, body, last) => fetch(`/backtest/${setup.id}/${what}`,
    { method: "POST", keepalive: Boolean(last), headers: { "Content-Type": "application/json" }, body });
  const progress = () => JSON.stringify({ now: main.now[TIME], part: moving && { at: moving.at, way: moving.way }, position, order, trades: waiting, status });

  async function send() {
    const sent = [...waiting];
    try {
      const answer = await post("save", progress());
      if (!answer.ok) throw new Error("save");
      waiting = waiting.filter((trade) => !sent.includes(trade));
      if (sent.length) find("results-list").innerHTML = await answer.text();
    } catch {
      say("Your last steps aren't saved yet. Check that the journal is still running.");
    }
  }
  function save() {
    clearTimeout(saveTimer);
    saveTimer = null;
    saving = saving.then(send);
  }
  const saveSoon = () => { if (!saveTimer) saveTimer = setTimeout(save, 1500); };
  function saveDrawings(last) {
    clearTimeout(drawTimer);
    drawTimer = null;
    post("drawings", JSON.stringify(drawings), last).then((answer) => { if (!answer.ok) throw new Error(); })
      .catch(() => say("Your drawings aren't saved yet. Check that the journal is still running."));
  }
  addEventListener("pagehide", () => {
    if (!loaded) return;
    post("save", progress(), true);
    if (drawTimer) saveDrawings(true);
  });

  // ----- Trading -----
  let account = setup.account, accountFrom = setup.account_from, status = setup.status;  // status: "", "passed" or "failed"
  let known = null, knownFor = "";
  function accountNow() {  // Only works it out again when there is a new trade or a new day
    const key = `${trades.length} ${accountFrom} ${dayStart(marketTime())}`;
    if (key !== knownFor) [known, knownFor] = [accountState(account, trades.slice(accountFrom), marketTime()), key];
    return known;
  }
  const mostContracts = () => account.minis * setup.per_mini;
  const accountLimit = () => limitPrice(account, accountNow(), position, position.size * point, setup.fees * position.size, tick);

  function refusal(count) {  // Why your account doesn't let you trade now, or ""
    if (!account) return "";
    const now = accountNow();
    if (now.status) return "This account is finished. Start a new one to keep trading.";
    if (now.dayOver) return "You reached the daily loss limit. You can trade again at 18:00.";
    if (account.flat && marketTime() - dayStart(marketTime()) >= CLOSING) return "This account closes at 16:10. You can trade again at 18:00.";
    if (account.minis && count > mostContracts()) return `This account lets you trade ${mostContracts()} ${setup.contract} at most.`;
    return "";
  }
  const beep = () => { if (picks.sound && !busy) playSound(picks.tone, picks.volumeOf); };

  const above = (held, name) => (held.side === "Long") === (name === "target");  // Is this line above the entry?

  function closeTrade(price, reason, count = position.size) {
    const pnl = Math.round(profit(price, position, count) * 100) / 100;
    const closed = marketTime();
    const trade = { ...position, size: count, exit: price, closed, reason, id: `${position.opened}-${closed}-${Math.random().toString(36).slice(2, 10)}` };
    waiting.push(trade);
    trades.push({ ...trade, pnl });
    position = count < position.size ? { ...position, size: position.size - count } : null;
    const how = { Stop: "Stop hit", Target: "Target hit", Closed: "Closed", "Contract change": "This contract ends here, so your trade was closed",
      "Loss limit": "Your account reached its loss limit", "Daily limit": "You reached the daily loss limit", "End of day": "Closed for the end of the day" }[reason];
    let text = `${how} at ${priceText(price)}: ${money(pnl)}`;
    if (account && !position && accountNow().status !== status) {
      status = accountNow().status;
      pause();
      halt = true;
      text += status === "passed" ? ". You passed! Your account reached its target." : ". This account failed.";
    }
    say(text);
    beep();
    save();
  }

  function enter(side, count, entry, stop, target) {
    position = { side, size: count, entry, opened: marketTime(), stop, target, first_stop: stop };
    save();
  }

  function arrive(price, jump, before) {  // The price moved here. Does that fill anything?
    if (order) {
      const entry = checkOrder(order, price, jump);
      if (entry !== null) {
        const { side, size, stop, target, kind } = order;
        order = null;
        enter(side, size, entry, stop, target);
        say(`${kind} order filled at ${priceText(entry)}`);
        beep();
      }
    }
    let exit = position && checkExit(position, price, jump);
    if (position && account) {  // The limit of your account works like a second stop. The nearest one counts
      const way = position.side === "Long" ? 1 : -1, limit = accountLimit();
      const stopFirst = exit && exit.reason === "Stop" && (position.stop - limit.price) * way >= 0;
      if ((price - limit.price) * way <= 0 && !stopFirst) {
        exit = { price: jump || (before - limit.price) * way <= 0 ? price : limit.price, reason: limit.reason };
      }
    }
    if (exit) closeTrade(exit.price, exit.reason);
  }

  let halt = false;  // An alert can stop the market
  function checkAlerts(market, from, to) {
    const reached = drawings.filter((item) => item.type === "alert" && item.on === market
      && ((from < item.points[0][1] && to >= item.points[0][1]) || (from > item.points[0][1] && to <= item.points[0][1])));
    if (!reached.length) return;
    drawings = drawings.filter((item) => !reached.includes(item));  // An alert goes off once
    if (reached.includes(selected)) selected = null;
    remember();
    say(`Alert: ${symbolOf(market)} reached ${priceText(reached[0].points[0][1])}`);
    if (picks.alertSound) playSound("Alarm", picks.alertVolume);
    if (picks.alertPause) { pause(); halt = true; }
  }

  function readTicket() {  // What you filled in on the right, or null when something is wrong
    const count = Number(find("size").value);
    if (!Number.isInteger(count) || count < 1 || count > 1000) return say("Contracts must be a whole number from 1 to 1000.") || null;
    const points = {};
    for (const name of ["stop", "target"]) {
      points[name] = find(`use-${name}`).checked ? Number(find(`${name}-points`).value) : 0;
      if (!(points[name] >= 0)) return say("Stop loss and take profit must be more than 0 points.") || null;
    }
    return { count, ...points };
  }

  // ----- The label on the chart for an order you didn't send yet -----
  // It shows what is filled in on the right. Dragging it changes the numbers there
  const plan = { open: false, side: "Long" };
  const planKind = () => desk.querySelector("#kinds [aria-pressed=true]").value;
  const planPrice = () => (planKind() === "Market" ? live() : roundTo(Number(find("order-price").value), tick));
  const planShown = () => plan.open && picks.orders && !position && !order && !status;
  const planPoints = (name) => (find(`use-${name}`).checked ? Number(find(`${name}-points`).value) || 0 : 0);

  function openPlan() {
    plan.open = true;
    if (planKind() !== "Market") {  // Starts a little away from the price, on the side where this order works
      const chart = charts[0], below = (plan.side === "Long") === (planKind() === "Limit");
      const away = Math.max(tick * 4, (chart.high - chart.low) * 0.12 || 0);
      find("order-price").value = roundTo(live() + (below ? -away : away), tick);
    }
    wake();
  }
  function sideOfPlan() {  // Below the price a limit order buys and a stop order sells. Above it is the other way around
    if (planKind() !== "Market" && planPrice() !== live()) plan.side = (planPrice() < live()) === (planKind() === "Limit") ? "Long" : "Short";
  }
  function movePlan(price) {
    if (planKind() === "Market") return;  // This one stays at the price
    price = roundTo(price, tick);
    if (price === live()) price += planPrice() < price ? -tick : tick;
    find("order-price").value = roundTo(price, tick);
    sideOfPlan();
  }
  function movePlanLine(name, price) {  // Its stop or target, or null to take it away
    find(`use-${name}`).checked = price !== null;
    find(`${name}-points`).disabled = price === null;
    if (price !== null) find(`${name}-points`).value = Math.max(tick, roundTo((price - planPrice()) * (above(plan, name) ? 1 : -1), tick));
    showRisk();
  }

  function place(side) {  // The Buy and Sell buttons
    const ticket = readTicket();
    if (!loaded || !ticket || position) return;
    placeAt(side, planKind(), planPrice(), ticket);
  }

  function placeAt(side, kind, price, ticket = readTicket()) {  // With the stop and target from the panel
    if (!ticket) return;
    const way = side === "Long" ? 1 : -1;
    const away = (points, sign) => (points ? roundTo(price + points * way * sign, tick) : null);
    startOrder(side, kind, ticket.count, price, away(ticket.stop, -1), away(ticket.target, 1));
  }

  function startOrder(side, kind, count, price, stop, target) {
    const problem = refusal(count);
    say(problem);
    if (problem) return;
    if (kind === "Market") {
      order = null;
      enter(side, count, price, stop, target);
      beep();
    } else {
      const below = (side === "Long") === (kind === "Limit");
      if (!(price > 0) || (below ? price >= live() : price <= live())) {
        const word = side === "Long" ? "buy" : "sell";
        return say(`A ${word} ${kind.toLowerCase()} goes ${below ? "below" : "above"} the current price. ${kind === "Limit" ? "Use Stop" : "Use Limit"} for the other side.`);
      }
      order = { side, kind, size: count, price, stop, target };
      save();
    }
    plan.open = picks.preview;
    wake();
  }

  function moveLine(name, price) {  // Your stop or target. It can't go past the price it protects
    const held = position || order;
    const from = position ? live() : order.price;
    if (price !== null) price = roundTo(above(held, name) ? Math.max(price, from + tick) : Math.min(price, from - tick), tick);
    held[name] = price;
    if (position && name === "stop" && position.first_stop === null) position.first_stop = price;
  }

  function moveOrder(price) {  // Takes the stop and target along
    const below = (order.side === "Long") === (order.kind === "Limit");
    price = roundTo(below ? Math.min(price, live() - tick) : Math.max(price, live() + tick), tick);
    const change = price - order.price;
    for (const name of ["price", "stop", "target"]) if (order[name] !== null) order[name] = roundTo(order[name] + change, tick);
  }

  // ----- Moving forward in time -----
  function begin() {  // Starts the next candle
    const bar = main.next;
    if (!bar) return false;
    if ((position || order) && main.contractAt(bar[TIME]) !== main.contractAt(main.now[TIME])) {
      if (position) closeTrade(main.now[CLOSE], "Contract change");
      order = null;
    }
    if ((position || order) && account && account.flat) {
      const day = dayStart(bar[TIME]);
      if (bar[TIME] + barSize * 60 - day > CLOSING || day !== dayStart(main.now[TIME])) {
        if (position) closeTrade(main.now[CLOSE], "End of day");
        else say("Your waiting order was canceled, because this account closes at 16:10.");
        order = null;
      }
    }
    const way = chooseWay(bar, position, order);
    moving = { bar, way, path: makePath(bar, way, tick), at: 0 };
    findOtherPath();
    arrive(bar[OPEN], true);
    checkAlerts(main.market, main.now[CLOSE], bar[OPEN]);
    if (otherPath) checkAlerts(other.market, other.now[CLOSE], otherPath.path[0]);
    return true;
  }

  function findOtherPath() {
    const bar = other && moving && other.size === barSize && other.next;
    otherPath = bar && bar[TIME] === moving.bar[TIME] ? { bar, path: makePath(bar, chooseWay(bar), tick) } : null;
  }

  function finish() {
    main.at++;
    main.candles.add(moving.bar);
    moving = otherPath = null;
    const end = main.now[TIME] + barSize * 60;
    while (other && other.next && other.next[TIME] + other.size * 60 <= end) {
      other.at++;
      other.candles.add(other.now);
    }
  }

  const candleDone = () => !moving && (!main.next || candleStart(main.next[TIME], picks.frame) !== candleStart(main.now[TIME], picks.frame));

  function moveOn(count, stop) {  // Moves the price this many times. Stops early when stop() says so
    halt = false;
    while (count-- > 0) {
      if (moving) {
        const at = ++moving.at;
        arrive(moving.path[at], false, moving.path[at - 1]);
        checkAlerts(main.market, moving.path[at - 1], moving.path[at]);
        if (otherPath) checkAlerts(other.market, otherPath.path[at - 1], otherPath.path[at]);
      } else if (!begin()) return;
      if (moving.at === LAST_MOVE) finish();
      if (halt || (stop && stop())) return true;
    }
  }

  function refill() {  // Loads new prices long before you need them
    for (const feed of [main, other]) {
      if (feed && feed.more && !feed.loading && feed.bars.length - feed.at < 1500) feed.loadNext().then(wake, cantLoad);
    }
  }
  function cantLoad() {
    pause();
    say("The prices couldn't be loaded. Check that the journal is still running.");
  }

  function run(passed) {  // Called for every frame while the market is moving
    const seconds = stepping ? 0.25 : Number(picks.speed);
    budget += passed / 1000 * (LAST_MOVE + 1) * (picks.frame / barSize) / seconds;
    const count = Math.floor(budget);
    budget -= count;
    if (moveOn(count, stepping ? candleDone : null)) stepping = false;
    refill();
    if (!moving && !main.next && !main.more) {
      if (playing || stepping) say("These are all the prices you have. Add newer ones on the Backtest page.");
      pause();
    }
    saveSoon();
  }

  function pause() {
    playing = stepping = false;
    find("play").setAttribute("aria-pressed", "false");
    find("play").setAttribute("aria-label", "Play");
  }
  function play() {
    if (!loaded || busy) return;
    if (playing) { pause(); save(); return; }
    choosing = false;
    playing = true;
    stepping = false;
    find("play").setAttribute("aria-pressed", "true");
    find("play").setAttribute("aria-label", "Pause");
    wake();
  }
  function step() {  // One candle. Pressing again finishes the last one right away
    if (!loaded || busy) return;
    if (playing) pause();
    if (stepping) moveOn(Infinity, candleDone);
    stepping = true;
    budget = 0;
    wake();
  }

  // Previous and Next in the Go to menu use the time from its calendar. It's 9:30 until you change it
  function goalOffset() {  // Seconds after 18:00, when the trading day starts
    const [hour, minute] = picks.goal.split(":").map(Number);
    const offset = (hour * HOUR + minute * 60 + 6 * HOUR) % DAY;
    return offset < 23 * HOUR ? offset : 0;  // The market is closed from 17:00 to 18:00, so wait for 18:00
  }
  function showGoal() {
    const name = picks.goal === "09:30" ? "9:30 open" : clockText(Date.parse(`2000-01-01T${picks.goal}Z`) / 1000).replace(/^0/, "");
    find("last-open").textContent = "Previous " + name;
    find("open").textContent = "Next " + name;
  }

  async function goToOpen() {  // Goes to the next 9:30 (or your time) at once, but stops when something happens to your trade
    if (!loaded || busy) return;
    pause();
    busy = true;
    const offset = goalOffset(), before = [position, order];
    let goal = null, done = false;
    try {
      while (!done && (main.next || main.more || moving)) {
        if (!main.next && main.more) await main.loadNext();
        if (goal === null) {  // Count from the candle that comes now, so you never stay on the same open
          const from = moving || !main.next ? marketTime() : main.next[TIME], today = dayStart(from) + offset;
          goal = from < today ? today : today + DAY;
        }
        done = moveOn(200000, () => {
          if (moving) return position !== before[0] || order !== before[1];
          const next = main.next && main.next[TIME];
          if (!next) return true;
          return (next >= goal && next - dayStart(next) >= offset) || position !== before[0] || order !== before[1];
        });
        if (done && !main.next && main.more) done = false;
      }
      while (other && other.more && other.bars[other.bars.length - 1][TIME] < marketTime()) await other.loadNext();
      if (!main.next) say("These are all the prices you have. Add newer ones on the Backtest page.");
    } catch { cantLoad(); }
    busy = false;
    rebuild();
    save();
  }

  function stepBack() {  // To the start of this candle, or of the one before it when this one is finished
    if (!loaded || busy) return;
    goBack(candleStart((moving ? moving.bar : main.now)[TIME], picks.frame));
  }
  function backToOpen() {  // To the last 9:30 (or your time) that already passed
    if (!loaded || busy) return;
    const offset = goalOffset();
    const isOpen = (bar, before) => {  // The first candle of its day at that time or later
      const open = dayStart(bar[TIME]) + offset;
      return bar[TIME] === open || Boolean(before && bar[TIME] > open && before[TIME] < open);
    };
    let at = moving ? main.at + 1 : main.at;
    while (at >= 0 && !isOpen(main.bars[at], main.bars[at - 1])) at--;
    if (at >= 0) return goBack(main.bars[at][TIME]);
    let open = dayStart(marketTime()) + offset;  // Not loaded yet, so count back. No trading day starts on a Friday or Saturday
    while (open >= marketTime() || [5, 6].includes(new Date(dayStart(open) * 1000).getUTCDay())) open -= DAY;
    goBack(open);
  }
  function goBack(time) {
    if (!main.older && time < main.bars[0][TIME] + barSize * 60) { pause(); return say("These are the first prices you have."); }
    const from = marketTime(), hadWaiting = Boolean(order);
    if (!position) say("");
    jumpTo(time, true);
    if (!position && !hadWaiting && trades.some((trade) => trade.closed > time && trade.closed <= from)) {
      say("Trades you already closed stay in your results. You can delete them there.");
    }
  }

  async function jumpTo(end, back) {  // Forward or back to any moment. Your closed trades stay in the list
    if (!loaded || busy) return;
    if (position) { pause(); return say(`Close your trade before you ${back ? "go back" : "jump to another time"}.`); }
    const before = main.candles.list.length;
    let loads = false;
    pause();
    busy = true;
    moving = otherPath = null;
    if (order) say("Your waiting order was canceled.");
    order = null;
    try {
      for (const feed of [main, other]) {
        if (!feed) continue;
        if (feed.holds(end) && feed.bars[0][TIME] + feed.size * 60 <= end) feed.moveTo(end);
        else {
          loads = true;
          await feed.start(end);
        }
      }
      if (main.at < 0) {
        await main.start(setup.now + barSize * 60);
        if (other) await other.start(setup.now + barSize * 60);
        say("You don't have prices for that day.");
      }
    } catch { cantLoad(); }
    busy = false;
    if (!back || loads) Object.assign(view, { follow: true, shift: 0, glide: 0 });
    if (!back) charts.forEach((chart) => { chart.manual = null; });
    rebuild();
    if (back && !loads && view.follow) view.shift = Math.min(3, before - count);  // The chart slides back
    if (back) saveSoon(); else save();
  }

  // ----- The chart: where everything is -----
  let RIGHT = 78, BOTTOM = 24;  // Space for the prices and the times
  const SLOT = 9, [THINNEST, WIDEST] = [1.6, 70];  // How wide a candle is, with the space around it
  const view = { slot: SLOT, goal: SLOT, right: 0, follow: true, gap: picks.right * SLOT, shift: 0, glide: 0, anchor: null };
  let count = 0;  // How many candles there were in the last frame

  const charts = all(".pane").map((box, i) => {
    const chart = { box, isMain: i === 0, canvas: box.querySelector("canvas"), text: box.querySelector("p"),
      plot: { width: 0, height: 0 }, high: 0, low: 0, manual: null, areas: [], lines: [] };
    chart.xOf = (time, exact) => xAt(indexOf(time, exact), chart);
    chart.yOf = (price) => (chart.high - price) / (chart.high - chart.low) * chart.plot.height;
    chart.priceAt = (y) => chart.high - y / chart.plot.height * (chart.high - chart.low);
    Object.defineProperty(chart, "feed", { get: () => (chart.isMain ? main : other) });
    return chart;
  });
  const xAt = (index, chart) => chart.plot.width - (view.right - index) * view.slot;
  const indexAt = (x, chart) => view.right - (chart.plot.width - x) / view.slot;

  function indexOf(time, exact) {  // The place of a time on the chart. Works for the future too
    const { list } = main.candles, length = picks.frame * 60, end = list.length - 1;
    if (time < list[0][TIME]) return (exact ? (time - list[0][TIME]) / length : Math.floor((time - list[0][TIME]) / length));
    if (time >= list[end][TIME]) return end + (exact ? (time - list[end][TIME]) / length : Math.floor((time - list[end][TIME]) / length));
    let [low, high] = [0, end];
    while (low < high) {
      const middle = (low + high + 1) >> 1;
      if (list[middle][TIME] <= time) low = middle; else high = middle - 1;
    }
    return low + (exact ? Math.min(1, (time - list[low][TIME]) / length) : 0);
  }
  function timeAt(index) {
    const { list } = main.candles, length = picks.frame * 60, end = list.length - 1;
    const whole = Math.floor(index);
    if (index < 0) return list[0][TIME] + index * length;
    if (whole >= end) return list[end][TIME] + (index - end) * length;
    return list[whole][TIME] + (index - whole) * length;
  }

  function resetTimes() {  // Back to the newest candle, at the usual width
    Object.assign(view, { follow: true, goal: SLOT, gap: picks.right * SLOT, shift: 0, glide: 0, anchor: null });
  }
  function resetView() {
    resetTimes();
    charts.forEach((chart) => { chart.manual = null; });
    wake();
  }

  function rebuild() {  // Makes all candles again, for another candle size or another day
    for (const feed of [main, other]) {
      if (!feed) continue;
      feed.candles = new Candles(picks.frame);
      for (let i = 0; i <= feed.at; i++) feed.candles.merge(feed.bars[i]);
    }
    showMoving();
    count = main.candles.list.length;
    smtFor = "";
    wake();
  }
  function showMoving() {
    if (moving) main.candles.show(unfinished(moving.bar, moving.path, moving.at));
    if (otherPath && moving) other.candles.show(unfinished(otherPath.bar, otherPath.path, moving.at));
  }

  function loadOlder() {  // When you look back further than what is loaded
    if (busy || main.loading || !main.older || view.right - charts[0].plot.width / view.slot > 30) return;
    const before = main.candles.list.length;
    main.loadOlder().then(async () => {
      while (other && other.older && other.first > main.first) await other.loadOlder();
      rebuild();
      const added = main.candles.list.length - before;
      view.right += added;
      if (view.anchor) view.anchor.index += added;
      if (drag && drag.right !== undefined) drag.right += added;
    }).catch(cantLoad);
  }

  // ----- SMT -----
  let smt = [], smtFor = "";
  function findDivergences() {  // Only when a candle is finished, because older ones never change
    const { list } = main.candles, end = list.length - 1;  // The last candle can still move
    const key = `${other && other.market} ${picks.smt} ${end} ${list[0][TIME]}`;
    if (key === smtFor) return;
    smtFor = key;
    smt = [];
    if (!other || !picks.smt) return;
    let last = null;
    const start = Math.max(0, end - 600), pairs = [];
    for (let i = start; i < end; i++) {  // Where the other market has no candle, repeat its last price
      last = other.candles.byTime.get(list[i][TIME]) || (last && [list[i][TIME], last[CLOSE], last[CLOSE], last[CLOSE], last[CLOSE]]);
      pairs.push(last);
    }
    const skip = pairs.findIndex(Boolean);
    if (skip < 0) return;
    const from = start + skip;
    const time = (i) => list[i + from][TIME];
    smt = findSmt(list.slice(from, end), pairs.slice(skip))
      .filter((mark) => [[main, mark.first], [other, mark.second]].every(([feed, [a, b]]) =>  // Not across a contract change
        feed.contractAt(time(a)) === feed.contractAt(time(b))))
      .map((mark) => ({ ...mark, first: mark.first.map((i) => i + from), second: mark.second.map((i) => i + from) }));
  }

  // ----- Drawing one frame -----
  let colors = {};
  function readColors() {
    const box = find("charts");
    box.style.background = picks.background || "";
    if (picks.background) box.dataset.theme = isBright(picks.background) ? "light" : "dark"; else delete box.dataset.theme;
    const style = getComputedStyle(box);  // So text on the chart is always readable, also on a light chart in dark mode
    for (const name of ["bg", "panel", "raised", "line", "text", "muted", "accent", "button", "on-accent", "win", "loss"]) colors[name] = style.getPropertyValue("--" + name).trim();
    for (const [key, usual] of [["bodyUp", "win"], ["bodyDown", "loss"], ["wickUp", "bodyUp"], ["wickDown", "bodyDown"], ["borderUp", "bodyUp"], ["borderDown", "bodyDown"],
      ["gridColor", "line"], ["mouse", "muted"], ["priceColor", "button"], ["background", "panel"]]) colors[key] = picks[key] || colors[usual];
    colors.scale = picks.text || colors.muted;
    scaleFont = `${picks.textSize}px "Segoe UI", Arial, sans-serif`;
    RIGHT = 78 + (picks.textSize - 12) * 5;
    BOTTOM = 24 + Math.max(0, picks.textSize - 12);
    find("sides").hidden = !picks.sides;
    box.style.setProperty("--shade", `${picks.shade}%`);
  }
  const isBright = (color) => { const [red, green, blue] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16)); return red * 0.3 + green * 0.59 + blue * 0.11 > 140; };
  const shownColor = (key) => (key === "text" ? colors.scale : colors[key] || picks[key]);
  let scaleFont = "";
  const FONT = '12px "Segoe UI", Arial, sans-serif', BIG_FONT = '15px "Segoe UI", Arial, sans-serif';
  let hover = null;  // {chart, x, y} of your mouse

  function animate(passed) {  // Makes the movements smooth. Returns true while something still moves
    let busyView = false;
    const { list } = main.candles;
    if (list.length !== count) {
      if (view.follow) view.shift = Math.max(-3, view.shift - (list.length - count));
      count = list.length;
    }
    const soft = (time) => (picks.smooth ? 1 - Math.exp(-passed / time) : 1);
    if (!picks.smooth) view.glide = 0;

    if (Math.abs(view.goal - view.slot) > 0.01) {  // Zoom
      view.slot += (view.goal - view.slot) * soft(55);
      if (Math.abs(view.goal - view.slot) <= 0.01) view.slot = view.goal;
      busyView = true;
      if (!view.follow && view.anchor) view.right = view.anchor.index + (charts[0].plot.width - view.anchor.x) / view.slot;
    }
    if (Math.abs(view.glide) > 0.02) {  // The chart keeps rolling a little when you let go
      view.right -= view.glide * passed / view.slot;
      view.glide *= Math.exp(-passed / 160);
      busyView = true;
      if (Math.abs(view.glide) <= 0.02) endPan();
    }
    if (view.follow) {
      view.shift += (0 - view.shift) * soft(90);
      if (Math.abs(view.shift) < 0.004) view.shift = 0; else busyView = true;
      view.right = list.length - 1 + view.gap / view.slot + view.shift;
    } else {
      const most = list.length - 1 + charts[0].plot.width * 0.85 / view.slot;
      view.right = Math.max(5, Math.min(most, view.right));
    }

    for (const chart of charts) {  // The price scale
      if (!chart.feed || !chart.plot.width) continue;
      const goal = chart.manual || findRange(chart);
      if (!goal) continue;
      const far = chart.high ? Math.max(Math.abs(goal.high - chart.high), Math.abs(goal.low - chart.low)) / (goal.high - goal.low) : 9;
      const speed = chart.manual || far > 3 || far < 0.0005 ? 1 : soft(70);
      chart.high += (goal.high - chart.high) * speed;
      chart.low += (goal.low - chart.low) * speed;
      if (speed < 1) busyView = true;
    }
    return busyView;
  }

  function shownCandles(chart) {  // Pairs of [index, candle] that are on the screen
    const { list } = main.candles, found = [];
    const start = Math.max(0, Math.floor(indexAt(0, chart))), end = Math.min(list.length - 1, Math.ceil(view.right));
    for (let i = start; i <= end; i++) {
      const candle = chart.isMain ? list[i] : other.candles.byTime.get(list[i][TIME]);
      if (candle) found.push([i, candle]);
    }
    return found;
  }

  function findRange(chart) {
    if (drag && drag.act) return { high: chart.high, low: chart.low };  // Stand still while you drag a line
    let [high, low] = [-Infinity, Infinity];
    for (const [, candle] of shownCandles(chart)) {
      if (candle[HIGH] > high) high = candle[HIGH];
      if (candle[LOW] < low) low = candle[LOW];
    }
    if (high === -Infinity) return null;
    const held = chart.isMain && (position || order), size = Math.max(high - low, tick * 20);
    if (held && view.follow) {  // Keep your lines in view, unless they are very far away
      for (const price of [held.entry || held.price, held.stop, held.target]) {
        if (price !== null && price < high + size && price > low - size) [high, low] = [Math.max(high, price), Math.min(low, price)];
      }
    }
    // Empty space above and below. The text on top of the chart needs some too
    const top = Math.max(picks.top / 100, Math.min(0.3, 30 / chart.plot.height)), bottom = picks.bottom / 100;
    const whole = Math.max(high - low, tick * 20) / (1 - top - bottom);
    return { high: high + whole * top, low: low - whole * bottom };
  }

  const candleAt = (chart, i) => (chart.isMain ? main.candles.list[i] : other.candles.byTime.get(main.candles.list[i][TIME]));
  function closeBefore(chart, time) {  // The last price of the trading day before, or null
    const { list } = main.candles, day = dayStart(time);
    let i = indexOf(day);
    if (i >= 0 && list[i][TIME] >= day) i--;
    for (; i >= 0; i--) if (candleAt(chart, i)) return candleAt(chart, i)[CLOSE];
    return null;
  }

  function niceStep(range, pieces) {  // 1, 2 or 5 with zeros, so the price lines are round numbers
    const rough = range / pieces, power = 10 ** Math.floor(Math.log10(rough));
    return Math.max(tick, [1, 2, 5, 10].map((n) => n * power).find((n) => n >= rough));
  }

  function draw(chart) {
    const { canvas, plot, feed } = chart;
    const width = canvas.clientWidth, height = canvas.clientHeight, scale = devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
    }
    const pen = canvas.getContext("2d");
    pen.setTransform(scale, 0, 0, scale, 0, 0);
    pen.clearRect(0, 0, width, height);
    pen.font = FONT;
    pen.textBaseline = "middle";
    chart.areas = [];
    chart.lines = [];
    const shown = shownCandles(chart), { list } = main.candles, { yOf } = chart;
    const x = (index) => xAt(index, chart);
    const line = (x1, y1, x2, y2, color, dash = [], thick = 1) => {
      pen.strokeStyle = color;
      pen.lineWidth = thick;
      pen.setLineDash(dash);
      pen.beginPath();
      pen.moveTo(x1, y1);
      pen.lineTo(x2, y2);
      pen.stroke();
      pen.setLineDash([]);
    };
    const write = (text, left, top, color, align = "left") => {
      pen.fillStyle = color;
      pen.textAlign = align;
      pen.fillText(text, left, top);
    };
    const tag = (price, fill, ink, small, y = yOf(price)) => {  // A price in a box on the right
      if (y < -9 || y > plot.height + 9) return;
      pen.font = scaleFont;
      pen.fillStyle = fill;
      pen.fillRect(plot.width + 1, y - 10, RIGHT - 1, small ? 34 : 20);
      write(priceText(price), plot.width + 7, y, ink);
      if (small) write(small, plot.width + 7, y + 15, ink);
      pen.font = FONT;
    };

    pen.save();
    pen.beginPath();
    pen.rect(0, 0, plot.width, plot.height);
    pen.clip();
    const now = marketTime();

    // Boxes around the sessions
    if (picks.sessions && picks.frame <= 30 && shown.length) {
      for (let day = dayStart(list[shown[0][0]][TIME]); day <= now; day += DAY) {
        for (const [name, from, to] of SESSIONS) {
          const inside = shown.filter(([i]) => list[i][TIME] >= day + from * HOUR && list[i][TIME] < day + to * HOUR);
          if (!inside.length) continue;
          let [high, low] = [-Infinity, Infinity];
          // The whole session counts, also the part that is off the screen
          for (let i = indexOf(day + from * HOUR); i < list.length && list[i] && list[i][TIME] < day + to * HOUR; i++) {
            const candle = i >= 0 && (chart.isMain ? list[i] : other.candles.byTime.get(list[i][TIME]));
            if (candle && candle[TIME] >= day + from * HOUR) [high, low] = [Math.max(high, candle[HIGH]), Math.min(low, candle[LOW])];
          }
          const [left, right] = [x(inside[0][0]) - view.slot / 2, x(inside[inside.length - 1][0]) + view.slot / 2];
          pen.globalAlpha = isBright(colors.background) ? 0.2 : 0.13;
          pen.fillStyle = picks[name.toLowerCase()];
          pen.fillRect(left, yOf(high), right - left, yOf(low) - yOf(high));
          pen.globalAlpha = 1;
          if (right - left > 40) write(name, (left + right) / 2, Math.max(36, yOf(high) - 8), colors.muted, "center");
        }
      }
    }
    pen.restore();

    // Price lines
    const shows = { value: picks.price === "both" || picks.price === "value", line: picks.price === "both" || picks.price === "line" };
    const between = niceStep(chart.high - chart.low, plot.height / 55);
    const last = chart.isMain ? live() : other.candles.list[other.candles.list.length - 1][CLOSE];
    for (let price = Math.ceil(chart.low / between) * between; price < chart.high; price += between) {
      const y = Math.round(yOf(price)) + 0.5;
      if (picks.grid === "both" || picks.grid === "across") line(0, y, plot.width, y, colors.gridColor);
      const covered = shows.value && y > yOf(last) - 15 && y < yOf(last) + (picks.countdown ? 32 : 18);  // By the current price
      pen.font = scaleFont;
      if (y > 8 && y < plot.height - 4 && !covered) write(priceText(price), plot.width + 7, y, colors.scale);
      pen.font = FONT;
    }

    // Times below, with a new day in bold, and contract changes
    const step = [1, 2, 5, 10, 15, 30, 60, 120, 240, 480, 1440, 2880, 7200].find((minutes) => minutes >= picks.frame && minutes / picks.frame * view.slot >= 74 + (picks.hours === 12 ? 18 : 0)) || 14400;
    let free = 0;
    for (let k = 0; k < shown.length; k++) {
      const [i] = shown[k], time = list[i][TIME], before = list[i - 1] && list[i - 1][TIME];
      const newDay = before && dayStart(time) !== dayStart(before);
      if (before && feed.contractAt(time) !== feed.contractAt(before)) {
        const place = x(i) - view.slot / 2;
        line(place, 0, place, plot.height, colors.accent, [5, 4]);
        const left = place < plot.width - 190;
        write("New contract: " + shortContract(feed, time), place + (left ? 6 : -6), plot.height - 10, colors.accent, left ? "left" : "right");
      }
      if (picks.breaks && newDay) line(Math.round(x(i) - view.slot / 2) + 0.5, 0, Math.round(x(i) - view.slot / 2) + 0.5, plot.height, picks.breakColor, [4, 4]);
      if (!newDay && (step >= 1440 || (time - 18 * HOUR) % (step * 60))) continue;
      if (picks.grid === "both" || picks.grid === "up") line(Math.round(x(i)) + 0.5, 0, Math.round(x(i)) + 0.5, plot.height, colors.gridColor);
      if (x(i) < free || x(i) < 26 || x(i) > plot.width - 20) continue;
      pen.font = newDay ? "600 " + scaleFont : scaleFont;
      const label = newDay ? dayText(dayStart(time) + DAY) : clockText(time);
      write(label, x(i), plot.height + BOTTOM / 2 + 1, newDay ? colors.text : colors.scale, "center");
      free = x(i) + pen.measureText(label).width + 22;
      pen.font = FONT;
    }

    pen.save();
    pen.beginPath();
    pen.rect(0, 0, plot.width, plot.height);
    pen.clip();

    // Candles
    const body = Math.max(1, Math.floor(view.slot * 0.72));
    for (const [i, candle] of shown) {
      const before = picks.previousClose && i > 0 && candleAt(chart, i - 1);
      const up = candle[CLOSE] >= (before ? before[CLOSE] : candle[OPEN]), middle = Math.round(x(i)), left = middle - Math.floor(body / 2);
      const [top, bottom] = [Math.max(candle[OPEN], candle[CLOSE]), Math.min(candle[OPEN], candle[CLOSE])].map((price) => Math.round(yOf(price)));
      const high = Math.max(1, bottom - top);
      if (picks.wick) {  // Above and below the body, so an empty body stays empty
        const [wickTop, wickBottom] = [Math.round(yOf(candle[HIGH])), Math.round(yOf(candle[LOW]))];
        pen.fillStyle = up ? colors.wickUp : colors.wickDown;
        pen.fillRect(middle, wickTop, 1, top - wickTop);
        pen.fillRect(middle, top + high, 1, wickBottom - top - high);
      }
      const thick = picks.border && body >= 3 ? 1 : 0;
      if (picks.body) {
        pen.fillStyle = up ? colors.bodyUp : colors.bodyDown;
        pen.fillRect(left + thick, top + thick, body - 2 * thick, thick ? high - 2 : high);
      }
      if (picks.border) {
        pen.fillStyle = up ? colors.borderUp : colors.borderDown;
        if (!thick || high < 3) pen.fillRect(left, top, body, high);
        else for (const edge of [[left, top, body, 1], [left, top + high - 1, body, 1], [left, top, 1, high], [left + body - 1, top, 1, high]]) pen.fillRect(...edge);
      }
    }

    // Yesterday's close, and the high and low of what you see
    const extra = [];
    if (picks.dayClose && closeBefore(chart, now) !== null) extra.push(["Previous close", closeBefore(chart, now)]);
    if (picks.extremes && shown.length) extra.push(["High", Math.max(...shown.map(([, candle]) => candle[HIGH]))], ["Low", Math.min(...shown.map(([, candle]) => candle[LOW]))]);
    for (const [name, price] of extra) {
      line(0, Math.round(yOf(price)) + 0.5, plot.width, Math.round(yOf(price)) + 0.5, colors.muted, [2, 4]);
      write(name, 8, yOf(price) + (name === "Low" || yOf(price) < 48 ? 9 : -9), colors.muted);  // Not over the text on top
    }

    // Opening prices
    if (picks.opens && picks.frame <= 60) {
      const seen = feed.next && moving && feed.next[TIME] === moving.bar[TIME] ? feed.at + 1 : feed.at;
      const used = [];
      for (const open of openingPrices(feed.bars, seen, feed.bars[seen][TIME])) {
        const y = Math.round(yOf(open.price)) + 0.5;
        line(Math.max(0, chart.xOf(open.time)), y, plot.width, y, colors.muted, open.name.includes(":") ? [6, 5] : []);
        const beside = used.filter((old) => Math.abs(old - y) < 15).length;  // Two lines close together: names side by side
        used.push(y);
        write(open.name, plot.width - 6 - beside * 38, y - 8, colors.muted, "right");
      }
    }

    // SMT: a line between the two highs or lows, on both charts
    for (const mark of smt) {
      const [from, to] = (chart.isMain ? mark.first : mark.second).map((i) => [x(i), chart.isMain ? list[i] : other.candles.byTime.get(list[i][TIME])]);
      if (!from[1] || !to[1] || to[0] < 0 || from[0] > plot.width) continue;
      const away = mark.part === HIGH ? -7 : 7;
      line(from[0], yOf(from[1][mark.part]) + away, to[0], yOf(to[1][mark.part]) + away, colors.accent, [], 2);
      write("SMT", to[0], yOf(to[1][mark.part]) + away * 2.4, colors.accent, "center");  // Above highs is bearish, below lows is bullish
    }

    if (chart.isMain && picks.marks) paintTrades(pen, chart, line, write);
    const look = { alerts: picks.alertLines && picks.alertColor, text: colors.text, win: colors.win, loss: colors.loss, panel: colors.panel, font: FONT, bigFont: BIG_FONT, price: priceText,
      money: (points) => dollars(points * point * (Number(find("size").value) || 1)) };
    if (!hidden) for (const drawing of drawings) if (drawing.on === feed.market) paintDrawing(pen, drawing, chart, { ...look, selected: drawing === selected });
    if (draft && draft.on === feed.market && draft.type !== "ruler") paintDrawing(pen, draft, chart, { ...look, selected: true });
    const measured = draft && draft.type === "ruler" ? draft : ruler;
    if (measured && measured.on === feed.market) paintRuler(pen, chart, measured, write);

    if (shows.line) line(0, Math.round(yOf(last)) + 0.5, plot.width, Math.round(yOf(last)) + 0.5, picks.priceColor || colors.accent, [2, 3]);
    if (chart.isMain && picks.orders) {
      if (position && account) {
        const limit = accountLimit(), y = Math.round(yOf(limit.price)) + 0.5;
        line(0, y, plot.width, y, colors.loss, [1, 3], 1.5);
        write(limit.reason === "Loss limit" ? "Account loss limit" : "Daily loss limit", 8, y + 9, colors.loss);
      }
      if (position || order) paintLines(pen, chart, line);
      else if (planShown()) paintPlan(pen, chart, line);
    }

    // Picking a candle to go to
    if (choosing && hover) {
      const place = x(Math.round(indexAt(hover.x, hover.chart))) + view.slot / 2;
      pen.globalAlpha = 0.65;
      pen.fillStyle = colors.panel;
      pen.fillRect(place, 0, plot.width - place, plot.height);
      pen.globalAlpha = 1;
      line(place, 0, place, plot.height, colors.accent, [], 2);
    }
    pen.restore();

    // The price scale: your lines, the current price with the time left, and the mouse
    for (const [, price] of extra) tag(price, colors.raised, colors.text);
    const held = chart.isMain && picks.orders && (position || order || (planShown() && planLines()));
    if (held) {
      for (const [price, fill] of [[held.entry || held.price, colors.muted], [held.stop, colors.loss], [held.target, colors.win]]) {
        if (price === null) continue;
        const entry = held.entry || held.price, middle = yOf(entry), top = yOf(last), under = picks.countdown ? 34 : 20;
        // Prices that are close together go above or below each other
        const y = fill !== colors.muted && Math.abs(yOf(price) - middle) < 20 ? middle + (price > entry ? -20 : 20) : yOf(price);
        const hides = shows.value && fill !== colors.muted && y > top - 20 && y < top + under;
        tag(price, fill, colors.panel, "", !hides ? y : price > last ? top - 20 : top + under);
      }
    }
    const left = Math.max(0, candleStart(now - (moving ? 0 : 1), picks.frame) + picks.frame * 60 - now);
    if (shows.value) tag(last, colors.priceColor, isBright(colors.priceColor) ? "#111111" : "#ffffff", !picks.countdown ? "" : picks.frame > 60 ? timeText(left, true) : timeText(left, true).slice(3));

    if (hover || locked !== null) {
      const index = locked !== null ? indexOf(locked) : Math.round(indexAt(hover.x, hover.chart));
      if (x(index) >= 0 && x(index) <= plot.width) line(x(index), 0, x(index), plot.height, colors.mouse, [3, 3]);
      const text = `${dayText(timeAt(index))} ${clockText(timeAt(index))}`;
      pen.font = scaleFont;
      const wide = pen.measureText(text).width + 14, middle = Math.max(wide / 2, Math.min(plot.width - wide / 2, x(index)));
      pen.fillStyle = colors.raised;
      pen.fillRect(middle - wide / 2, plot.height + 2, wide, BOTTOM - 3);
      write(text, middle, plot.height + BOTTOM / 2 + 1, colors.text, "center");
      pen.font = FONT;
      if (hover && hover.chart === chart) {
        const onLabel = (drag && drag.act) || chart.areas.some((spot) => hover.x >= spot.left && hover.x <= spot.right && hover.y >= spot.top && hover.y <= spot.bottom);
        if (!onLabel) {  // Not through the text of a label
          line(0, hover.y, plot.width, hover.y, colors.mouse, [3, 3]);
          tag(roundTo(chart.priceAt(hover.y), tick), colors.raised, colors.text);
        }
      }
    }
    writeCandle(chart);
  }

  function writeCandle(chart) {  // The line of text on top of the chart
    const { list } = main.candles, index = hover ? Math.max(0, Math.min(list.length - 1, Math.round(indexAt(hover.x, hover.chart)))) : list.length - 1;
    const candle = chart.isMain ? list[index] : other.candles.byTime.get(list[index][TIME]);
    const signed = (value) => `${value >= 0 ? "+" : "-"}${priceText(Math.abs(value))}`;
    const parts = [];  // Pairs of text and colour
    if (picks.title) parts.push([`${symbolOf(chart.feed.market)} ${shortContract(chart.feed, list[index][TIME])}`, "name"]);
    if (candle) {
      const change = candle[CLOSE] - candle[OPEN], before = picks.dayChange ? closeBefore(chart, candle[TIME]) : null;
      if (picks.values) for (const [label, part] of [["O", OPEN], ["H", HIGH], ["L", LOW], ["C", CLOSE]]) parts.push([`${label} ${priceText(candle[part])}`, ""]);
      if (picks.change) parts.push([signed(change), change >= 0 ? "win" : "loss"]);
      if (picks.volume) parts.push([`Volume ${candle[VOLUME].toLocaleString("en-US")}`, ""]);
      if (before !== null) parts.push([`Day ${signed(candle[CLOSE] - before)} (${((candle[CLOSE] / before - 1) * 100).toFixed(2)}%)`, candle[CLOSE] >= before ? "win" : "loss"]);
    }
    while (chart.text.children.length < parts.length) chart.text.append(document.createElement("span"));
    while (chart.text.children.length > parts.length) chart.text.lastChild.remove();
    parts.forEach(([text, look], i) => {
      const spot = chart.text.children[i];
      if (spot.textContent !== text) spot.textContent = text;
      if (spot.className !== look) spot.className = look;
    });
  }

  function paintTrades(pen, chart, line, write) {  // A triangle where you got in, a dot where you got out
    const start = main.candles.list[0][TIME], now = marketTime();
    const triangle = (time, price, up) => {
      const [x, y, way] = [chart.xOf(time), chart.yOf(price), up ? 1 : -1];
      pen.fillStyle = colors.text;
      pen.beginPath();
      pen.moveTo(x, y);
      pen.lineTo(x - 6, y + 11 * way);
      pen.lineTo(x + 6, y + 11 * way);
      pen.fill();
    };
    for (const trade of trades) {
      if (trade.opened < start || trade.closed > now) continue;
      const tone = trade.pnl >= 0 ? colors.win : colors.loss;
      line(chart.xOf(trade.opened), chart.yOf(trade.entry), chart.xOf(trade.closed), chart.yOf(trade.exit), tone, [3, 3], 1.5);
      triangle(trade.opened, trade.entry, trade.side === "Long");
      pen.fillStyle = tone;
      pen.beginPath();
      pen.arc(chart.xOf(trade.closed), chart.yOf(trade.exit), 4.5, 0, 7);
      pen.fill();
      if (!picks.markText) continue;
      const long = trade.side === "Long";
      write(`${long ? "Buy" : "Sell"} ${trade.size} @ ${priceText(trade.entry)}`, chart.xOf(trade.opened), chart.yOf(trade.entry) + (long ? 20 : -20), colors.text, "center");
      write(`${long ? "Sell" : "Buy"} ${trade.size} @ ${priceText(trade.exit)}`, chart.xOf(trade.closed), chart.yOf(trade.exit) + (long ? -14 : 14), colors.text, "center");
    }
    if (position && position.opened >= start) triangle(position.opened, position.entry, position.side === "Long");
  }

  function paintLines(pen, chart, line) {  // Your trade or waiting order, with labels you can click and drag
    const held = position || order, entry = position ? position.entry : order.price;
    const taken = [], boxes = [];  // The lines come first, so they don't run through the text
    const label = (price, color, parts, act) => {
      const y = chart.yOf(price);
      if (act !== "entry") chart.lines.push({ y, act });
      // Labels at almost the same height go side by side
      const whole = parts.reduce((sum, [text]) => sum + pen.measureText(text).width + 16, 0), near = taken.filter((old) => Math.abs(old.y - y) < 24);
      let left = { left: 12, center: (chart.plot.width - whole) / 2, right: chart.plot.width - 12 - whole }[picks.side];
      if (near.length) left = picks.side === "left" ? Math.max(...near.map((old) => old.right)) + 6 : Math.min(...near.map((old) => old.left)) - 6 - whole;
      taken.push({ y, left, right: left + whole });
      line(picks.wide ? 0 : left, y, chart.plot.width, y, color, position && act === "entry" ? [] : [6, 3], 1.4);
      boxes.push(() => { for (const [text, action, ink] of parts) {
        const wide = pen.measureText(text).width + 16;
        pen.fillStyle = colors.panel;
        pen.fillRect(left, y - 11, wide, 22);
        pen.strokeStyle = color;
        pen.lineWidth = 1.2;
        pen.strokeRect(left, y - 11, wide, 22);
        pen.fillStyle = ink || color;
        pen.textAlign = "center";
        pen.fillText(text, left + wide / 2, y + 0.5);
        chart.areas.push({ left, right: left + wide, top: y - 12, bottom: y + 12, act: action });
        left += wide;
      } });
    };
    const worth = (price, kind) => {  // " +$80.00", or in points, or nothing
      const points = (price - entry) * (held.side === "Long" ? 1 : -1);
      return kind === "none" ? "" : ` ${kind === "points" ? `${points < 0 ? "-" : "+"}${priceText(Math.abs(points))}` : money(profit(price, { ...held, entry }))}`;
    };
    const add = [["target", "TP", colors.win], ["stop", "SL", colors.loss]].filter(([name]) => held[name] === null).map(([name, text, ink]) => [text, name, ink]);
    if (position) {
      const pnl = worth(live(), picks.positionText).trim();
      label(entry, colors.muted, [...add, [`${held.side} ${held.size}`, "none", colors.text], ...(pnl ? [[pnl, "none", profit(live()) >= 0 ? colors.win : colors.loss]] : []),
        ...(picks.reverse ? [["⇅", "reverse", colors.text]] : []), ["×", "close", colors.text]], "entry");
    } else {
      label(entry, colors.accent, [...add, [`${held.side === "Long" ? "Buy" : "Sell"} ${held.kind.toLowerCase()} ${held.size}`, "order"], ["×", "cancel"]], "order");
    }
    if (held.target !== null) label(held.target, colors.win, [[`TP${worth(held.target, picks.bracketText)}`, "target"], ["×", "no-target"]], "target");
    if (held.stop !== null) label(held.stop, colors.loss, [[`SL${worth(held.stop, picks.bracketText)}`, "stop"], ["×", "no-stop"]], "stop");
    for (const draw of boxes) draw();
  }

  function planLines() {  // The prices of the order you are planning
    const entry = planPrice(), at = (name) => (planPoints(name) ? roundTo(entry + planPoints(name) * (above(plan, name) ? 1 : -1), tick) : null);
    return { side: plan.side, size: Math.floor(Number(find("size").value)) || 0, entry, stop: at("stop"), target: at("target") };
  }
  function paintPlan(pen, chart, line) {
    const held = planLines(), kind = planKind(), waits = kind !== "Market";
    const color = held.side === "Long" ? colors.win : colors.loss, y = chart.yOf(held.entry), HIGH_HALF = 13;
    const button = (left, wide, y, act, { fill = colors.panel, edge = color, ink = color, text = "", shape = "round", half = HIGH_HALF }) => {
      pen.beginPath();
      if (shape === "arrow") {  // Points at the price
        pen.moveTo(left + 5, y - half);
        pen.lineTo(left + wide - 10, y - half);
        pen.lineTo(left + wide, y);
        pen.lineTo(left + wide - 10, y + half);
        pen.lineTo(left + 5, y + half);
        pen.quadraticCurveTo(left, y + half, left, y + half - 5);
        pen.lineTo(left, y - half + 5);
        pen.quadraticCurveTo(left, y - half, left + 5, y - half);
        pen.closePath();
      } else pen.roundRect(left, y - half, wide, half * 2, half);
      pen.fillStyle = fill;
      pen.fill();
      pen.strokeStyle = edge;
      pen.lineWidth = 1.5;
      pen.stroke();
      pen.fillStyle = ink;
      pen.textAlign = "center";
      pen.fillText(text, left + (wide - (shape === "arrow" ? 6 : 0)) / 2, y + 0.5);
      chart.areas.push({ left, right: left + wide, top: y - half, bottom: y + half, act });
    };

    // How wide is everything, and where does it start?
    const word = held.side === "Long" ? "Buy" : "Sell", count = String(held.size || "?");
    const send = pen.measureText(word).width + 26, size = pen.measureText(count).width + 18, name = pen.measureText(kind).width + 28;
    const whole = 26 + 6 + send + 6 + 26 + 8 + size + name;
    const left = Math.max(8, { left: 12, center: (chart.plot.width - whole) / 2, right: chart.plot.width - 30 - whole }[picks.side]);
    const tagLeft = left + whole - size - name;

    // The stop and target: a line when they are on, or a gray tag you can pull away from the order
    // A tag is always exactly at its price. Close to the order it slides to the left, so nothing is covered
    const near = (distance, from, to) => Math.max(0, Math.min(1, (from - Math.abs(distance)) / (from - to)));
    let first = null;
    const boxes = [];  // The lines come first, so they don't run through the text
    for (const [part, text, ink] of [["stop", "SL", colors.loss], ["target", "TP", colors.win]]) {
      const price = held[part], up = above(held, part);
      if (price === null) {
        pen.globalAlpha = 0.75;
        button(tagLeft, 48, y + (up ? -30 : 30), `plan-${part}`, { text: `\u2807 ${text}`, edge: colors.muted, ink: colors.muted, shape: "arrow", half: 11 });
        pen.globalAlpha = 1;
        continue;
      }
      const lineY = chart.yOf(price), points = Math.abs(price - held.entry), sign = part === "stop" ? "-" : "+";
      const worth = { none: "", points: ` ${sign}${priceText(points)}` }[picks.bracketText] ?? ` ${money(profit(price, { ...held, size: held.size || 1 }))}`;
      const wide = pen.measureText(`\u2807 ${text}${worth}`).width + 24;
      let start = Math.min(tagLeft, chart.plot.width - wide - 38), beside = left - wide - 34;
      if (first) beside -= near(lineY - first.y, 40, 25) * first.moved * (first.wide + 32);  // Both close? Then next to each other
      const moved = beside > 4 ? near(lineY - y, 42, 27) : 0;  // Without room it goes behind the order, like on TradingView
      start = Math.max(4, start + (beside - start) * moved);
      first = { y: lineY, wide, moved };
      line(0, lineY, chart.plot.width, lineY, ink, [6, 3], 1.2);
      chart.lines.push({ y: lineY, act: `plan-${part}` });
      const from = start;
      boxes.push(() => {
        button(from, wide, lineY, `plan-${part}`, { text: `\u2807 ${text}${worth}`, edge: ink, ink, shape: "arrow", half: 11 });
        button(from + wide + 4, 22, lineY, `plan-no-${part}`, { text: "\u00d7", edge: ink, ink, half: 11 });
      });
    }

    // The order itself. Its buttons go before the tags
    line(0, y, chart.plot.width, y, color, waits ? [6, 3] : [2, 3], 1.4);
    for (const draw of boxes) draw();
    const tags = chart.areas.splice(0);
    if (waits) chart.lines.push({ y, act: "plan" });
    const solid = isBright(color) ? "#111111" : "#ffffff";
    button(left, 26, y, "plan-hide", { text: "\u2212" });
    button(left + 32, send, y, "plan-send", { text: word, fill: color, ink: solid });
    button(left + 32 + send + 6, 26, y, "plan-flip", { text: "\u21c5" });
    button(tagLeft, size + name, y, waits ? "plan" : "none", { shape: "arrow" });
    chart.areas.unshift({ left: tagLeft, right: tagLeft + size, top: y - HIGH_HALF, bottom: y + HIGH_HALF, act: "plan-size" });
    pen.fillStyle = color;
    pen.fillText(count, tagLeft + size / 2, y + 0.5);
    pen.fillText(kind, tagLeft + size + (name - 8) / 2, y + 0.5);
    chart.areas.push(...tags);
    line(tagLeft + size, y - HIGH_HALF, tagLeft + size, y + HIGH_HALF, color, [], 1);
    pen.beginPath();
    pen.arc(chart.plot.width - 12, y, 4, 0, 7);
    pen.fillStyle = color;
    pen.fill();
  }

  function paintRuler(pen, chart, { points: [[time1, price1], [time2, price2]] }, write) {
    const [x1, y1, x2, y2] = [chart.xOf(time1), chart.yOf(price1), chart.xOf(time2), chart.yOf(price2)];
    const change = price2 - price1, color = change >= 0 ? colors.win : colors.loss;
    pen.globalAlpha = 0.18;
    pen.fillStyle = color;
    pen.fillRect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
    pen.globalAlpha = 1;
    const bars = indexOf(time2) - indexOf(time1), sign = change >= 0 ? "+" : "-";
    const words = [`${sign}${priceText(Math.abs(change))} points (${sign}${(Math.abs(change) / price1 * 100).toFixed(2)}%)`,
      `${dollars(change * point)} for 1 ${setup.contract}`, `${Math.abs(bars)} candles`];
    const wide = Math.max(...words.map((text) => pen.measureText(text).width)) + 20;
    const middle = Math.max(wide / 2 + 4, Math.min(chart.plot.width - wide / 2 - 4, (x1 + x2) / 2));
    const top = Math.max(4, Math.min(chart.plot.height - 62, change >= 0 ? y2 - 64 : y2 + 8));
    pen.fillStyle = colors.raised;
    pen.fillRect(middle - wide / 2, top, wide, 56);
    words.forEach((text, i) => write(text, middle, top + 12 + i * 16, colors.text, "center"));
  }

  // ----- Every frame -----
  let frameAsked = false, lastFrame = 0;
  function wake() {
    if (frameAsked || !loaded) return;
    frameAsked = true;
    requestAnimationFrame(tickFrame);
  }
  function tickFrame(time) {
    frameAsked = false;
    const passed = Math.min(100, Math.max(1, time - lastFrame));
    lastFrame = time;
    if (busy) return;
    if (playing || stepping) run(passed);
    showMoving();
    for (const { canvas, plot, feed } of charts) if (feed) Object.assign(plot, { width: canvas.clientWidth - RIGHT, height: canvas.clientHeight - BOTTOM });
    const more = animate(passed);
    loadOlder();
    findDivergences();
    for (const chart of charts) if (chart.feed) draw(chart);
    showNumbers();
    if (playing || stepping || more) wake();
  }

  const put = (id, text, className) => {
    const spot = find(id);
    if (spot.textContent !== text) spot.textContent = text;
    if (className !== undefined && spot.className !== className) spot.className = className;
  };
  const tone = (value) => (value > 0.004 ? "win" : value < -0.004 ? "loss" : "");
  let hadOrder = false;
  function showNumbers() {  // The replay bar and the panel on the right
    const now = marketTime(), price = live();
    put("clock", `${dayText(now)}, ${clockText(now, true)}`);
    put("price", priceText(price));
    const total = trades.reduce((sum, trade) => sum + trade.pnl, 0);
    put("total", money(total), tone(total));
    showAccount(price);
    const busyNow = Boolean(position || order);
    if (hadOrder && !busyNow && picks.preview) openPlan();
    hadOrder = busyNow;
    find("flat").hidden = Boolean(position || order || status);
    find("sides").hidden = !picks.sides || Boolean(position || order || status);
    find("held").hidden = !position;
    find("pending").hidden = !order;
    find("brackets").hidden = !(position || order);
    if (position) {
      const pnl = profit(price);
      put("held-text", `${position.side} ${position.size} from ${priceText(position.entry)}`);
      put("open-pnl", money(pnl), "figure " + tone(pnl));
      find("half").hidden = position.size < 2;
    }
    if (order) put("pending-text", `${order.side === "Long" ? "Buy" : "Sell"} ${order.kind.toLowerCase()} ${order.size} at ${priceText(order.price)}`);
    if (position || order) {
      for (const name of ["stop", "target"]) {
        const field = find(`${name}-price`), value = String((position || order)[name] ?? "");
        if (document.activeElement !== field && field.value !== value) field.value = value;
      }
    } else showRisk();
  }
  function showAccount(price) {  // Balance, and how far you are from every limit
    find("account").hidden = !account;
    find("ended").hidden = !status || Boolean(position);
    if (!account) return;
    const now = accountNow(), open = position ? profit(price) : 0, balance = now.balance + open;
    const made = balance - account.balance, today = now.today + open;
    put("balance", dollars(balance), "figure");
    const bar = (id, on, text, part) => {
      find(id).hidden = !on;
      if (!on) return;
      put(`${id}-text`, text);
      find(id).classList.toggle("low", part < 0.3);
      find(id).style.setProperty("--part", `${Math.round(Math.max(0, Math.min(1, part)) * 1000) / 10}%`);
    };
    bar("to-target", account.target !== null, `${dollars(Math.max(0, account.target - made))} to go`, made / account.target);
    bar("to-loss", account.loss !== null, `${dollars(Math.max(0, balance - now.floor))} left`, (balance - now.floor) / account.loss);
    bar("to-daily", account.daily !== null, `${dollars(Math.max(0, account.daily + today))} left`, (account.daily + today) / account.daily);
    const more = (account.min_days || 0) - now.days;
    const note = status || account.target === null || now.balance - account.balance < account.target ? ""
      : more > 0 ? `Target reached. Trade on ${more} more day${more > 1 ? "s" : ""} to pass.`
      : `Target reached, but your best day may only be ${account.best_day}% of your profit. Keep going to pass.`;
    put("account-note", note);
    if (status) put("ended-text", status === "passed" ? "You passed this account!" : "This account failed.", status === "passed" ? "win" : "loss");
  }

  function showRisk() {
    const contracts = Number(find("size").value) || 0;
    const worth = (name) => (find(`use-${name}`).checked ? Number(find(`${name}-points`).value) * contracts * point : 0);
    put("risk", [worth("stop") > 0 && `Risk ${dollars(worth("stop"))}`, worth("target") > 0 && `target ${dollars(worth("target"))}`].filter(Boolean).join(", "));
  }

  // ----- Drawing tools -----
  let tool = "cursor", draft = null, selected = null, ruler = null, hidden = false, choosing = false;
  let past = [], future = [], present = JSON.stringify(drawings);

  const drawn = () => drawings.filter((item) => item.type !== "alert");  // Alerts aren't drawings, so they stay
  function removeDrawings() {
    drawings = drawings.filter((item) => item.type === "alert");
    selected = null;
    remember();
    say("All drawings are gone. Undo (Ctrl+Z) brings them back.");
  }

  function remember() {  // Call this after every change, so you can undo it
    const now = JSON.stringify(drawings);
    if (now !== present) {
      past.push(present);
      if (past.length > 100) past.shift();
      present = now;
      future = [];
      clearTimeout(drawTimer);
      drawTimer = setTimeout(saveDrawings, 600);
    }
    showTools();
    wake();
  }
  function travel(from, to) {  // Undo and redo
    if (!from.length) return;
    to.push(present);
    present = from.pop();
    drawings = JSON.parse(present);
    selected = null;
    saveDrawings();
    showTools();
    wake();
  }
  function pick(name) {
    tool = name;
    draft = null;
    ruler = null;
    choosing = false;
    if (name !== "cursor") { selected = null; hidden = false; }
    showTools();
    wake();
  }
  function select(drawing) {
    selected = drawing;
    showTools();
    wake();
  }
  function showTools() {
    for (const button of all("[data-tool]")) button.setAttribute("aria-pressed", button.dataset.tool === tool);
    find("magnet").setAttribute("aria-pressed", picks.magnet);
    find("hide").setAttribute("aria-pressed", hidden);
    find("undo").disabled = !past.length;
    find("redo").disabled = !future.length;
    find("wipe").disabled = !drawn().length;
    find("picked").hidden = !selected;
    if (selected) {
      find("trade-this").hidden = !isPlan(selected);
      find("edit-text").hidden = selected.type !== "text";
      for (const button of all("[data-color]")) button.setAttribute("aria-pressed", button.dataset.color === selected.color);
    }
    desk.classList.toggle("drawing", tool !== "cursor" || choosing);
  }

  function snap(chart, x, y, exact) {  // The time and price under your mouse
    const index = indexAt(x, chart);
    if (exact) return [Math.round(timeAt(index)), chart.priceAt(y)];
    const time = timeAt(Math.round(index));
    let price = roundTo(chart.priceAt(y), tick);
    const candle = picks.magnet && chart.feed.candles.byTime.get(time);
    if (candle) {  // The magnet pulls you to the open, high, low or close
      const best = [OPEN, HIGH, LOW, CLOSE].map((part) => candle[part]).reduce((a, b) => (Math.abs(chart.yOf(a) - y) <= Math.abs(chart.yOf(b) - y) ? a : b));
      if (Math.abs(chart.yOf(best) - y) < 22) price = best;
    }
    return [time, price];
  }

  function startDrawing(chart, x, y) {
    const spot = snap(chart, x, y, tool === "brush");
    const fresh = { type: tool, on: chart.feed.market, color: picks.color || COLORS[0], points: [spot] };
    if (["level", "ray", "upright"].includes(tool)) return finishDrawing(fresh);
    if (tool === "text") return writeText(chart, fresh, x, y);
    if (isPlan(fresh)) {
      const up = tool === "long" ? 1 : -1, end = timeAt(Math.round(indexAt(x, chart)) + Math.max(8, Math.round(150 / view.slot)));
      const points = (name) => Math.max(tick, Number(find(`${name}-points`).value) || setup.stop);
      fresh.points.push([end, roundTo(spot[1] + points("target") * up, tick)], [end, roundTo(spot[1] - points("stop") * up, tick)]);
      return finishDrawing(fresh);
    }
    draft = fresh;
    if (tool !== "brush") draft.points.push([...spot]);
  }
  function finishDrawing(drawing) {
    draft = null;
    if (drawing.type === "ruler") ruler = drawing;
    else if (drawing.type !== "brush" || drawing.points.length > 1) {
      drawings.push(drawing);
      selected = drawing;
    }
    if (drawing.type !== "brush") tool = "cursor";  // The brush stays on, so you can keep drawing
    else selected = null;
    remember();
  }

  function writeText(chart, drawing, x, y) {  // Opens a text field on the chart
    const field = document.createElement("input");
    Object.assign(field, { className: "typing", maxLength: 200, value: drawing.text || "", placeholder: "Type here" });
    field.setAttribute("aria-label", "Text on the chart");
    field.style.left = `${Math.min(x, chart.plot.width - 190)}px`;
    field.style.top = `${chart.canvas.offsetTop + y - 17}px`;
    const isNew = drawing.text === undefined;
    let done = false;
    const end = (keepIt) => {
      if (done) return;
      done = true;
      const text = field.value.trim();
      field.remove();
      if (keepIt && text) {
        drawing.text = text;
        if (isNew) return finishDrawing(drawing);
      } else if (keepIt && !isNew) drawings = drawings.filter((item) => item !== drawing);
      tool = "cursor";
      if (!drawings.includes(selected)) selected = null;
      remember();
    };
    field.onkeydown = (event) => {
      event.stopPropagation();
      if (event.key === "Enter") end(true);
      if (event.key === "Escape") end(false);
    };
    field.onblur = () => end(true);
    chart.box.append(field);
    setTimeout(() => field.focus());
  }

  // ----- Mouse and touch -----
  let drag = null;
  function endPan() {  // Back at the newest candle? Then keep following it
    view.glide = 0;
    const ahead = view.right - (main.candles.list.length - 1);
    if (ahead >= 0) Object.assign(view, { follow: true, shift: 0, gap: Math.max(20, ahead * view.slot) });
  }
  const under = (drawing, chart, x, y) => drawing.on === chart.feed.market && touches(drawing, chart, x, y);

  function whatIsAt(chart, x, y) {  // What you would grab here
    if (x > chart.plot.width) return { kind: "scale" };
    if (y > chart.plot.height) return { kind: "times" };
    if (choosing || tool !== "cursor") return { kind: "draw" };
    const area = chart.areas.find((spot) => x >= spot.left && x <= spot.right && y >= spot.top && y <= spot.bottom);
    if (area && area.act !== "none") return { kind: "act", act: area.act };
    if (selected && !hidden && selected.on === chart.feed.market) {
      const handle = handlesOf(selected, chart).findIndex(([hx, hy]) => Math.hypot(hx - x, hy - y) < 10);
      if (handle >= 0) return { kind: "handle", handle };
    }
    const near = chart.lines.reduce((best, spot) => (!best || Math.abs(spot.y - y) < Math.abs(best.y - y) ? spot : best), null);
    if (near && Math.abs(near.y - y) < 5) return { kind: "act", act: near.act };
    const drawing = !hidden && [...drawings].reverse().find((item) => under(item, chart, x, y));
    return drawing ? { kind: "drawing", drawing } : { kind: "pan" };
  }

  const buttons = {
    reverse: () => {  // Out of this trade, and into the same one the other way
      const { side, size } = position, ticket = readTicket();
      if (!ticket) return;
      closeTrade(live(), "Closed");
      if (!refusal(size)) placeAt(side === "Long" ? "Short" : "Long", "Market", live(), { ...ticket, count: size });
    },
    close: () => closeTrade(live(), "Closed"),
    cancel: () => { order = null; save(); },
    "no-stop": () => { moveLine("stop", null); save(); },
    "no-target": () => { moveLine("target", null); save(); },
    "plan-hide": () => { plan.open = false; },
    "plan-flip": () => {  // Buy instead of sell. A waiting order goes to the other side of the price
      plan.side = plan.side === "Long" ? "Short" : "Long";
      if (planKind() !== "Market") find("order-price").value = roundTo(2 * live() - planPrice(), tick);
    },
    "plan-size": () => { find("size").focus(); find("size").select(); },
    "plan-no-stop": () => movePlanLine("stop", null),
    "plan-no-target": () => movePlanLine("target", null),
  };

  for (const chart of charts) {
    const { canvas } = chart;
    const spot = (event) => { const box = canvas.getBoundingClientRect(); return [event.clientX - box.left, event.clientY - box.top]; };

    canvas.addEventListener("mousedown", (event) => event.preventDefault());  // Keeps the cursor in a new text field
    canvas.addEventListener("pointerdown", (event) => {
      if (!loaded || busy || event.button > 0) return;
      const [x, y] = spot(event);
      if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
      canvas.setPointerCapture(event.pointerId);
      view.glide = 0;
      const found = whatIsAt(chart, x, y);
      ruler = null;
      drag = { ...found, chart, x, y, startX: x, startY: y, moved: false, when: event.timeStamp, act: null };

      if (found.kind === "draw") {
        if (choosing) {
          choosing = false;
          drag = null;
          showTools();
          jumpTo(timeAt(Math.min(main.candles.list.length - 1, Math.round(indexAt(x, chart)))) + picks.frame * 60);
        } else if (draft) {
          draft.points[1] = snap(chart, x, y);  // The second click
          finishDrawing(draft);
          drag = null;
        } else startDrawing(chart, x, y);
      } else if (found.kind === "act") {
        if (buttons[found.act]) {
          buttons[found.act]();
          drag = null;
        } else {
          drag.act = found.act;
          const held = position || order || planLines(), price = held[found.act.replace("plan-", "")] ?? (/stop|target/.test(found.act) ? null : held.price ?? held.entry);
          drag.off = price === null ? 0 : y - chart.yOf(price);  // So the line doesn't jump to your mouse
        }
      } else if (found.kind === "handle") {
        drag.copy = JSON.stringify(selected.points);
      } else if (found.kind === "drawing") {
        select(found.drawing);
        drag.copy = JSON.stringify(found.drawing.points);
        drag.index = indexAt(x, chart);
        drag.price = chart.priceAt(y);
      } else if (found.kind === "scale") {
        drag.range = { high: chart.high, low: chart.low };
      } else if (found.kind === "times") {
        Object.assign(view, { goal: view.slot, anchor: null });
        Object.assign(drag, { slot: view.slot, gap: view.gap });
      } else {
        select(null);
        Object.assign(view, { goal: view.slot, anchor: null });  // A zoom that is still going stops here
        Object.assign(drag, { right: view.right, range: chart.manual && { ...chart.manual } });
      }
      wake();
    });

    canvas.addEventListener("pointermove", (event) => {
      if (!loaded || busy) return;
      const [x, y] = spot(event);
      hover = x < chart.plot.width && y < chart.plot.height && x >= 0 && y >= 0 ? { chart, x, y } : null;
      if (draft && draft.on === chart.feed.market) {
        if (draft.type === "brush") { if (drag) draft.points.push(snap(chart, x, y, true)); }
        else draft.points[1] = snap(chart, x, y);
      }
      if (drag && drag.chart === chart) {
        if (Math.hypot(x - drag.startX, y - drag.startY) > 4) drag.moved = true;
        if (drag.moved) dragTo(chart, x, y, event);
      } else {
        const { kind, act } = whatIsAt(chart, x, y);
        canvas.style.cursor = kind === "times" ? "ew-resize" : kind === "scale" || (kind === "act" && !buttons[act] && act !== "plan-send") ? "ns-resize" : kind === "act" || kind === "drawing" || kind === "handle" ? "pointer" : "crosshair";
      }
      wake();
    });

    function stretchPrices(chart, { high, low }, times) {
      const middle = (high + low) / 2, half = Math.max(tick * 4, (high - low) / 2 * Math.max(0.1, times));
      chart.manual = { high: middle + half, low: middle - half };
    }

    function dragTo(chart, x, y, event) {
      if (drag.kind === "pan") {
        view.follow = false;
        view.right = drag.right - (x - drag.startX) / view.slot;
        const time = Math.max(1, event.timeStamp - drag.when);
        drag.speed = 0.6 * (drag.speed || 0) + 0.4 * (x - drag.x) / time;
        Object.assign(drag, { x, when: event.timeStamp });
        if (drag.range) {
          const change = (y - drag.startY) / chart.plot.height * (drag.range.high - drag.range.low);
          chart.manual = { high: drag.range.high + change, low: drag.range.low + change };
        }
        canvas.style.cursor = "grabbing";
      } else if (drag.kind === "scale") {  // Drag the prices to make the candles taller or flatter
        stretchPrices(chart, drag.range, (chart.plot.height * 1.2 - drag.startY) / Math.max(1, chart.plot.height * 1.2 - Math.min(y, chart.plot.height)));
      } else if (drag.kind === "times") {  // Drag the times to make the candles wider or thinner. The right edge stays where it is
        const far = (place) => Math.max(20, chart.plot.width - place);
        view.slot = view.goal = Math.max(THINNEST, Math.min(WIDEST, drag.slot * far(x) / far(drag.startX)));
        view.gap = drag.gap * view.slot / drag.slot;
      } else if (drag.act) {
        const price = chart.priceAt(y - drag.off);
        if (drag.act === "plan" || drag.act === "plan-send") movePlan(price);
        else if (drag.act === "plan-stop" || drag.act === "plan-target") movePlanLine(drag.act.slice(5), price);
        else if (drag.act === "order") { if (order) moveOrder(price); } else if (position || order) moveLine(drag.act, price);
      } else if (drag.kind === "handle" && selected) {
        const [time, price] = snap(chart, x, y);
        moveHandle(selected, drag.handle, time, price, tick);
      } else if (drag.kind === "drawing" && selected) {
        const bars = Math.round(indexAt(x, chart) - drag.index), change = roundTo(chart.priceAt(y) - drag.price, tick);
        const exact = selected.type === "brush";
        selected.points = JSON.parse(drag.copy).map(([time, price]) => [timeAt(indexOf(time, exact) + bars), price + change]);
      }
    }

    function letGo(event) {
      const last = drag;
      drag = null;
      if (!last || !loaded) return;
      if (draft && (draft.type === "brush" || last.moved)) finishDrawing(draft);
      else if (last.kind === "pan" && last.moved) {
        const still = event.timeStamp - last.when > 60;
        view.glide = still ? 0 : Math.max(-4, Math.min(4, last.speed || 0));
        if (Math.abs(view.glide) <= 0.05) endPan();
      } else if (last.act === "plan-send") {  // A click sends it, and moving it doesn't
        if (!last.moved && event.type === "pointerup" && planShown()) place(plan.side);
      } else if (last.act) { if (!last.act.startsWith("plan")) save(); }
      else if ((last.kind === "handle" || last.kind === "drawing") && last.moved) remember();
      canvas.style.cursor = "crosshair";
      wake();
    }
    canvas.addEventListener("pointerup", letGo);
    canvas.addEventListener("pointercancel", letGo);
    canvas.addEventListener("pointerleave", () => { hover = null; wake(); });

    canvas.addEventListener("dblclick", (event) => {
      const [x, y] = spot(event);
      if (x > chart.plot.width) chart.manual = null;  // Back to the automatic scale
      else if (y > chart.plot.height) resetTimes();
      else if (selected && selected.type === "text" && under(selected, chart, x, y)) editText();
      wake();
    });

    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      if (!loaded) return;
      const [x] = spot(event);
      if (x > chart.plot.width) stretchPrices(chart, { high: chart.high, low: chart.low }, Math.exp(Math.max(-150, Math.min(150, event.deltaY)) * 0.0012));
      else if (Math.abs(event.deltaX) > Math.abs(event.deltaY) || event.shiftKey) {  // Sideways: look back
        Object.assign(view, { follow: false, goal: view.slot, anchor: null });
        view.right += (event.deltaX || event.deltaY) / view.slot;
        endPan();
      } else {
        const amount = event.deltaMode ? event.deltaY * 30 : event.deltaY;
        view.goal = Math.max(THINNEST, Math.min(WIDEST, view.goal * Math.exp(-Math.max(-150, Math.min(150, amount)) * 0.0018)));
        view.anchor = { x, index: indexAt(x, chart) };
        view.glide = 0;
      }
      wake();
    }, { passive: false });

    canvas.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      if (!loaded || busy) return;
      drag = draft = null;
      openMenu(chart, ...spot(event), event.clientX, event.clientY);
    });
  }

  const click = (id, work) => { find(id).onclick = () => { if (loaded) work(); }; };

  // ----- The menu of the right mouse button -----
  let locked = null;  // The time where the vertical line of the mouse stays
  const menu = find("context");

  function addAlert(chart, price) {
    drawings.push({ type: "alert", on: chart.feed.market, color: "#d9982b", points: [[timeAt(main.candles.list.length - 1), price]] });
    remember();
    say(`Alert added at ${priceText(price)}`);
  }
  async function copyPrice(price) {
    try { await navigator.clipboard.writeText(String(price)); say(`Copied ${priceText(price)}`); } catch { say("Your browser didn't allow copying."); }
  }
  function waitingOrders(price) {  // The two orders that can wait at this price
    return price > live() ? [["Short", "Limit"], ["Long", "Stop"]] : [["Long", "Limit"], ["Short", "Stop"]];
  }

  function openMenu(chart, x, y, left, top) {
    y = Math.min(y, chart.plot.height);
    const price = roundTo(chart.priceAt(y), tick), time = timeAt(Math.round(indexAt(Math.min(x, chart.plot.width), chart)));
    const drawing = !hidden && [...drawings].reverse().find((item) => under(item, chart, x, y));
    if (drawing) select(drawing);
    const orders = [];
    if (chart.isMain && position) {
      const name = above(position, "target") === (price > live()) ? "target" : "stop";
      orders.push([`Move ${name === "stop" ? "stop loss" : "take profit"} to ${priceText(price)}`, "", () => { moveLine(name, price); save(); }], ["Close trade", "", buttons.close]);
    } else if (chart.isMain && order) orders.push(["Cancel order", "", buttons.cancel]);
    else if (chart.isMain && !status) {
      for (const [side, kind] of waitingOrders(price)) {
        orders.push([`${side === "Long" ? "Buy" : "Sell"} ${find("size").value} ${setup.contract} @ ${priceText(price)} ${kind.toLowerCase()}`, side === "Long" ? "Alt + Shift + B" : "Alt + Shift + S", () => placeAt(side, kind, price)]);
      }
    }
    const shown = picks.smt || picks.opens || picks.sessions;
    const lines = [
      ...(drawing ? [[`Delete this ${drawing.type === "alert" ? "alert" : "drawing"}`, "Delete", removeSelected], null] : []),
      ["Reset chart view", "Alt + R", resetView],
      ...(drawn().length ? [[`Remove all drawings (${drawn().length})`, "", removeDrawings]] : []), null,
      [`Copy price ${priceText(price)}`, "", () => copyPrice(price)], null,
      [`Add alert on ${symbolOf(chart.feed.market)} at ${priceText(price)}`, "Alt + A", () => addAlert(chart, price)], ...orders, null,
      [locked === null ? "Lock vertical cursor line by time" : "Unlock vertical cursor line", "", () => { locked = locked === null ? time : null; }], null,
      ["Table view", "", () => showTable(chart)],
      ["Object tree", "", showObjects],
      ...[...Object.keys(LOOKS), ...(picks.myLook ? ["My template"] : [])].map((name) => [`Chart template: ${name}`, "", () => { Object.assign(picks, LOOKS[name] || picks.myLook); changeLook(); keep(); }]), null,
      [shown ? "Hide indicators" : "Show indicators", "", () => { picks.smt = picks.opens = picks.sessions = !shown; changeLook(); keep(); }], null,
      ["Settings…", "", () => openSettings()],
    ];
    menu.replaceChildren(...lines.map((item) => {
      if (!item) return document.createElement("hr");
      const [text, keys, work] = item, button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitem");
      button.append(text, Object.assign(document.createElement("small"), { textContent: keys }));
      button.onclick = () => { closeMenus(); work(); wake(); };
      return button;
    }));
    closeMenus();
    menu.hidden = false;
    menu.style.left = `${Math.max(4, Math.min(left, innerWidth - menu.offsetWidth - 4))}px`;
    menu.style.top = `${Math.max(4, Math.min(top, innerHeight - menu.offsetHeight - 4))}px`;
    menu.focus({ preventScroll: true });
  }
  menu.addEventListener("keydown", (event) => {
    const items = [...menu.querySelectorAll("button")], at = items.indexOf(document.activeElement);
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (event.key === "Escape") closeMenus();
    else if (step) items[at < 0 ? (step > 0 ? 0 : items.length - 1) : (at + step + items.length) % items.length].focus();
    else return;
    event.preventDefault();
    event.stopPropagation();
  });

  // ----- Lists in a window: the candles as a table, and your drawings -----
  function openList(title, names, rows) {
    const cells = (kind, values) => {
      const row = document.createElement("tr");
      for (const value of values) {
        const cell = document.createElement(kind);
        cell.append(value);
        row.append(cell);
      }
      return row;
    };
    find("list-title").textContent = title;
    find("list-rows").replaceChildren(...(rows.length ? [cells("th", names), ...rows.map((row) => cells("td", row))] : [cells("td", ["Nothing here yet."])]));
    if (!find("list").open) find("list").showModal();
  }
  function showTable(chart) {
    const rows = [];
    for (let i = main.candles.list.length - 1; i >= 0 && rows.length < 500; i--) {
      const candle = candleAt(chart, i);
      if (candle) rows.push([`${dayText(candle[TIME])} ${clockText(candle[TIME])}`, ...[OPEN, HIGH, LOW, CLOSE].map((part) => priceText(candle[part])), candle[VOLUME].toLocaleString("en-US")]);
    }
    openList(`${symbolOf(chart.feed.market)}, the last ${rows.length} candles`, ["Time", "Open", "High", "Low", "Close", "Volume"], rows);
  }
  function showObjects() {
    const words = { line: "Trend line", ray: "Horizontal ray", level: "Horizontal line", upright: "Vertical line", box: "Rectangle", fib: "Fib retracement",
      long: "Long plan", short: "Short plan", brush: "Brush", text: "Text", alert: "Alert" };
    openList("Drawings and alerts", ["What", "Market", "Price", ""], drawings.map((drawing) => {
      const button = Object.assign(document.createElement("button"), { type: "button", className: "delete small", textContent: "Delete" });
      button.onclick = () => { drawings = drawings.filter((item) => item !== drawing); if (selected === drawing) selected = null; remember(); showObjects(); };
      return [words[drawing.type] + (drawing.text ? `: ${drawing.text}` : ""), symbolOf(drawing.on), priceText(roundTo(drawing.points[0][1], tick)), button];
    }));
  }
  find("list-close").onclick = () => find("list").close();

  // ----- Settings -----
  let keepsPlan = picks.preview;
  function changeLook() {
    if (picks.preview !== keepsPlan) plan.open = keepsPlan = picks.preview;
    for (const name of ["smt", "opens", "sessions"]) find(name).checked = picks[name];
    if (view.follow) view.gap = picks.right * view.slot;
    readColors();
    wake();
  }

  const RULES = ["balance", "target", "loss", "daily", "minis", "best_day", "min_days"];
  function readAccount() {  // The Account tab as the server wants it, or null for no account
    if (!find("rule-balance").value) return null;
    const rules = Object.fromEntries(RULES.map((name) => [name, find(`rule-${name}`).value === "" ? null : Number(find(`rule-${name}`).value)]));
    return { ...rules, trail: find("rule-trail").value, flat: find("rule-flat").checked };
  }
  function fillAccount(rules) {
    for (const name of RULES) find(`rule-${name}`).value = rules ? rules[name] ?? "" : "";
    find("rule-trail").value = rules ? rules.trail : "day";
    find("rule-flat").checked = Boolean(rules && rules.flat);
  }
  const sameRules = (a, b) => (!a || !b ? a === b : [...RULES, "trail", "flat"].every((name) => a[name] === b[name]));

  async function startAccount(rules) {  // Returns what went wrong, or ""
    if (position || order) return "Close your trade or cancel your order first.";
    if (rules && !RULES.every((name) => find(`rule-${name}`).checkValidity())) return "Some rules aren't right. Use numbers above 0, and leave a rule empty to turn it off.";
    if (rules && (rules.loss > rules.balance || rules.daily > rules.balance)) return "You can't lose more than your balance.";
    save();
    await saving;
    if (waiting.length) return "Your last trades aren't saved yet. Check that the journal is still running.";
    try {
      const answer = await post("account", JSON.stringify({ account: rules }));
      if (!answer.ok) throw new Error();
    } catch { return "The account couldn't be saved. Check that the journal is still running."; }
    [account, accountFrom, status, knownFor] = [rules, trades.length, "", ""];
    say(rules ? `You start with ${dollars(rules.balance)}.` : "This session has no account now.");
    wake();
    return "";
  }

  find("rule-preset").onchange = (event) => {
    const picked = setup.accounts[event.target.value];
    if (event.target.value) fillAccount(picked || null);
  };
  const openSettings = settingsWindow(find("chart-settings"), picks, {
    shownColor, change: changeLook, done: keep,
    account: {
      fill: () => { fillAccount(account); find("rule-preset").value = ""; },
      changed: () => !sameRules(readAccount(), account),
      start: () => startAccount(readAccount()),
    },
  });
  click("open-settings", () => openSettings());
  click("change-rules", () => openSettings("Account"));
  click("set-account", () => openSettings("Account"));
  click("again", async () => { fillAccount(account); const problem = await startAccount(account); if (problem) say(problem); });

  function editText() {
    const chart = charts.find((item) => item.feed && item.feed.market === selected.on);
    const [[x, y]] = spotsOf(selected, chart);
    writeText(chart, selected, x, y);
  }

  // ----- Buttons -----
  click("play", play);
  click("next", step);
  click("back", stepBack);
  click("open", goToOpen);
  click("last-open", () => { closeMenus(); backToOpen(); });
  click("newest", resetView);
  click("choose", () => { closeMenus(); pause(); pick("cursor"); choosing = true; showTools(); say("Click the candle you want to start from."); });
  click("jump", () => {
    const time = Date.parse(find("jump-to").value + "Z") / 1000;
    if (!time) return say("Pick a day and time first.");
    closeMenus();
    jumpTo(time);
  });
  find("jump-to").oninput = (event) => {
    if (!event.target.value) return;  // Not filled in completely yet
    picks.goal = event.target.value.slice(11, 16);
    keep();
    showGoal();
  };
  find("jump-to").closest("details").ontoggle = showGoal;  // You may have switched between 12 and 24 hours
  find("speed").value = picks.speed;
  if (find("speed").selectedIndex < 0) find("speed").value = picks.speed = "3";
  find("speed").onchange = (event) => { picks.speed = event.target.value; keep(); event.target.blur(); };
  find("frames").onclick = (event) => {
    const minutes = Number(event.target.value);
    if (!minutes || !loaded || busy) return;
    // Stay around the same moment when you are looking back
    const time = view.follow ? null : timeAt(view.right), edge = picks.keepLeft ? timeAt(indexAt(0, charts[0])) : null;
    picks.frame = minutes;
    keep();
    showFrames();
    rebuild();
    if (time !== null) view.right = indexOf(time, true);
    if (edge !== null) Object.assign(view, { follow: false, right: indexOf(edge, true) + charts[0].plot.width / view.slot });
    view.shift = 0;
  };
  function showFrames() {
    for (const button of find("frames").children) button.setAttribute("aria-pressed", Number(button.value) === picks.frame);
  }

  for (const name of ["smt", "opens", "sessions"]) {
    find(name).checked = picks[name];
    find(name).onchange = () => { picks[name] = find(name).checked; keep(); readColors(); wake(); };
  }
  if (find("second")) find("second").onchange = (event) => compare(event.target.value);
  const menus = all("details.menu");
  function closeMenus() { menus.forEach((item) => { item.open = false; }); menu.hidden = true; }
  document.addEventListener("pointerdown", (event) => {
    menus.forEach((item) => { if (!item.contains(event.target)) item.open = false; });
    if (!menu.contains(event.target)) menu.hidden = true;
  });

  for (const button of all("[data-tool]")) button.onclick = () => { if (loaded) pick(button.dataset.tool === tool ? "cursor" : button.dataset.tool); button.blur(); };
  click("magnet", () => { picks.magnet = !picks.magnet; keep(); showTools(); });
  click("hide", () => { hidden = !hidden; selected = null; showTools(); wake(); });
  click("undo", () => travel(past, future));
  click("redo", () => travel(future, past));
  click("wipe", removeDrawings);
  click("remove", removeSelected);
  click("edit-text", editText);
  for (const button of all("[data-color]")) button.onclick = () => { selected.color = picks.color = button.dataset.color; keep(); remember(); };
  function removeSelected() {
    drawings = drawings.filter((item) => item !== selected);
    selected = null;
    remember();
  }
  click("trade-this", () => {  // Turns a planned trade into a real order
    const ticket = readTicket();
    if (!ticket) return;
    if (position) return say("Close your trade first.");
    if (selected.on !== setup.market) return say(`You are trading ${setup.contract}, so draw your plan on the top chart.`);
    const [entry, target, stop] = selected.points.map(([, price]) => price), side = selected.type === "long" ? "Long" : "Short";
    const way = side === "Long" ? 1 : -1, ahead = (entry - live()) * way;
    const kind = Math.abs(ahead) < tick ? "Market" : ahead < 0 ? "Limit" : "Stop";
    if (kind === "Market" && ((live() - stop) * way <= 0 || (target - live()) * way <= 0)) return say("The price is already past your stop or target.");
    removeSelected();  // The order lines take its place. Undo brings the plan back
    startOrder(side, kind, ticket.count, kind === "Market" ? live() : entry, stop, target);
  });

  all(".buy").forEach((button) => { button.onclick = () => place("Long"); });
  all(".sell").forEach((button) => { button.onclick = () => place("Short"); });
  click("close", () => { if (position) buttons.close(); wake(); });
  click("half", () => { if (position && position.size > 1) closeTrade(live(), "Closed", Math.floor(position.size / 2)); wake(); });
  click("cancel", () => { buttons.cancel(); wake(); });
  click("even", () => {
    if (!position) return;
    if ((live() - position.entry) * (position.side === "Long" ? 1 : -1) <= 0) return say("You can move the stop to your entry once the trade is in profit.");
    moveLine("stop", position.entry);
    save();
    wake();
  });
  for (const name of ["stop", "target"]) {
    const field = find(`${name}-price`);
    field.onchange = () => {
      if (!position && !order) return;
      moveLine(name, field.value === "" ? null : Number(field.value));
      field.value = (position || order)[name] ?? "";
      save();
      wake();
    };
    find(`use-${name}`).onchange = () => { find(`${name}-points`).disabled = !find(`use-${name}`).checked; showRisk(); wake(); };
    find(`${name}-points`).oninput = () => { showRisk(); wake(); };
  }
  find("size").oninput = () => { showRisk(); wake(); };
  for (const button of all("[data-add]")) {
    button.onclick = () => { find("size").value = Math.max(1, Math.min(1000, (Math.floor(Number(find("size").value)) || 0) + Number(button.dataset.add))); showRisk(); wake(); };
  }
  find("kinds").onclick = (event) => {
    if (!event.target.value || !loaded) return;
    for (const button of find("kinds").children) button.setAttribute("aria-pressed", button === event.target);
    find("order-price-box").hidden = event.target.value === "Market";
    openPlan();
  };
  find("order-price").oninput = () => { sideOfPlan(); wake(); };
  click("show-results", () => showResults(find("results").hidden));
  function showResults(open) {
    find("results").hidden = !open;
    find("show-results").setAttribute("aria-expanded", open);
  }
  find("mode").onclick = () => document.querySelector(".theme").click();

  document.addEventListener("keydown", (event) => {
    const { key } = event, inField = event.target.closest("input, select, textarea");
    if (inField || !loaded || document.querySelector("dialog[open]")) return;
    const control = event.ctrlKey || event.metaKey;
    if (control && key.toLowerCase() === "z") event.shiftKey ? travel(future, past) : travel(past, future);
    else if (control && key.toLowerCase() === "y") travel(future, past);
    else if (control) return;
    else if (event.altKey) {
      const letter = key.toLowerCase(), name = { t: "line", h: "level", j: "ray", v: "upright" }[letter];
      const price = hover && roundTo(hover.chart.priceAt(hover.y), tick), side = { s: "Short", b: "Long" }[letter];
      if (event.shiftKey && side) {
        if (price && hover.chart.isMain && !position && !order && !status) placeAt(side, waitingOrders(price).find(([way]) => way === side)[1], price);
      } else if (letter === "r") resetView();
      else if (letter === "a") { if (price) addAlert(hover.chart, price); } else if (name) pick(name);
      else return;
    } else if (key === " " && !event.target.closest("button, summary, a")) play();
    else if (key === "ArrowRight") step();
    else if (key === "ArrowLeft") stepBack();
    else if (key === "Escape") { closeMenus(); pick("cursor"); select(null); say(""); plan.open = false; wake(); }
    else if ((key === "Delete" || key === "Backspace") && selected) removeSelected();
    else return;
    event.preventDefault();
  });

  new ResizeObserver(() => wake()).observe(find("charts"));
  new MutationObserver(() => { readColors(); wake(); }).observe(document.documentElement, { attributeFilter: ["data-theme"] });

  // ----- The second market -----
  async function compare(market) {
    const info = setup.others.find((item) => item.market === market);
    let feed = null;
    if (info) {
      feed = new Feed(info.market, info.size);
      try {
        await feed.start(main.now[TIME] + barSize * 60);
        while (feed.older && feed.first > main.first) await feed.loadOlder();
      } catch {
        say("The second chart couldn't be loaded.");
        feed = null;
      }
      if (feed && feed.at < 0) {
        say(`You don't have ${market} prices for this day.`);
        feed = null;
      }
    }
    main.candles?.back();
    other = feed;
    charts[1].box.hidden = !feed;
    charts[1].manual = null;
    charts[1].high = 0;
    if (find("second")) find("second").value = feed ? market : "";
    picks.second = market;
    keep();
    findOtherPath();
    rebuild();
  }

  // ----- Start -----
  (async () => {
    readColors();
    showFrames();
    showTools();
    try {
      await main.start(setup.now + barSize * 60);
      if (main.at < 0) throw new Error("empty");
      if (main.more && main.bars.length - main.at < 200) await main.loadNext();
    } catch {
      find("clock").textContent = "";
      say(`There are no ${setup.market} prices for this day anymore. Add them again on the Backtest page.`);
      return;
    }
    if (setup.part && main.next) {
      const { way, at } = setup.part;
      moving = { bar: main.next, way, path: makePath(main.next, way, tick), at: Math.min(at, LAST_MOVE - 1) };
    }
    const market = picks.second ?? setup.second;
    if (setup.others.some((item) => item.market === market)) await compare(market); else rebuild();
    loaded = true;
    plan.open = picks.preview;
    if (account && accountNow().status !== status) {  // You deleted a trade, for example
      status = accountNow().status;
      save();
    }
    wake();
    find("jump-to").value = new Date(marketTime() * 1000).toISOString().slice(0, 11) + picks.goal;
    showGoal();
    if (location.hash === "#results") showResults(true);
  })();
}
