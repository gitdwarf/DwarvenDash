// DwarvenDash dot matrix display: a reading drawn in a grid of dots, as an LCD module or as a dot matrix printer's
// paper.
//
// One job: turn a reading into dots and paint them. dotGrid() is pure (text and a fraction in, a grid of lit dots
// out) and paintDots() only paints; dotsView() is the usual one-series display that widgets.js frames.
//
// The LCD's dots are square pixels, the printer's are round. The dots are always black. The surface is what changes: LCD is a pale glass with the unlit dots faintly showing,
// the printer is a printout with only the printed dots and the tractor-feed holes. With Colours on, the surface
// takes the printer's process ink for the level, the same cyan, yellow and magenta as the flip board's flaps
// (scale.js, flapFace): on the printer as coloured paper stock, on the LCD as a printed plastic overlay of the kind
// arcade cabinets and the Vectrex laid over the screen.

// A 5 by 7 character, as seven rows of five dots. Lower case is drawn as upper case, anything else as a blank.
const DOT_FONT = {
  " ": ["00000", "00000", "00000", "00000", "00000", "00000", "00000"],
  "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
  "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
  "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
  "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
  "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
  "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
  "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
  "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
  "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
  "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
  "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
  "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
  "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
  "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
  "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
  "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
  "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
  "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
  "I": ["01110", "00100", "00100", "00100", "00100", "00100", "01110"],
  "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
  "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
  "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
  "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
  "N": ["10001", "10001", "11001", "10101", "10011", "10001", "10001"],
  "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
  "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
  "Q": ["01110", "10001", "10001", "10001", "10101", "10010", "01101"],
  "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
  "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
  "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
  "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
  "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
  "W": ["10001", "10001", "10001", "10101", "10101", "10101", "01010"],
  "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
  "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
  "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
  ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
  "%": ["11000", "11001", "00010", "00100", "01000", "10011", "00011"],
  "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
  "/": ["00001", "00001", "00010", "00100", "01000", "10000", "10000"],
  "°": ["01100", "10010", "10010", "01100", "00000", "00000", "00000"],
};

const DOT_GLYPH_COLS = 5;
const DOT_GLYPH_ROWS = 7;
const DOT_BAR_GAP = 2;

// The dots of a reading: { cols, rows, lit: [[col, row], ...], bar: [[col, row], ...] }. The text is the glyphs
// side by side with one blank column between; below it, after a gap, one row of dots across the same width, lit
// from the left as far as the fraction (null draws no bar, and the row is still there so the display never changes
// height). A fraction above zero always lights at least one dot, so a small reading is not an empty bar.
function dotGrid(text, fraction) {
  const chars = [...String(text || "")];
  const cols = Math.max(chars.length * (DOT_GLYPH_COLS + 1) - 1, 1);
  const barRow = DOT_GLYPH_ROWS + DOT_BAR_GAP;
  const lit = [];
  chars.forEach((ch, i) => {
    const glyph = DOT_FONT[ch] || DOT_FONT[ch.toUpperCase()] || DOT_FONT[" "];
    glyph.forEach((row, y) => {
      for (let x = 0; x < DOT_GLYPH_COLS; x++) if (row[x] === "1") lit.push([i * (DOT_GLYPH_COLS + 1) + x, y]);
    });
  });
  const bar = [];
  if (fraction !== null && fraction !== undefined) {
    const count = fraction > 0 ? Math.max(1, Math.round(fraction * cols)) : 0;
    for (let x = 0; x < Math.min(count, cols); x++) bar.push([x, barRow]);
  }
  return { cols, rows: barRow + 1, lit, bar };
}

// A reading as the display shows it: the fixed width of the flip displays (so it never changes size), with the
// padding zeros left blank, the way a dot matrix display does. 5% is "  5.0%", 89.1% is " 89.1%".
function dotText(raw) {
  return fixedReading(raw).replace(/^0+(?=\d)/, (zeros) => " ".repeat(zeros.length));
}

// The LCD glass is green-grey on its own; under a printed overlay it is a neutral pale screen, so the overlay shows
// as its own ink and not as a mix with green.
const DOT_SURFACE = { lcd: "#c4cfae", overlaid: "#e6e8de", paper: "#f2eee0" };
const DOT_INK = "#000";

// "#rrggbb", "rgb(r, g, b)" or "hsl(...)" to [r, g, b], by letting the browser parse it.
function dotRgb(color) {
  const probe = document.createElement("canvas").getContext("2d");
  probe.fillStyle = "#000";
  probe.fillStyle = color;
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(probe.fillStyle);
  return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [136, 136, 136];
}

