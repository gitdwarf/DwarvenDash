// DwarvenDash widgets: the ways a metric can be drawn.
//
// One job: turn a list of series into pixels. Nothing here knows what a
// CPU or a disk is. A series is { key, label, value, max, color, text }.
// Every view is created by createView(kind, host, opts) and exposes
// update(seriesList) and destroy(), so the panel code treats them alike.
//
// Scaling: gauges are SVG with a viewBox and numbers use container query
// units, so they scale with the panel and are never stretched out of shape.

const HISTORY_LENGTH = 120;
const SVG_NS = "http://www.w3.org/2000/svg";

class StripChart {
  constructor(canvas, graded) {
    this.graded = !!graded;
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.history = {};
    this._onResize = () => this._resize();
    this._resize();
    window.addEventListener("resize", this._onResize);
  }

  _resize() {
    const rect = this.canvas.getBoundingClientRect();
    this.canvas.width = rect.width * window.devicePixelRatio;
    this.canvas.height = rect.height * window.devicePixelRatio;
    this.ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
    this.width = rect.width;
    this.height = rect.height;
  }

  destroy() {
    window.removeEventListener("resize", this._onResize);
  }

  // History grows from the left edge and, once it spans the chart, scrolls.
  push(list) {
    const max = Math.max(...list.map((s) => s.max), 1);
    const keep = {};
    this._adoptTrail();
    for (const s of list) {
      const h = this.history[s.key] || [];
      h.push(Math.min(s.value, max));
      if (h.length > HISTORY_LENGTH) h.shift();
      keep[s.key] = h;
    }
    this.history = keep;
    this.trailPoints = null;
    this.trailValues = null;
    const step = this.width / (HISTORY_LENGTH - 1);
    this._draw(list.map((s) => ({ color: s.color, points: keep[s.key].map((v, i) => [i * step, this._y(v, max)]) })));
  }

  // When the sweep is over its line becomes the history, spanning the chart, so the real readings carry on
  // from where it ended (the right edge) instead of starting again at the left.
  _adoptTrail() {
    if (!this.trailValues) return;
    const step = this.width / (HISTORY_LENGTH - 1);
    for (const [key, pts] of Object.entries(this.trailValues)) {
      if (!pts.length) continue;
      let j = 0;
      const h = [];
      for (let i = 0; i < HISTORY_LENGTH; i++) {
        while (j + 1 < pts.length && pts[j + 1][0] <= i * step) j++;
        h.push(pts[j][1]);
      }
      this.history[key] = h;
    }
    this.trailValues = null;
  }

  // The startup sweep draws its own line, left to right as the sweep goes (at is 0..1 across the
  // chart, null while the panel is still waking), and leaves the real history alone.
  trail(list, at) {
    const max = Math.max(...list.map((s) => s.max), 1);
    if (at === null) { this.trailPoints = null; this.trailValues = null; this._draw([]); return; }
    this.trailPoints = this.trailPoints || {};
    this.trailValues = this.trailValues || {};
    for (const s of list) (this.trailValues[s.key] = this.trailValues[s.key] || []).push([at * this.width, Math.min(s.value, max)]);
    for (const s of list) (this.trailPoints[s.key] = this.trailPoints[s.key] || []).push([at * this.width, this._y(Math.min(s.value, max), max)]);
    this._draw(list.map((s) => ({ color: s.color, points: this.trailPoints[s.key] })));
  }

  _y(value, max) {
    return this.height - (value / max) * this.height;
  }

  _draw(lines) {
    const { ctx, width: w, height: h } = this;
    ctx.clearRect(0, 0, w, h);
    let gradient = null;
    if (this.graded) {
      // The line takes its colour from its height, so a spike turns red where it peaks.
      gradient = ctx.createLinearGradient(0, h, 0, 0);
      for (const stop of [0, 0.5, 0.6, 0.7, 0.8, 0.9, 1]) gradient.addColorStop(stop, gradeColor(stop));
    }
    for (const line of lines) {
      if (line.points.length < 2) continue;
      ctx.beginPath();
      ctx.moveTo(...line.points[0]);
      for (const point of line.points.slice(1)) ctx.lineTo(...point);
      ctx.strokeStyle = gradient || line.color;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }
}

function el(tag, className, text) {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text !== undefined) e.textContent = text;
  return e;
}

