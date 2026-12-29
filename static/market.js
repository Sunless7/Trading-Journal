// The market in the replay: prices, how a candle moves, and when orders get filled.
// Nothing in this file touches the page, so the rules are easy to check.
// A candle is a list: [time, open, high, low, close, volume]. Times are New York time, in seconds.
const [TIME, OPEN, HIGH, LOW, CLOSE, VOLUME] = [0, 1, 2, 3, 4, 5];
const HOUR = 3600, DAY = 24 * HOUR;
const LAST_MOVE = 35;  // A 1-minute candle moves 35 times before it is finished

const roundTo = (price, tick) => Number((Math.round(price / tick) * tick).toFixed(4));

// ---------- Time ----------

const dayStart = (time) => Math.floor((time - 18 * HOUR) / DAY) * DAY + 18 * HOUR;  // A futures day starts at 18:00
const candleStart = (time, minutes) => Math.floor((time - 18 * HOUR) / (minutes * 60)) * minutes * 60 + 18 * HOUR;
function weekStart(time) {  // Sunday 18:00
  const day = dayStart(time);
  return day - new Date(day * 1000).getUTCDay() * DAY;
}

// ---------- How a candle moves ----------

function random(seed) {  // The same seed always gives the same numbers, so a candle moves the same way every time
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let mixed = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}

// The price file only has 4 prices for each minute, so the moves in between are made up.
// The price goes from the open to the high and the low, in the order of "way", and ends at the close
function makePath(bar, way, tick) {
  const stops = way === "high" ? [bar[OPEN], bar[HIGH], bar[LOW], bar[CLOSE]] : [bar[OPEN], bar[LOW], bar[HIGH], bar[CLOSE]];
  const far = [0, 1, 2].map((i) => Math.abs(stops[i + 1] - stops[i]));
  const total = far[0] + far[1] + far[2];
  if (!total) return Array(LAST_MOVE + 1).fill(bar[OPEN]);
  const moves = far.map((distance) => 1 + Math.floor((LAST_MOVE - 3) * distance / total));
  moves[2] = LAST_MOVE - moves[0] - moves[1];

  const next = random(bar[TIME]);
  const path = [bar[OPEN]];
  for (let part = 0; part < 3; part++) {
    const [from, to] = [stops[part], stops[part + 1]];
    const count = moves[part];
    const walk = [0];
    for (let i = 1; i <= count; i++) walk.push(walk[i - 1] + next() - 0.5);
    for (let i = 1; i < count; i++) {
      const shake = (walk[i] - walk[count] * i / count) * far[part] * 0.35;
      const price = roundTo(from + (to - from) * i / count + shake, tick);
      path.push(Math.min(Math.max(from, to), Math.max(Math.min(from, to), price)));  // Never outside this part
    }
    path.push(to);
  }
  return path;
}

// Which side a candle visits first. Nobody can see that in a price file, so it is always the worse one for you:
// towards your stop when you are in a trade, and away from your order when one is waiting
function chooseWay(bar, position, order) {
  if (position) return position.side === "Long" ? "low" : "high";
  if (order) return order.side === "Long" ? "high" : "low";
  return bar[CLOSE] >= bar[OPEN] ? "low" : "high";
}

const unfinished = (bar, path, at) => {  // What a candle looks like while it is still moving
  let [high, low] = [path[0], path[0]];
  for (let i = 1; i <= at; i++) {
    if (path[i] > high) high = path[i];
    if (path[i] < low) low = path[i];
  }
  return [bar[TIME], path[0], high, low, path[at], Math.round(bar[VOLUME] * at / LAST_MOVE)];
};

// ---------- Orders ----------
// "jump" is true for the first price of a candle. The price can jump over your order there,
// and then you get the price after the jump

function checkExit(position, price, jump) {
  const way = position.side === "Long" ? 1 : -1;
  if (position.stop !== null && (price - position.stop) * way <= 0) return { price: jump ? price : position.stop, reason: "Stop" };
  if (position.target !== null && (price - position.target) * way >= 0) return { price: jump ? price : position.target, reason: "Target" };
  return null;
}

function checkOrder(order, price, jump) {  // The price you get in at, or null
  const below = (order.side === "Long") === (order.kind === "Limit");  // Does this order wait below the price?
  if (below ? price > order.price : price < order.price) return null;
  return jump ? price : order.price;
}

// ---------- Practice accounts ----------
// The rules are explained at ACCOUNTS in backtest.py

const CLOSING = 22 * HOUR + 600;  // 16:10, counted from 18:00