// One dot at (cx, cy), radius r (half the side when square): an LCD's pixels are square, a printer's dots are round.
function dotShape(g, cx, cy, r, square) {
  if (square) {
    g.fillRect(cx - r, cy - r, r * 2, r * 2);
    return;
  }
  g.beginPath();
  g.arc(cx, cy, r, 0, Math.PI * 2);
  g.fill();
}

// Paint a grid. style "lcd" or "printer"; tint is the process ink of the level (the flip board's flap colour) when Colours is on, otherwise null. The canvas is
// sized in CSS pixels by the caller (width, height) and scaled here for the screen's pixel density.
function paintDots(canvas, grid, style, tint, width, height) {
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  const g = canvas.getContext("2d");
  g.setTransform(ratio, 0, 0, ratio, 0, 0);

  const paper = style === "printer";
  const margin = paper ? 3.2 : 1.5;
  const pitch = Math.min(width / (grid.cols + margin * 2), height / (grid.rows + 2));
  const left = (width - grid.cols * pitch) / 2 + pitch / 2;
  const top = (height - grid.rows * pitch) / 2 + pitch / 2;
  const at = ([x, y]) => [left + x * pitch, top + y * pitch];

  // The surface. Coloured paper is the stock itself; the LCD's colour is a filter over the glass.
  const base = DOT_SURFACE[paper ? "paper" : tint ? "overlaid" : "lcd"];
  if (tint && paper) {
    const [r, gr, b] = dotRgb(tint);
    const [pr, pg, pb] = dotRgb(base);
    const mix = (a, c) => Math.round(a * 0.62 + c * 0.38);
    g.fillStyle = `rgb(${mix(pr, r)}, ${mix(pg, gr)}, ${mix(pb, b)})`;
  } else {
    g.fillStyle = base;
  }
  g.fillRect(0, 0, width, height);
  if (tint && !paper) {
    g.globalCompositeOperation = "multiply";
    g.globalAlpha = 0.8;
    g.fillStyle = tint;
    g.fillRect(0, 0, width, height);
    g.globalCompositeOperation = "source-over";
    g.globalAlpha = 1;
  }

  if (paper) {
    // Tractor-feed holes down both edges, and the perforation at the top and bottom of the sheet.
    g.fillStyle = "rgba(0, 0, 0, 0.28)";
    const holes = Math.max(2, Math.floor(height / (pitch * 2.2)));
    for (let i = 0; i < holes; i++) {
      const y = ((i + 0.5) * height) / holes;
      for (const x of [pitch * 1.1, width - pitch * 1.1]) {
        g.beginPath();
        g.arc(x, y, pitch * 0.38, 0, Math.PI * 2);
        g.fill();
      }
    }
    g.fillRect(0, 0, width, 0.6);
    g.fillRect(0, height - 0.6, width, 0.6);
  } else {
    // The unlit dots of the module, faint on the glass.
    g.fillStyle = "rgba(0, 0, 0, 0.09)";
    for (let y = 0; y < grid.rows; y++) {
      if (y === DOT_GLYPH_ROWS || y === DOT_GLYPH_ROWS + 1) continue;
      for (let x = 0; x < grid.cols; x++) {
        const [cx, cy] = at([x, y]);
        dotShape(g, cx, cy, pitch * 0.36, true);
      }
    }
  }

  g.fillStyle = DOT_INK;
  for (const dot of grid.lit.concat(grid.bar)) {
    const [cx, cy] = at(dot);
    dotShape(g, cx, cy, pitch * (paper ? 0.4 : 0.38), !paper);
  }
}

// The startup sequence of the dot matrix, a timetable of its own because its picture is not a value running up and
// down. It is told how long into its run it is and which look it has, and answers with a frame: what is on the
// display and which ink (0 cyan, 1 yellow, 2 magenta, the three bands of the Colours scale) is on the overlay or the
// paper. Pure, so it can be measured without a browser.
//
//   LCD     all off, every dot on, then (Colours on) each plastic overlay in turn over the lit screen, off, the reading
//           (the way handheld LCD games woke up).
//   Printer white paper, then on each colour of paper (Colours on) the printer prints every row, one at a time, to
//           full coverage, then a clean white sheet, then the reading.
const DOT_SWEEP_OFF_MS = 400;
const DOT_SWEEP_ALL_MS = 800;
const DOT_SWEEP_INK_MS = 500;
const DOT_SWEEP_ROW_MS = 100;
const DOT_SWEEP_HOLD_MS = 200;
const DOT_PRINT_ROWS = DOT_GLYPH_ROWS + 1;