function svgEl(tag, attrs) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  return e;
}

// Rebuilds only when the set of series changes (a core appears, a mount
// is added), otherwise the caller just updates what is already there.
function keySignature(list) {
  return list.map((s) => s.key).join("|");
}

function fraction(s) {
  return s.max > 0 ? Math.min(Math.max(s.value / s.max, 0), 1) : 0;
}

// Two columns, label left and value right, the pair centred. Rows are { label, value, color }.
// Rebuilt only when the labels change, otherwise the value text is updated in place.
// How many cells sit across: the panel's --across, or fewer when there are fewer things to show.
// `texts` is everything a cell shows (names, readings); the cell is never narrower than the longest piece of any of
// it that cannot break (a name, one part of a reading between its " | " and " / "), so nothing runs into its neighbour.
// The widest piece of a reading that cannot break, in characters, as it is shown: a unit is drawn with its " / "
// after it (setReading) unless it is the last on its line, so "18.7G used" takes 13 characters, not 10.
function widestUnit(texts) {
  let widest = 0;
  for (const text of texts) {
    for (const line of String(text || "").split(" | ")) {
      const units = line.split(" / ");
      units.forEach((u, i) => { widest = Math.max(widest, u.length + (i < units.length - 1 ? 3 : 0)); });
    }
  }
  return widest;
}

// What a cell needs besides its text: its own margin (16), and where a reading is indented past its dot (the
// side-by-side tables of three or more) the indent (12) as well.
const CELL_PADDING = 16;
const DOT_INDENT = 12;
// Readings and names are set in the page's monospace at this size (.detail-table), so a character is one fixed width,
// measured once in the real font. (`ch` would be measured in the font of the box the minimum is set on, which is
// larger, and the cells would come out too wide to sit side by side.)
const READING_FONT_PX = 12;
let readingCharPx = null;
function characterWidth() {
  if (readingCharPx === null) {
    const g = document.createElement("canvas").getContext("2d");
    g.font = `${READING_FONT_PX}px ${getComputedStyle(document.body).fontFamily}`;
    readingCharPx = g.measureText("0").width || READING_FONT_PX * 0.6;
  }
  return readingCharPx;
}

function fitAcross(box, count, texts = [], indent = 0) {
  box.style.setProperty("--n", String(Math.max(count, 1)));
  box.style.setProperty("--cell-min", `${Math.ceil(widestUnit(texts) * characterWidth()) + CELL_PADDING + indent}px`);
}

// Panels in one row line their parts up: for each slot (the top table, the head over a number, the reading or
// name under it) every one takes the height of the tallest in that row (an empty one becomes a spacer), so the
// dials, numbers and charts start at the same height whatever is above them. One place, one rule.
const ALIGN_SLOTS = [".detail-top", ".number-view .detail-head", ".number-view .detail-reading", ".detail-bottom"];
// Dials of one kind (gauges, or rings) in one row, in panels holding the same number of them, share the size of
// the smallest, so they start, centre and end together. A half-circle gauge and a ring are different shapes, so they are never sized by each other.
const DIALS = [".gauge-svg", ".ring-svg"];

// Which line of cells of its panel an element is on: 0 for a panel of one display or the first wrapped line of
// several, 1 for the next (a third ring under two). Cells on one line share a top.
function lineOf(el) {
  const cell = el.closest(".split-cell");
  if (!cell) return 0;
  const top = (c) => Math.round(c.getBoundingClientRect().top);
  const tops = [...new Set([...el.closest(".panel").querySelectorAll(".split-cell")].map(top))].sort((a, b) => a - b);
  return tops.indexOf(top(cell));
}

// The elements matching `selector`, grouped by the row of panels they are in and, with `byLine`, by the line of
// cells within their panel too, so a lone ring on a second line is not stretched to the text of the line above it.
function panelRows(container, selector, byLine = false) {
  const rows = new Map();
  for (const t of container.querySelectorAll(".panel " + selector)) {
    const key = `${Math.round(t.closest(".panel").getBoundingClientRect().top)}:${byLine ? lineOf(t) : 0}`;
    rows.set(key, [...(rows.get(key) || []), t]);
  }
  return [...rows.values()];
}