// How the account is doing, from its trades in the order you took them
function accountState(rules, trades, now) {
  let balance = rules.balance, floor = rules.loss === null ? 0 : rules.balance - rules.loss;
  let day = null, status = "";
  const days = [];  // The P&L of every day with trades
  const endDay = () => {  // The limit moves up with your balance, but never above where you started
    if (rules.loss !== null && rules.trail === "day") floor = Math.max(floor, Math.min(rules.balance, balance - rules.loss));
  };
  for (const trade of trades) {
    if (dayStart(trade.closed) !== day) {
      if (day !== null) endDay();
      day = dayStart(trade.closed);
      days.push(0);
    }
    balance += trade.pnl;
    days[days.length - 1] += trade.pnl;
    const made = balance - rules.balance, best = Math.max(...days);
    if (balance <= floor + 0.004) status = "failed";
    else if (rules.target !== null && made >= rules.target - 0.004 && days.length >= (rules.min_days || 0)
      && (rules.best_day === null || best <= made * rules.best_day / 100 + 0.004)) status = "passed";
    if (status) break;
  }
  const isToday = day === dayStart(now);
  if (!isToday && day !== null && !status) endDay();
  const today = isToday ? days[days.length - 1] : 0;
  return { balance, floor, today, status, days: days.length, best: Math.max(0, ...days),
    dayOver: rules.daily !== null && today <= 0.004 - rules.daily };
}

// The price where a trade has lost all that the account may still lose. "worth" is what one point is worth
// for the whole trade, and "fees" what the whole trade costs
function limitPrice(rules, state, position, worth, fees, tick) {
  const total = state.floor - state.balance, day = rules.daily === null ? -Infinity : -rules.daily - state.today;
  const way = position.side === "Long" ? 1 : -1;
  const exact = position.entry + way * (Math.max(total, day) + fees) / worth;
  const steps = (way > 0 ? Math.floor(exact / tick + 1e-6) : Math.ceil(exact / tick - 1e-6));
  return { price: roundTo(steps * tick, tick), reason: total >= day ? "Loss limit" : "Daily limit" };
}

// ---------- Candles ----------

class Candles {  // Puts small candles together into bigger ones, while they come in
  constructor(minutes) {
    Object.assign(this, { minutes, list: [], byTime: new Map(), undo: null });
  }

  merge(bar) {
    const time = candleStart(bar[TIME], this.minutes);
    const candle = this.list[this.list.length - 1];
    if (candle && candle[TIME] === time) {
      candle[HIGH] = Math.max(candle[HIGH], bar[HIGH]);
      candle[LOW] = Math.min(candle[LOW], bar[LOW]);
      candle[CLOSE] = bar[CLOSE];
      candle[VOLUME] += bar[VOLUME];
    } else {
      const fresh = [time, bar[OPEN], bar[HIGH], bar[LOW], bar[CLOSE], bar[VOLUME]];
      this.list.push(fresh);
      this.byTime.set(time, fresh);
    }
  }

  back() {  // Takes the unfinished part out again
    if (this.undo) this.undo();
    this.undo = null;
  }

  add(bar) {  // A finished candle
    this.back();
    this.merge(bar);
  }

  show(bar) {  // A candle that is still moving
    this.back();
    const count = this.list.length, last = this.list[count - 1], copy = last && [...last];
    this.merge(bar);
    this.undo = () => {
      if (this.list.length > count) this.byTime.delete(this.list.pop()[TIME]);
      else copy.forEach((value, i) => { last[i] = value; });
    };
  }
}

// ---------- The prices of one market ----------

class Feed {  // Loads a few days at a time
  constructor(market, size) {
    Object.assign(this, { market, size, loading: null });
    this.clear();
  }

  clear() {
    Object.assign(this, { bars: [], contracts: [], first: null, last: null, older: false, more: false, at: -1 });
  }

  async ask(question) {
    const answer = await fetch(`/backtest/prices/${this.market}/${this.size}?${question}`);
    if (!answer.ok) throw new Error("prices");
    return answer.json();
  }

  // Only one thing loads at a time
  once(work) {
    if (!this.loading) this.loading = work().finally(() => { this.loading = null; });
    return this.loading;
  }

  async start(end) {  // Loads the days before this moment and shows every candle that is finished by then
    if (this.loading) await this.loading.catch(() => {});
    const day = new Date((dayStart(end - 60) + DAY) * 1000).toISOString().slice(0, 10);
    const found = await this.ask(`until=${day}&count=${this.size <= 5 ? 10 : 60}`);
    this.clear();
    Object.assign(this, found);
    this.last = this.last || day;
    this.moveTo(end);
  }