// The steps of a sequence in order: { show: "off" | "all" | "rows", ink: 0..2 or null, ms }.
function dotsSweepSteps(style, graded) {
  const inks = graded ? [0, 1, 2] : [];
  if (style === "printer") {
    const sheets = (graded ? inks : [null]).map((ink) => ({ show: "rows", ink, ms: DOT_PRINT_ROWS * DOT_SWEEP_ROW_MS + DOT_SWEEP_HOLD_MS }));
    return [{ show: "off", ink: null, ms: DOT_SWEEP_OFF_MS }, ...sheets, { show: "off", ink: null, ms: DOT_SWEEP_OFF_MS }];
  }
  return [{ show: "off", ink: null, ms: DOT_SWEEP_OFF_MS }, { show: "all", ink: null, ms: DOT_SWEEP_ALL_MS },
    ...inks.map((ink) => ({ show: "all", ink, ms: DOT_SWEEP_INK_MS })), { show: "off", ink: null, ms: DOT_SWEEP_OFF_MS }];
}

// How long a sequence runs, in milliseconds: the length of the panel's run in the startup sweep.
function dotsSweepMs(style, graded) {
  return dotsSweepSteps(style, graded).reduce((sum, step) => sum + step.ms, 0);
}

// The frame `t` milliseconds into the sequence: { show, ink, rows } with show "off", "all", "rows" (rows of them
// printed so far) or "real", the reading itself. Before the start it is the first frame, after the end "real".
function dotsSweepFrame(t, style, graded) {
  let left = Math.max(t, 0);
  for (const step of dotsSweepSteps(style, graded)) {
    if (left < step.ms) {
      return { show: step.show, ink: step.ink, rows: step.show === "rows" ? Math.min(Math.floor(left / DOT_SWEEP_ROW_MS), DOT_PRINT_ROWS) : 0 };
    }
    left -= step.ms;
  }
  return { show: "real", ink: null, rows: 0 };
}

// The grid a frame shows: the reading's own grid (so the size never changes) with its dots swapped for the frame's.
// The rows that carry dots are the seven of the text and the bar's row, the two between are blank on every look.
function dotsSweepGrid(grid, frame) {
  const rows = [...Array(DOT_GLYPH_ROWS).keys(), DOT_GLYPH_ROWS + DOT_BAR_GAP];
  const shown = frame.show === "all" ? rows : frame.show === "rows" ? rows.slice(0, frame.rows) : [];
  const cells = shown.map((y) => [...Array(grid.cols).keys()].map((x) => [x, y]));
  return { ...grid, lit: cells.filter((_, i) => shown[i] < DOT_GLYPH_ROWS).flat(), bar: cells.filter((_, i) => shown[i] >= DOT_GLYPH_ROWS).flat() };
}

// One series as a dot matrix display: the reading, a row of dots for how full it is, then what it measures.
function dotsView(host, opts) {
  const wrap = el("div", "dots-view");
  const canvas = el("canvas", "dots-canvas");
  const label = el("div", "flip-label");
  wrap.append(canvas, label);
  const frame = framed(host, wrap, { plain: true });
  let shown = null;

  const paint = () => {
    if (!shown) return;
    const width = wrap.clientWidth || 160;
    const reading = dotGrid(shown.text, shown.fraction);
    const grid = shown.frame ? dotsSweepGrid(reading, shown.frame) : reading;
    const tint = shown.frame ? (shown.frame.ink === null ? null : flapFace(BANDS[shown.frame.ink])) : shown.tint;
    // A cell is a little wider than tall, like the real module, and never taller than the panel can use.
    const pitch = Math.min(width / (reading.cols + 4), 9);
    paintDots(canvas, grid, opts.style === "printer" ? "printer" : "lcd", tint, width, Math.round(pitch * (reading.rows + 2)));
  };
  const watcher = typeof ResizeObserver === "function" ? new ResizeObserver(paint) : null;
  if (watcher) watcher.observe(wrap);

  return {
    update(list, extra) {
      frame.update(list);
      const s = list[0];
      if (!s) return;
      // In the startup sweep: the frame of the sequence for this moment, until it reaches the reading itself.
      const sweep = extra && extra.sweep ? dotsSweepFrame(sweepLocal(extra.sweep.elapsed, extra.sweep.plan, extra.part || 0), opts.style, opts.graded) : null;
      const raw = ((s.detail && s.detail.big) || s.text || "").split(" ")[0];
      const f = s.max > 0 ? fraction(s) : null;
      shown = { text: dotText(raw), fraction: f, tint: opts.graded ? flapFace(fraction(s)) : null, frame: sweep && sweep.show !== "real" ? sweep : null };
      if (label.textContent !== s.label) label.textContent = s.label;
      paint();
    },
    destroy() { if (watcher) watcher.disconnect(); },
  };
}