function alignDialSizes(container) {
  for (const kind of DIALS) {
    container.querySelectorAll(".panel " + kind).forEach((d) => { d.style.maxWidth = ""; });
    for (const row of panelRows(container, kind)) {
      // A panel with one dial fills its width, a panel with two shares it: only dials in panels holding
      // the same number of them are sized by each other.
      const byCount = new Map();
      for (const d of row) {
        const n = d.closest(".panel").querySelectorAll(kind).length;
        byCount.set(n, [...(byCount.get(n) || []), d]);
      }
      for (const group of byCount.values()) {
        const smallest = Math.min(...group.map((d) => d.getBoundingClientRect().width));
        if (smallest > 0) group.forEach((d) => { d.style.maxWidth = `${smallest}px`; });
      }
    }
  }
}

function alignTops(container) {
  alignDialSizes(container);
  for (const slot of ALIGN_SLOTS) {
    container.querySelectorAll(".panel " + slot).forEach((t) => { t.style.minHeight = ""; t.style.display = ""; });
    for (const group of panelRows(container, slot, true)) {
      const tallest = Math.max(...group.map((t) => t.getBoundingClientRect().height));
      if (tallest === 0) continue;
      group.forEach((t) => { if (t.hidden) t.style.display = "block"; t.style.minHeight = `${tallest}px`; });
    }
  }
}

// A reading such as "50% used / 50% free | 3.8G used / 3.8G free" as lines of units. Each " | " starts a new line and
// each " / " is the only place a line may break, so a narrow cell wraps as "3.8G used /" then "3.8G free", never in the
// middle of a figure.
function setReading(box, text) {
  if (box.dataset.reading === text) return;
  box.dataset.reading = text;
  box.textContent = "";
  text.split(" | ").forEach((line, n) => {
    if (n > 0) box.appendChild(document.createElement("br"));
    const units = line.split(" / ");
    units.forEach((unit, i) => {
      box.appendChild(el("span", "reading-unit", i < units.length - 1 ? `${unit} / ` : unit));
      // The units do not break inside, so this is the one place a line may: without it the line has no break
      // opportunity between two no-wrap spans and the last unit runs out of the panel.
      if (i < units.length - 1) box.appendChild(document.createElement("wbr"));
    });
  });
}

// Three or more readings (cores, disks) sit side by side and wrap; one or two stay a label and value table.
const TABLE_ACROSS_FROM = 3;

function detailTable(kind) {
  const table = el("div", `detail-table detail-${kind}`);
  let sig = null;
  let vals = [];
  return {
    el: table,
    set(rows) {
      table.hidden = rows.length === 0;
      table.classList.toggle("across", rows.length >= TABLE_ACROSS_FROM);
      fitAcross(table, rows.length, rows.flatMap((r) => [r.label, r.value]), rows.length >= TABLE_ACROSS_FROM ? DOT_INDENT : 0);
      const next = rows.map((r) => r.label).join("|");
      if (next !== sig) {
        sig = next;
        table.textContent = "";
        vals = rows.map((r) => {
          const row = el("div", "detail-row");
          const label = el("div", "detail-label");
          if (r.color) {
            row.classList.add("has-dot");
            const dot = el("span", "detail-dot");
            dot.style.background = r.color;
            label.appendChild(dot);
          }
          label.appendChild(el("span", "detail-name", r.label));
          const val = el("div", "detail-val");
          row.append(label, val);
          table.appendChild(row);
          return val;
        });
      }
      rows.forEach((r, i) => setReading(vals[i], r.value));
    },
  };
}