  moveTo(end) {  // Finds the last candle that is finished at this time
    let [low, high] = [0, this.bars.length];
    while (low < high) {
      const middle = (low + high) >> 1;
      if (this.bars[middle][TIME] + this.size * 60 <= end) low = middle + 1; else high = middle;
    }
    this.at = low - 1;
  }

  loadNext() {
    return this.once(async () => {
      const { bars, contracts, last, more } = await this.ask(`after=${this.last}&count=3`);
      this.bars.push(...bars);
      this.contracts.push(...contracts);
      this.last = last || this.last;
      this.more = more;
    });
  }

  loadOlder() {
    return this.once(async () => {
      const { bars, contracts, first, older } = await this.ask(`before=${this.first}&count=10`);
      this.bars = bars.concat(this.bars);
      this.contracts = contracts.concat(this.contracts);
      this.first = first || this.first;
      this.older = older;
      this.at += bars.length;
    });
  }

  holds(time) { return this.bars.length > 0 && time >= this.bars[0][TIME] && time <= this.bars[this.bars.length - 1][TIME]; }
  get now() { return this.bars[this.at]; }
  get next() { return this.bars[this.at + 1]; }

  contractAt(time) {  // "H27, March 2027"
    let label = "";
    for (const [from, name] of this.contracts) if (from <= time) label = name;
    return label;
  }
}

// ---------- SMT divergence ----------

// Turning points: a high (or low) that 3 candles on both sides don't beat
function turningPoints(candles, part, way) {
  const found = [];
  for (let i = 3; i < candles.length - 3; i++) {
    let best = true;
    for (let j = i - 3; j <= i + 3 && best; j++) {
      const difference = (candles[j][part] - candles[i][part]) * way;
      if (j !== i && (difference > 0 || (difference === 0 && j < i))) best = false;
    }
    if (best) found.push(i);
  }
  return found;
}

// One market makes a higher high and the other a lower high, or the same with lows.
// Both lists must have the same times. Returns the two points of each one, for both markets
function findSmt(first, second) {
  const found = [];
  for (const [part, way, kind] of [[HIGH, 1, "Bearish"], [LOW, -1, "Bullish"]]) {
    for (const [leader, other, swap] of [[first, second, false], [second, first, true]]) {
      const points = turningPoints(leader, part, way);
      for (let i = 1; i < points.length; i++) {
        const [from, to] = [points[i - 1], points[i]];
        if (to - from > 60 || (leader[to][part] - leader[from][part]) * way <= 0) continue;
        // The other market may turn up to 3 candles earlier or later, so use its best price around there
        const near = (index) => [-3, -2, -1, 0, 1, 2, 3].map((step) => index + step).reduce((a, b) =>
          (other[b][part] - other[a][part]) * way > 0 ? b : a);
        const [otherFrom, otherTo] = [near(from), near(to)];
        if (otherFrom >= otherTo || (other[otherTo][part] - other[otherFrom][part]) * way >= 0) continue;
        if (found.some((old) => old.kind === kind && Math.abs(old.at - to) <= 2)) continue;
        const [mine, theirs] = [[from, to], [otherFrom, otherTo]];
        found.push({ kind, part, at: to, first: swap ? theirs : mine, second: swap ? mine : theirs });
      }
    }
  }
  return found;
}

// ---------- Opening prices and sessions ----------

const OPENS = [["WO", (time) => weekStart(time)], ["NYM", (time) => dayStart(time) + 6 * HOUR],
  ["8:30", (time) => dayStart(time) + 14.5 * HOUR], ["9:30", (time) => dayStart(time) + 15.5 * HOUR]];

function openingPrices(bars, at, now) {  // The lines people watch: week open, midnight, 8:30 and 9:30
  return OPENS.map(([name, find]) => {
    const from = find(now);
    let [low, high] = [0, at + 1];
    while (low < high) {
      const middle = (low + high) >> 1;
      if (bars[middle][TIME] < from) low = middle + 1; else high = middle;
    }
    // A holiday can start a bit later. More than 6 hours later means there was no such opening
    return low <= at && bars[low][TIME] < from + 6 * HOUR && (low > 0 || bars[0][TIME] === from)
      ? { name, time: bars[low][TIME], price: bars[low][OPEN] } : null;
  }).filter(Boolean);
}

// Hours after 18:00: name, start, end
const SESSIONS = [["Asia", 2, 6], ["London", 8, 11], ["AM", 14.5, 18], ["Lunch", 18, 19], ["PM", 19, 22]];
