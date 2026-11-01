// DwarvenDash flip displays: the flip clock and the split-flap board, the two looks of the Flip board view.
//
// One job: draw a reading as a row of flipping character cells. A cell flips one character at a time
// (FlipCell); the clock flips straight to the new character, the board steps through the alphabet to
// get there (the clack-clack-clack of an airport board). Both are rows of the same cells, so the
// difference between them is a table of numbers and a stylesheet, not a second implementation.
// widgets.js wraps these in the usual framed, one-per-series layout.

const FLIP_MS = 260;
// A board flap turns fast, so a whole walk to the new character is over well inside one sample.
const BOARD_FLIP_MS = 80;
const BOARD_MAX_STEPS = 10;
const BOARD_SEQUENCE = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.%-/";

const flipMotionAllowed = () => !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

// One character cell with four faces: the static top and bottom, and the two flaps that fall between them.
class FlipCell {
  constructor() {
    this.el = el("div", "flip-cell");
    this.faces = ["fc-top", "fc-bottom", "fc-flap-top", "fc-flap-bottom"].map((name) => {
      const half = el("div", `fc-half ${name}`);
      const glyph = el("span", "", " ");
      half.appendChild(glyph);
      this.el.appendChild(half);
      return glyph;
    });
    this.shown = " ";
    this.busy = false;
    this.want = null;
  }

  _paint(top, bottom, flapTop, flapBottom) {
    [top, bottom, flapTop, flapBottom].forEach((ch, i) => { this.faces[i].textContent = ch; });
  }

  show(ch) {
    this._paint(ch, ch, ch, ch);
    this.shown = ch;
  }

  // One flip to ch. While a flip is in progress the latest wish is remembered and flipped to next, so a
  // reading that changes faster than the cells can flip skips ahead instead of queueing.
  flip(ch, done, ms = FLIP_MS) {
    if (ch === this.shown && !this.busy) { if (done) done(); return; }
    if (!flipMotionAllowed()) { this.show(ch); if (done) done(); return; }
    if (this.busy) { this.want = ch; this.after = done || this.after; this.wantMs = ms; return; }
    this.busy = true;
    this._paint(ch, this.shown, this.shown, ch);
    this.el.style.setProperty("--flip-ms", `${ms}ms`);
    this.el.classList.add("flipping");
    setTimeout(() => {
      this.el.classList.remove("flipping");
      this.show(ch);
      this.busy = false;
      const next = this.want;
      const then = this.after || done;
      this.want = null;
      this.after = null;
      if (next !== null && next !== ch) this.flip(next, then, this.wantMs);
      else if (then) then();
    }, ms);
  }

  destroy() {
    this.want = null;
    this.after = null;
  }
}

// The characters a split-flap cell passes through on its way from one to another, never more than a few.
function boardPath(from, to) {
  const at = (c) => Math.max(BOARD_SEQUENCE.indexOf(c), 0);
  const size = BOARD_SEQUENCE.length;
  const steps = (at(to) - at(from) + size) % size;
  const path = [];
  for (let i = Math.max(1, steps - BOARD_MAX_STEPS + 1); i <= steps; i++) path.push(BOARD_SEQUENCE[(at(from) + i) % size]);
  return path;
}

// A reading padded so its width never changes: three whole digits and a decimal, 5% is 005.0%, 89.1% is
// 089.1%. Anything that is not a number first is left as it is.
function fixedReading(text) {
  const m = /^(\d+)(?:\.(\d+))?(.*)$/.exec(text);
  if (!m) return text;
  return `${m[1].padStart(3, "0")}.${(m[2] || "0").slice(0, 1)}${m[3]}`;
}

// A row of cells showing text. mode "clock" flips each changed cell once; "board" steps it through the path.
function charRow(mode, className) {
  const row = el("div", `flip-row flip-${mode} ${className || ""}`);
  let cells = [];
  let text = null;

  // The board walks a cell through the path to its goal, one flap at a time, and takes a new goal on the way.
  const walk = (cell) => {
    const path = boardPath(cell.shown, cell.goal);
    if (!path.length) { cell.walking = false; return; }
    cell.walking = true;
    cell.flip(path[0], () => walk(cell), BOARD_FLIP_MS);
  };

  const reach = (cell, ch, instant) => {
    if (instant) { cell.show(ch); return; }
    if (mode === "clock") { cell.flip(ch); return; }
    cell.goal = ch;
    if (!cell.walking) walk(cell);
  };

  return {
    el: row,
    set(next) {
      const value = mode === "board" ? next.toUpperCase() : next;
      if (value === text) return;
      const fresh = text === null;
      text = value;
      while (cells.length > value.length) { cells.pop().el.remove(); }
      while (cells.length < value.length) {
        const cell = new FlipCell();
        row.appendChild(cell.el);
        cells.push(cell);
      }
      row.style.setProperty("--n", String(Math.max(value.length, 1)));
      // The board's first reading arrives by flipping, the clock's is simply there.
      [...value].forEach((ch, i) => reach(cells[i], ch, fresh && mode === "clock"));
    },
    color(c) {
      if (c) { row.style.setProperty("--flip-face", c); row.style.setProperty("--flip-ink", flapInk()); }
      else { row.style.removeProperty("--flip-face"); row.style.removeProperty("--flip-ink"); }
    },
    destroy() { cells.forEach((c) => c.destroy()); cells = []; },
  };
}

// The Flip board view of a panel: the flip clock for numbers only, the split-flap board for numbers and letters.
function flipBoardView(host, opts) {
  return flipView(opts.style === "letters" ? "board" : "clock")(host, opts);
}

// One series as a flip display: the reading, then what it measures. The board puts the name on a row of
// its own cells like a destination, the clock under it as plain text.
function flipView(mode) {
  return function (host, opts) {
    const wrap = el("div", `flip-view flip-view-${mode}`);
    const reading = charRow(mode, "flip-reading");
    wrap.appendChild(reading.el);
    const name = mode === "board" ? charRow(mode, "flip-name") : null;
    const label = el("div", "flip-label");
    wrap.appendChild(name ? name.el : label);
    const frame = framed(host, wrap, { plain: true });

    return {
      update(list) {
        frame.update(list);
        const s = list[0];
        if (!s) return;
        const raw = ((s.detail && s.detail.big) || s.text || "").split(" ")[0];
        reading.set(fixedReading(raw));
        reading.color(opts.graded ? flapFace(fraction(s)) : null);
        if (name) name.set(String(s.label || "").slice(0, 12));
        else if (label.textContent !== s.label) label.textContent = s.label;
      },
      destroy() { reading.destroy(); if (name) name.destroy(); },
    };
  };
}