// A dial or a chart with a table above (totals, counts) and a table below (one reading per series).
// A series that has no detail gets a plain "label: text" row below when the view asks for it.
// opts: plain (a series without detail still gets a "label: text" row below, however many there are),
// names (every series with detail is named in the table above, its total beside it when there is one).
function framed(host, visual, opts) {
  const { plain = false, names = false } = opts || {};
  const wrap = el("div", "framed-view");
  const above = detailTable("top");
  const below = detailTable("bottom");
  wrap.append(above.el, visual, below.el);
  host.appendChild(wrap);
  return {
    update(list) {
      above.set(list.filter((s) => s.detail && (names || s.detail.top))
        .map((s) => ({ label: s.detail.top ? s.detail.top.label : s.detail.label, value: s.detail.top ? s.detail.top.value : "" })));
      below.set(list.map((s) => {
        if (s.detail) return { label: s.detail.label, value: s.detail.text, color: s.color };
        return plain ? { label: s.label, value: s.text, color: s.color } : null;
      }).filter(Boolean));
    },
  };
}

// One series as a block: name and total, then the picture (a bar, a number), then the reading.
// Built only for series that say they are rich, the rest keep their one compact line.
function detailBlock(s, picture) {
  const block = el("div", "detail-block");
  const head = el("div", "detail-head");
  const name = el("span", "detail-name", s.detail.label);
  const total = el("span", "detail-total");
  head.append(name, total);
  const reading = el("div", "detail-reading");
  block.append(head, picture, reading);
  return {
    block,
    set(series) {
      total.textContent = series.detail.top ? series.detail.top.value : "";
      setReading(reading, series.detail.text);
    },
  };
}

// The header copy of a panel's numbers is hidden when the view already says them: a gauge or a strip
// has its tables, a number is the value itself, and any view with a block per series (rich) has its readings.
function headerRepeatsView(view, list) {
  return view === "gauge" || view === "ring" || view === "steps" || view === "flip" || view === "dots" || view === "number" || list.some((s) => s.detail && (view === "strip" || s.detail.rich));
}

const isRich = (s) => !!(s.detail && s.detail.rich);
function layoutSignature(list) {
  return list.map((s) => s.key + (isRich(s) ? "*" : "")).join("|");
}

function stripView(host, opts) {
  const canvas = el("canvas");
  if (opts.canvasId) canvas.id = opts.canvasId;
  canvas.height = 40;
  const frame = framed(host, canvas);
  // Attached before the chart is made: it measures its canvas on creation.
  const chart = new StripChart(canvas, opts.graded);
  // extra.trailAt: the startup sweep is drawing the line instead of the history.
  const update = (list, extra) => {
    if (extra && extra.trailAt !== undefined) chart.trail(list, extra.trailAt); else chart.push(list);
    frame.update(list);
  };
  return { update, destroy: () => chart.destroy() };
}

const ACROSS_FROM = 4;

// What sits in a row's track. A fill is a bar that grows and shrinks; a chart is a line that scrolls
// (the ECG look). Bars and strips are the same two layouts, rows and a stack, with a different track.
// attach() runs once the track is on the page, because a chart measures its canvas when it is made.
function fillTrack(opts) {
  const track = el("div", "disk-track");
  const fill = el("div", "disk-fill");
  track.appendChild(fill);
  return {
    el: track,
    attach() {},
    set(s) {
      fill.style.width = `${fraction(s) * 100}%`;
      fill.style.background = opts.graded ? gradeColor(fraction(s)) : s.color;
    },
    destroy() {},
  };
}

function chartTrack(opts, index) {
  const track = el("div", "chart-track");
  const canvas = el("canvas");
  if (opts.canvasId && index === 0) canvas.id = opts.canvasId;
  track.appendChild(canvas);
  let chart = null;
  return {
    el: track,
    attach() { chart = new StripChart(canvas, opts.graded); },
    // extra.trailAt: the startup sweep is drawing the line instead of the history.
    set(s, extra) {
      if (extra && extra.trailAt !== undefined) chart.trail([s], extra.trailAt); else chart.push([s]);
    },
    destroy() { if (chart) chart.destroy(); },
  };
}

// Rows: name, track, reading on a line each (a block each when the series is rich), flowing across the
// panel past a handful.
function rowsView(host, opts, makeTrack) {
  const box = el("div", "bars-view");
  if (opts.barsId) box.id = opts.barsId;
  host.appendChild(box);
  let sig = null;
  let rows = [];
  const release = () => rows.forEach((r) => r.track.destroy());

  return {
    update(list, extra) {
      if (layoutSignature(list) !== sig) {
        sig = layoutSignature(list);
        release();
        box.textContent = "";
        fitAcross(box, list.length);
        // Every row's label column is as wide as the longest label, so the tracks line up in every column.
        box.style.setProperty("--label-w", `${Math.min(24, Math.max(4, ...list.map((s) => s.label.length)))}ch`);
        box.classList.toggle("across", list.length > ACROSS_FROM);
        rows = list.map((s, i) => {
          const track = makeTrack(opts, i);
          let block = null;
          let val = null;
          if (isRich(s)) {
            block = detailBlock(s, track.el);
            box.appendChild(block.block);
          } else {
            const row = el("div", "disk-row");
            const label = el("div", "disk-label", s.label);
            label.title = s.label;
            val = el("div", "disk-percent");
            row.append(label, track.el, val);
            box.appendChild(row);
          }
          track.attach();
          return { track, block, val };
        });
      }
      list.forEach((s, i) => {
        rows[i].track.set(s, extra);
        if (rows[i].block) rows[i].block.set(s);
        else rows[i].val.textContent = s.text;
      });
    },
    destroy: release,
  };
}

// A stack: every series gets its track, the tracks stacked together, the names above them and the
// readings below, so the eye reads names, tracks, readings.
function stackView(host, opts, makeTrack) {
  const stack = el("div", "stack-tracks");
  if (opts.barsId) stack.id = opts.barsId;
  const frame = framed(host, stack, { plain: true, names: true });
  let sig = null;
  let tracks = [];
  const release = () => tracks.forEach((t) => t.destroy());

  return {
    update(list, extra) {
      if (keySignature(list) !== sig) {
        sig = keySignature(list);
        release();
        stack.textContent = "";
        tracks = list.map((s, i) => {
          const track = makeTrack(opts, i);
          stack.appendChild(track.el);
          track.attach();
          return track;
        });
      }
      frame.update(list);
      list.forEach((s, i) => tracks[i].set(s, extra));
    },
    destroy: release,
  };
}

const barsView = (host, opts) => rowsView(host, opts, fillTrack);
const overlayBarsView = (host, opts) => stackView(host, opts, fillTrack);
const stripRowsView = (host, opts) => rowsView(host, opts, chartTrack);
const stripStackView = (host, opts) => stackView(host, opts, chartTrack);

// Each series on a display of its own: the same view, once per series, side by side.
function separately(factory, host, opts) {
  const grid = el("div", "split-view");
  host.appendChild(grid);
  let sig = null;
  let cells = [];
  const release = () => { cells.forEach((c) => c.destroy()); cells = []; };

  return {
    update(list, extra) {
      if (keySignature(list) !== sig) {
        sig = keySignature(list);
        release();
        grid.textContent = "";
        fitAcross(grid, list.length, list.flatMap((s) => [s.label, s.detail && s.detail.text]));
        // Only the first keeps the element id the page and the tests know the panel by.
        cells = list.map((s, i) => {
          const cell = el("div", "split-cell");
          grid.appendChild(cell);
          return factory(cell, i === 0 ? opts : { ...opts, canvasId: undefined, barsId: undefined });
        });
      }
      list.forEach((s, i) => cells[i].update([s], extra && { ...extra, part: i }));
    },
    destroy: release,
  };
}

// Plain label and text rows, for facts that are words rather than a level.
// A series here only needs { key, label, text }, value and max are unused.
function listView(host, opts) {
  const box = el("div", "facts-view");
  if (opts.listId) box.id = opts.listId;
  host.appendChild(box);
  let sig = null;
  let cells = [];

  return {
    update(list) {
      if (keySignature(list) !== sig) {
        sig = keySignature(list);
        box.textContent = "";
        cells = list.map((s) => {
          const row = el("div", "fact-row");
          const text = el("div", "fact-text");
          row.append(el("div", "fact-label", s.label), text);
          box.appendChild(row);
          return text;
        });
      }
      list.forEach((s, i) => { cells[i].textContent = s.text; });
    },
    destroy() {},
  };
}

// Half circle dial, one needle per series, so a multi-series metric can
// show all of its needles on one face. The legend below names each one.
function gaugeView(host, opts) {
  const wrap = el("div", "gauge-view");
  const svg = svgEl("svg", { viewBox: "0 0 200 112", class: "gauge-svg" });
  svg.appendChild(svgEl("path", { d: "M 20 100 A 80 80 0 0 1 180 100", class: "gauge-arc" }));
  if (opts.graded) {
    // Coloured zones along the dial, from the left end (empty) to the right end (full).
    const zones = 30;
    const at = (f) => [100 - 80 * Math.cos(Math.PI * f), 100 - 80 * Math.sin(Math.PI * f)];
    for (let i = 0; i < zones; i++) {
      const [x0, y0] = at(i / zones);
      const [x1, y1] = at((i + 1) / zones);
      svg.appendChild(svgEl("path", {
        d: `M ${x0.toFixed(2)} ${y0.toFixed(2)} A 80 80 0 0 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`,
        class: "gauge-zone", stroke: gradeColor((i + 0.5) / zones),
      }));
    }
  }
  const needles = svgEl("g");
  svg.appendChild(needles);
  svg.appendChild(svgEl("circle", { cx: 100, cy: 100, r: 4, class: "gauge-hub" }));
  wrap.appendChild(svg);
  // Totals and counts above the dial, one reading per needle below it.
  const frame = framed(host, wrap, { plain: true });

  let sig = null;
  let lines = [];

  return {
    update(list) {
      if (keySignature(list) !== sig) {
        sig = keySignature(list);
        needles.textContent = "";
        lines = list.map((s) => {
          const line = svgEl("line", { x1: 100, y1: 100, class: "gauge-needle", stroke: s.color });
          needles.appendChild(line);
          return line;
        });
      }
      frame.update(list);
      list.forEach((s, i) => {
        const angle = Math.PI * (1 - fraction(s));
        lines[i].setAttribute("x2", (100 + 74 * Math.cos(angle)).toFixed(2));
        lines[i].setAttribute("y2", (100 - 74 * Math.sin(angle)).toFixed(2));
      });
    },
    destroy() {},
  };
}

// Seven-segment glyphs for the ring's readout: which of a (top) b c d e f g (middle) are lit. Anything not
// listed here (a unit letter, say) is drawn as plain text in the same place rather than guessed at.
const LED_GLYPHS = {
  "0": "abcdef", "1": "bc", "2": "abdeg", "3": "abcdg", "4": "bcfg", "5": "acdfg", "6": "acdefg", "7": "abc",
  "8": "abcdefg", "9": "abcdfg", "-": "g", "G": "acdef", "T": "defg", " ": "",
};
const LED_W = 18;
const LED_H = 32;
const LED_GAP = 5;

// The segments of one cell, as thick bars along the edges of a LED_W by LED_H box.
function ledSegments(on) {
  const t = 3.5;
  const w = LED_W;
  const h = LED_H;
  const bars = {
    a: [t, 0, w - 2 * t, t], b: [w - t, t, t, h / 2 - t * 1.5], c: [w - t, h / 2 + t / 2, t, h / 2 - t * 1.5],
    d: [t, h - t, w - 2 * t, t], e: [0, h / 2 + t / 2, t, h / 2 - t * 1.5], f: [0, t, t, h / 2 - t * 1.5],
    g: [t, h / 2 - t / 2, w - 2 * t, t],
  };
  return Object.entries(bars).map(([name, [x, y, bw, bh]]) =>
    svgEl("rect", { x, y, width: bw, height: bh, rx: 1, class: on.includes(name) ? "led-on" : "led-off" }));
}

// A row of LED cells centred on the group's origin. Rebuilt only when the text changes.
function ledReadout(group) {
  let shown = null;
  return {
    set(text) {
      if (text === shown) return;
      shown = text;
      group.textContent = "";
      const cells = [...text];
      const widths = cells.map((c) => (c === "." ? LED_GAP * 2 : c === "%" ? LED_W : LED_W + LED_GAP));
      const total = widths.reduce((a, b) => a + b, 0) - LED_GAP;
      let x = -total / 2;
      cells.forEach((c, i) => {
        const cell = svgEl("g", { transform: `translate(${x.toFixed(1)} ${-LED_H / 2})` });
        if (c === ".") {
          cell.appendChild(svgEl("rect", { x: 0, y: LED_H - 4, width: 4, height: 4, class: "led-on" }));
        } else if (c === "%") {
          cell.append(svgEl("rect", { x: 0, y: 2, width: 5, height: 5, class: "led-on" }),
            svgEl("rect", { x: LED_W - 5, y: LED_H - 7, width: 5, height: 5, class: "led-on" }),
            svgEl("line", { x1: LED_W - 2, y1: 2, x2: 2, y2: LED_H - 2, class: "led-line" }));
        } else if (LED_GLYPHS[c] !== undefined) {
          ledSegments(LED_GLYPHS[c]).forEach((seg) => cell.appendChild(seg));
        } else {
          const t = svgEl("text", { x: LED_W / 2, y: LED_H - 4, class: "led-text" });
          t.textContent = c;
          cell.appendChild(t);
        }
        group.appendChild(cell);
        x += widths[i];
      });
      // Long readings shrink to the hole in the ring instead of running over it.
      const fit = Math.min(1, 96 / Math.max(total, 1));
      group.setAttribute("transform", `translate(100 100) scale(${fit.toFixed(3)})`);
    },
  };
}

const RING_SEGMENTS = 30;
const RING_FROM = 135;
const RING_SPAN = 270;

// One segment of the ring, an annular sector between two radii.
function ringSegmentPath(i) {
  const step = RING_SPAN / RING_SEGMENTS;
  const a0 = ((RING_FROM + i * step + 1) * Math.PI) / 180;
  const a1 = ((RING_FROM + (i + 1) * step - 1) * Math.PI) / 180;
  const [r0, r1] = [66, 88];
  const pt = (r, a) => `${(100 + r * Math.cos(a)).toFixed(2)} ${(100 + r * Math.sin(a)).toFixed(2)}`;
  return `M ${pt(r1, a0)} A ${r1} ${r1} 0 0 1 ${pt(r1, a1)} L ${pt(r0, a1)} A ${r0} ${r0} 0 0 0 ${pt(r0, a0)} Z`;
}

// A segmented ring that lights up round to the value, with a LED readout in the middle and what is being
// measured under it. One series; several rings sit side by side through separately().
// Squeezes an SVG text to at most `max` units wide, so a long name stays inside its drawing. Needs the text on the page.
function fitSvgText(text, max) {
  text.removeAttribute("textLength");
  if (text.getComputedTextLength() > max) {
    text.setAttribute("textLength", max);
    text.setAttribute("lengthAdjust", "spacingAndGlyphs");
  }
}

function ringView(host, opts) {
  const wrap = el("div", "ring-view");
  const svg = svgEl("svg", { viewBox: "0 0 200 176", class: "ring-svg" });
  const segs = [];
  for (let i = 0; i < RING_SEGMENTS; i++) {
    const seg = svgEl("path", { d: ringSegmentPath(i), class: "ring-seg" });
    svg.appendChild(seg);
    segs.push(seg);
  }
  const group = svgEl("g", { class: "led" });
  svg.appendChild(group);
  const label = svgEl("text", { x: 100, y: 166, class: "ring-label" });
  svg.appendChild(label);
  wrap.appendChild(svg);
  const frame = framed(host, wrap, { plain: true });
  const led = ledReadout(group);

  return {
    update(list) {
      frame.update(list);
      const s = list[0];
      if (!s) return;
      const lit = Math.round(fraction(s) * RING_SEGMENTS);
      segs.forEach((seg, i) => {
        const on = i < lit;
        seg.setAttribute("class", on ? "ring-seg on" : "ring-seg");
        seg.style.fill = on ? (opts.graded ? gradeColor((i + 0.5) / RING_SEGMENTS) : s.color) : "";
      });
      if (opts.graded) group.style.setProperty("--led", ledColor(fraction(s)));
      else group.style.removeProperty("--led");
      led.set(((s.detail && s.detail.big) || s.text || "").split(" ")[0]);
      if (label.textContent !== s.label) { label.textContent = s.label; fitSvgText(label, 190); }
    },
    destroy() {},
  };
}

const STEP_COUNT = 10;

// Stepped bars, like a signal meter: ten bars rising left to right, lit up to the value, with what is being
// measured under them (the tables already say the reading). One series; several sit side by side through separately().
function stepsView(host, opts) {
  const wrap = el("div", "steps-view");
  const svg = svgEl("svg", { viewBox: "0 0 200 64", class: "steps-svg" });
  const bars = [];
  const width = 200 / STEP_COUNT;
  for (let i = 0; i < STEP_COUNT; i++) {
    const h = 10 + (i * 54) / (STEP_COUNT - 1);
    const bar = svgEl("rect", { x: (i * width + 2).toFixed(1), y: (64 - h).toFixed(1), width: (width - 4).toFixed(1), height: h.toFixed(1), rx: 2, class: "steps-bar" });
    svg.appendChild(bar);
    bars.push(bar);
  }
  wrap.appendChild(svg);
  const label = el("div", "steps-label");
  wrap.appendChild(label);
  const frame = framed(host, wrap, { plain: true });

  return {
    update(list) {
      frame.update(list);
      const s = list[0];
      if (!s) return;
      const lit = Math.round(fraction(s) * STEP_COUNT);
      bars.forEach((bar, i) => {
        const on = i < lit;
        bar.setAttribute("class", on ? "steps-bar on" : "steps-bar");
        bar.style.fill = on ? (opts.graded ? gradeColor((i + 0.5) / STEP_COUNT) : s.color) : "";
      });
      if (label.textContent !== s.label) label.textContent = s.label;
    },
    destroy() {},
  };
}

function numberView(host, opts) {
  const box = el("div", "number-view");
  host.appendChild(box);
  let sig = null;
  let cells = [];

  return {
    update(list) {
      if (layoutSignature(list) !== sig) {
        sig = layoutSignature(list);
        box.textContent = "";
        fitAcross(box, list.length, list.flatMap((s) => [s.label, s.detail && s.detail.text]));
        cells = list.map((s) => {
          const big = el("div", "num-big");
          if (isRich(s)) {
            const block = detailBlock(s, big);
            box.appendChild(block.block);
            return { big, block };
          }
          const cell = el("div", "num-cell");
          cell.append(el("div", "detail-head"), big, el("div", "num-label detail-reading", s.label));
          box.appendChild(cell);
          return { big };
        });
      }
      list.forEach((s, i) => {
        cells[i].big.textContent = cells[i].block ? s.detail.big : s.text;
        cells[i].big.style.color = opts.graded ? gradeColor(fraction(s)) : s.color;
        if (cells[i].block) cells[i].block.set(s);
      });
    },
    destroy() {},
  };
}

const VIEW_FACTORIES = { strip: stripView, bars: barsView, gauge: gaugeView, ring: ringView, steps: stepsView, flip: flipBoardView, dots: dotsView, number: numberView, list: listView };

// opts.layout is "overlay" (all series on one display), "stack" (a strip's series one above the other,
// the way merged bars are) or "separate" (one display each, in rows for bars and strips).
// A bar chart is a list of bars already, so separate is the plain bars and overlay is the stacked ones.
function createView(kind, host, opts) {
  const o = opts || {};
  if (kind === "bars") return (o.layout === "overlay" ? overlayBarsView : barsView)(host, o);
  if (kind === "strip" && o.layout === "separate") return stripRowsView(host, o);
  if (kind === "strip" && o.layout === "stack") return stripStackView(host, o);
  if (kind === "gauge" && o.layout === "separate") return separately(gaugeView, host, o);
  if (kind === "ring") return separately(ringView, host, o);
  if (kind === "steps") return separately(stepsView, host, o);
  if (kind === "flip" || kind === "dots") return separately(VIEW_FACTORIES[kind], host, o);
  return VIEW_FACTORIES[kind](host, o);
}
