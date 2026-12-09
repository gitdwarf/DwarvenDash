// DwarvenDash metrics: what each panel shows and how it is configured.
//
// One job: turn a server snapshot into series for the widgets, and keep
// the saved panel configuration valid. Pure functions plus data, no DOM.
//
// A saved panel is { id, view, merge, size, ... }. Older configs stored a bare
// list of ids, normalizePanels() upgrades those without losing anything.

const VIEWS = ["strip", "bars", "gauge", "ring", "steps", "flip", "dots", "number"];
// Singular and plural: one display is drawn for one series, one each for several.
const VIEW_LABELS = { strip: ["Strip", "Strips"], bars: ["Bar", "Bars"], gauge: ["Gauge", "Gauges"],
  ring: ["Ring", "Rings"], steps: ["Steps", "Steps"], flip: ["Flip board", "Flip boards"], dots: ["Dot matrix", "Dot matrix"], number: ["Number", "Numbers"], list: ["List", "List"] };
function viewLabel(view, parts) {
  return VIEW_LABELS[view][parts === 1 ? 0 : 1];
}

// A view with two looks of its own picks one with a list beside the View list, and the panel keeps it under the
// view's name. The first option is the default. The Flip board is the flip clock (numbers only, flipping straight to
// the new digit) or the airport split-flap board (numbers and letters: the name is on flaps too, and a flap clacks
// through the alphabet). The dot matrix is an LCD module or dot matrix printer paper.
const VIEW_STYLES = {
  flip: { options: [["numbers", "Numbers"], ["letters", "Letters"]],
    title: "Flip board: numbers only, or numbers and letters (the name is on flaps too, and flaps clack through the alphabet)" },
  dots: { options: [["lcd", "LCD"], ["printer", "Printer"]],
    title: "Dot matrix: an LCD module with a colour overlay, or dot matrix printer paper" },
};

// The look a panel has for its view: its saved one when valid, otherwise the view's first. null for a view with none.
function styleOf(cfg) {
  const styles = VIEW_STYLES[cfg.view];
  if (!styles) return null;
  return styles.options.some(([value]) => value === cfg[cfg.view]) ? cfg[cfg.view] : styles.options[0][0];
}

// Columns out of 12 a panel takes: full, half, third, quarter width.
const SIZES = [12, 6, 4, 3];
const SIZE_LABELS = { 12: "Full", 6: "Half", 4: "Third", 3: "Quarter" };

// With Colours on, a series that knows its real ceiling (a network link's speed) is drawn against it, so the
// colour says how full the link is. Without Colours the display scales to what it has seen, which shows more.
function gradedScale(list, graded) {
  return graded ? list.map((s) => (s.ceiling > 0 ? { ...s, max: s.ceiling } : s)) : list;
}

// The unit temperatures are shown in. The server always reports Celsius (and a gauge or bar only needs the
// reading as a fraction of its own ceiling, which is the same in either), so this is purely how the text reads.
const TEMPERATURE_UNITS = { C: "\u00b0C", F: "\u00b0F" };
let temperatureUnit = "C";

// Countries that read temperatures in Fahrenheit, by the region of the browser's language (en-US, en-BS, ...).
const FAHRENHEIT_REGIONS = ["US", "BS", "BZ", "KY", "PW", "LR", "FM", "MH", "PR", "GU", "VI", "AS", "MP"];
function localeTemperatureUnit(language) {
  try {
    return FAHRENHEIT_REGIONS.includes(new Intl.Locale(language).region) ? "F" : "C";
  } catch (e) {
    return "C";
  }
}

// The saved choice is "C", "F" or "auto" (the default): auto follows the browser's language.
function setTemperatureUnit(choice) {
  temperatureUnit = choice === "C" || choice === "F" ? choice : localeTemperatureUnit(navigator.language);
}

function formatTemperature(celsius) {
  const shown = temperatureUnit === "F" ? Math.round((celsius * 9 / 5 + 32) * 10) / 10 : celsius;
  return `${shown}${TEMPERATURE_UNITS[temperatureUnit]}`;
}

function formatBytesPerSec(bytes) {
  if (bytes < 1024) return `${Math.round(bytes)}B/s`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)}K/s`;
  return `${(bytes / (1024 * 1024)).toFixed(1)}M/s`;
}

// 1536 bytes is "1.5K", binary steps, one decimal once past a plain byte count.
function formatBytes(bytes) {
  const units = ["B", "K", "M", "G", "T", "P"];
  let value = Math.max(0, bytes);
  let i = 0;
  while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
  return i === 0 ? `${Math.round(value)}B` : `${value.toFixed(1)}${units[i]}`;
}

function formatFrequency(mhz) {
  return mhz >= 1000 ? `${(mhz / 1000).toFixed(2)}GHz` : `${Math.round(mhz)}MHz`;
}

// 90061 seconds is "1d 1h 1m", the two smallest units drop away once they are zero.
function formatDuration(totalSeconds) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const minutes = Math.floor((s % 3600) / 60);
  if (days) return `${days}d ${hours}h ${minutes}m`;
  if (hours) return `${hours}h ${minutes}m`;
  return `${minutes}m ${s % 60}s`;
}

function readPalette() {
  const style = getComputedStyle(document.documentElement);
  const colors = [];
  for (let i = 1; ; i++) {
    const c = style.getPropertyValue(`--palette-${i}`).trim();
    if (!c) break;
    colors.push(c);
  }
  return colors.length ? colors : ["#888888"];
}

// The nth colour of the theme's palette, starting again at the first when there are fewer colours than panels.
function colorAt(palette, n) {
  return palette[n % palette.length];
}

function coreNumber(key) {
  return parseInt(key.replace("cpu", ""), 10);
}

function percentSeries(key, label, value) {
  return { key, label, value, max: 100, text: `${value}%` };
}

// What a capacity panel shows besides the bar. Two independent choices plus the total:
//   pct:    "used" | "free" | "both" | "off"   the percentage
//   amount: "off" | "used" | "free" | "both"   the size (3.8G)
//   total:  true adds the total size on a line of its own
const PCT_MODES = ["used", "free", "both", "off"];
const AMOUNT_MODES = ["off", "used", "free", "both"];
const PCT_LABELS = { used: "% used", free: "% free", both: "% used+free", off: "no %" };
const AMOUNT_LABELS = { off: "no size", used: "size used", free: "size free", both: "size used+free" };

function capacityMode(cfg) {
  const c = cfg || {};
  const pct = PCT_MODES.includes(c.pct) ? c.pct : "used";
  const amount = AMOUNT_MODES.includes(c.amount) ? c.amount : "off";
  // Showing nothing at all is never what anyone wants, the percentage is the fallback.
  return { pct: pct === "off" && amount === "off" ? "used" : pct, amount, total: c.total === true };
}

function percentPart(percent, mode, words) {
  const free = Math.round((100 - percent) * 10) / 10;
  if (mode === "used") return words ? `${percent}% used` : `${percent}%`;
  if (mode === "free") return `${free}% free`;
  if (mode === "both") return `${percent}% used / ${free}% free`;
  return null;
}

function amountPart(used, total, mode) {
  if (mode === "used") return `${formatBytes(used)} used`;
  if (mode === "free") return `${formatBytes(total - used)} free`;
  if (mode === "both") return `${formatBytes(used)} used / ${formatBytes(total - used)} free`;
  return null;
}

// One series for a capacity (memory, swap, a disk, all disks). series.text is the flat reading
// (with "of <total>" at the end when the total is on) for views that have one line per series;
// series.detail is what the framed and block layouts show: a label, an optional total row,
// the reading, the big number, and whether there is enough to deserve the roomier layout.
function capacitySeries(key, label, percent, used, total, cfg) {
  const m = capacityMode(cfg);
  const name = label;
  const reading = (words) => [percentPart(percent, m.pct, words), amountPart(used, total, m.amount)].filter(Boolean).join(" | ");
  const big = m.pct === "off" ? amountPart(used, total, m.amount).split(" ")[0]
    : `${m.pct === "free" ? Math.round((100 - percent) * 10) / 10 : percent}%`;
  return {
    ...percentSeries(key, label, percent),
    text: m.total ? `${reading(false)} of ${formatBytes(total)}` : reading(false),
    detail: {
      label: name,
      text: reading(true),
      big,
      top: m.total ? { label: name, value: formatBytes(total) } : null,
      rich: m.total || m.amount !== "off" || m.pct !== "used",
    },
  };
}

// The header number of a panel: one series says its text, several say "label text" joined.
function headlineOf(metric, snap, cfg) {
  const list = metric.series(snap, { palette: [], cfg, state: {} });
  return list.length === 1 ? list[0].text : list.map((s) => `${s.label} ${s.text}`).join(" / ");
}

// The GPUs that reported a given field. One GPU is just "GPU", several are told apart by their number.
function gpuList(snap, field) {
  return (Array.isArray(snap.gpu) ? snap.gpu : []).filter((g) => g[field] !== null && g[field] !== undefined);
}

function gpuLabel(g, count) {
  return count === 1 ? "GPU" : `gpu${g.index}`;
}

// The things a panel can show or hide one by one (each disk, each sensor): [id, label] pairs from the snapshot.
// An id is what a panel saves in its `hidden` list, so it has to be the same from one sample to the next: a disk's
// path, a sensor's name (a second sensor of the same name gets " 2" and so on).
function uniqueIds(labels) {
  const seen = {};
  return labels.map((l) => (seen[l] = (seen[l] || 0) + 1) === 1 ? l : `${l} ${seen[l]}`);
}

// What a panel with items lists, and the part of it a panel keeps: everything not in its saved `hidden` list.
function itemsOf(metric, snap) {
  return metric.items && snap ? metric.items(snap) : [];
}

// The Show list's entries for a list of sensors: [id, label, unknown]. An unknown one (a board chip's unlabelled input)
// is the only kind a person can rename.
function sensorItems(list) {
  const ids = uniqueIds(list.map((s) => s.label));
  return list.map((s, i) => [ids[i], s.label, s.unknown === true]);
}

// A name the person gave an item, by its id, else the name it came with. Names are kept in the panel's `names`.
const MAX_NAME_LENGTH = 40;
function cleanName(text) {
  return String(text).replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\s+/g, " ").trim().slice(0, MAX_NAME_LENGTH);
}

function nameOf(cfg, id, label) {
  const given = cfg && cfg.names && cfg.names[id];
  return typeof given === "string" && given ? given : label;
}

function isHidden(cfg, id) {
  return Array.isArray(cfg && cfg.hidden) && cfg.hidden.includes(id);
}

// Every fan the kernel reported: { label, rpm, max_rpm?, fault? }.
function fanList(snap) {
  return Array.isArray(snap.fans) ? snap.fans : [];
}

// Every temperature the kernel reported. A GPU's own temperature is part of the GPU panel.
function temperatureList(snap) {
  return Array.isArray(snap.temps) ? snap.temps : [];
}

// ids: the DOM ids a panel keeps (tests and styling rely on them).
// series(snap, ctx): ctx = { palette, state, cfg }, state lives per panel. A metric always returns its
// individual series; whether they share one display (merged) or each get their own (separate) is
// the view's business, decided by layoutFor().
const METRICS = {
  "cpu-composite": {
    label: "Composite-CPU", canMerge: false, canLevel: true, defaultView: "strip",
    ids: { panel: "cpu-panel", val: "cpu-val", canvas: "cpu-canvas" },
    headline: (snap) => `${snap.cpu.overall}%`,
    series: (snap) => {
      const cores = Object.keys(snap.cpu.per_core).length;
      return [{
        ...percentSeries("cpu", "CPU", snap.cpu.overall),
        detail: { label: "Composite CPU usage", text: `${snap.cpu.overall}%`, top: { label: "cores", value: String(cores) }, rich: false },
      }];
    },
  },
  "cpu-cores": {
    label: "Individual-Cores", canMerge: true, canLevel: true, defaultView: "bars",
    ids: { panel: "cpu-cores-panel", bars: "cpu-cores-bars" },
    series: (snap) => {
      const keys = Object.keys(snap.cpu.per_core).sort((a, b) => coreNumber(a) - coreNumber(b));
      return keys.map((k) => percentSeries(k, k.replace("cpu", "core"), snap.cpu.per_core[k]));
    },
  },
  "mem": {
    label: "MEM", colorBase: 1, canMerge: true, canLevel: true, canAbsolute: true, defaultView: "strip",
    ids: { panel: "mem-panel", val: "mem-val", canvas: "mem-canvas", bars: "mem-bars" },
    // A machine without swap shows memory alone, as it always did.
    headline: (snap, cfg) => headlineOf(METRICS.mem, snap, cfg),
    series: (snap, { cfg }) => {
      const m = snap.mem;
      const kb = (n) => n * 1024;
      if (!(m.swap_total_kb > 0)) return [capacitySeries("mem", "MEM", m.percent, kb(m.used_kb), kb(m.total_kb), cfg)];
      return [capacitySeries("mem", "physical", m.percent, kb(m.used_kb), kb(m.total_kb), cfg),
        capacitySeries("swap", "swap", m.swap_percent, kb(m.swap_used_kb), kb(m.swap_total_kb), cfg)];
    },
  },
  "net": {
    label: "NET", colorBase: 2, canMerge: true, canLevel: true, defaultView: "strip",
    ceilingKnown: (snap) => !!(snap && snap.net && snap.net.link_bytes_per_sec),
    ids: { panel: "net-panel", val: "net-val", canvas: "net-canvas" },
    headline: (snap) => `rx ${formatBytesPerSec(snap.net.rx_bytes_per_sec)} / tx ${formatBytesPerSec(snap.net.tx_bytes_per_sec)}`,
    series: (snap, { state }) => {
      const rx = snap.net.rx_bytes_per_sec;
      const tx = snap.net.tx_bytes_per_sec;
      // No fixed ceiling for a network, so scale to the highest seen since the panel was built.
      state.peak = Math.max(state.peak || 1024, rx, tx);
      // The link speed, when the hardware reports one, is what Colours grades against (see gradedScale).
      const ceiling = snap.net.link_bytes_per_sec || 0;
      const make = (key, label, value) =>
        ({ key, label, value, max: state.peak, ceiling, text: formatBytesPerSec(value) });
      return [make("rx", "rx", rx), make("tx", "tx", tx)];
    },
  },
  "disk": {
    label: "DISK", colorBase: 4, canMerge: true, canLevel: true, canAbsolute: true, defaultView: "bars",
    ids: { panel: "disk-panel", bars: "disk-bars" },
    items: (snap) => snap.disk.map((d) => [d.path, d.label, false]),
    series: (snap, { cfg }) => snap.disk.map((d) => d.ok
      ? capacitySeries(d.path, d.label, d.percent, d.used_bytes, d.total_bytes, cfg)
      : { key: d.path, label: d.label, value: 0, max: 100, text: "n/a" }),
  },
  "load": {
    label: "Backlog", canMerge: false, canLevel: true, defaultView: "number",
    help: "Backlog (the load average): how many programs were running or waiting their turn, averaged over the last 1, 5 and 15 minutes. CPU shows how busy the cores are right now, this shows how much work is queued for them, and the 1 minute figure against the 15 minute one shows whether it is building or draining. "
      + "Full scale is the number of CPU cores: at full scale every core is busy, above it work is queueing.",
    ids: { panel: "load-panel", val: "load-val" },
    headline: (snap) => `${snap.load["1m"]} / ${snap.load["5m"]} / ${snap.load["15m"]}`,
    series: (snap, { state }) => {
      const values = [snap.load["1m"], snap.load["5m"], snap.load["15m"]];
      // Full scale is the core count: load equal to the cores means fully busy.
      const cores = Object.keys(snap.cpu.per_core).length || 1;
      state.peak = Math.max(cores, state.peak || 0, ...values);
      return ["1m", "5m", "15m"].map((k, i) =>
        ({ key: k, label: k.replace("m", " min"), value: values[i], max: state.peak, text: String(values[i]) }));
    },
  },
  "cpu-freq": {
    label: "CPU-Freq", canMerge: true, canLevel: false, defaultView: "bars",
    ids: { panel: "cpu-freq-panel", bars: "cpu-freq-bars" },
    available: (snap) => !!snap.cpufreq && Object.keys(snap.cpufreq).length > 0,
    series: (snap) => {
      const cores = snap.cpufreq || {};
      const keys = Object.keys(cores).sort((a, b) => coreNumber(a) - coreNumber(b));
      const make = (key, label, cur, top) =>
        ({ key, label, value: cur, max: top, text: formatFrequency(cur) });
      return keys.map((k) => make(k, k.replace("cpu", "core"), cores[k].cur_khz / 1000, cores[k].max_khz / 1000));
    },
  },
  "temps": {
    label: "TEMPS", canMerge: true, canLevel: true, defaultView: "bars",
    ids: { panel: "temps-panel", bars: "temps-bars" },
    available: (snap) => temperatureList(snap).length > 0,
    items: (snap) => sensorItems(temperatureList(snap)),
    series: (snap) => {
      const sensors = temperatureList(snap);
      const ids = uniqueIds(sensors.map((t) => t.label));
      return sensors.map((t, i) => ({ key: ids[i], label: t.label, value: t.celsius, max: t.max_c, text: formatTemperature(t.celsius) }));
    },
  },
  "fans": {
    label: "FANS", canMerge: true, canLevel: false, defaultView: "bars",
    ids: { panel: "fans-panel", bars: "fans-bars" },
    items: (snap) => sensorItems(fanList(snap)),
    available: (snap) => fanList(snap).length > 0,
    // The bar is the speed against the fan's own top speed when the chip states one, otherwise against the fastest
    // seen since the panel was built. A fan at 0 is "stopped" and one that reports a fault says so.
    series: (snap, { state }) => {
      const fans = fanList(snap);
      state.peak = Math.max(state.peak || 1000, ...fans.map((f) => f.rpm));
      const ids = uniqueIds(fans.map((f) => f.label));
      return fans.map((f, i) => ({ key: ids[i], label: f.label, value: f.rpm, max: f.max_rpm || state.peak,
        text: f.fault ? "fault" : f.rpm === 0 ? "stopped" : `${f.rpm} rpm` }));
    },
  },
  "gpu": {
    label: "GPU", canMerge: true, canLevel: true, canAbsolute: true, defaultView: "bars",
    ids: { panel: "gpu-panel", bars: "gpu-bars" },
    // What the panel shows for each card, switched on and off in Modify. The capacity choices (percentage, size,
    // total) are for the memory part.
    parts: [["load", "Load"], ["mem", "Memory"], ["temp", "Temp"]],
    available: (snap) => gpuList(snap, "util_percent").length + gpuList(snap, "mem_total_bytes").length + gpuList(snap, "temp_c").length > 0,
    partAvailable: (snap, part) => gpuList(snap, { load: "util_percent", mem: "mem_total_bytes", temp: "temp_c" }[part]).length > 0,
    series: (snap, { cfg }) => {
      const cards = Array.isArray(snap.gpu) ? snap.gpu : [];
      const parts = visibleParts(cfg, "gpu", snap);
      const out = [];
      cards.forEach((g) => {
        // One card is simply "load", "mem", "temp"; several are told apart by their number.
        const name = (part) => (cards.length === 1 ? part : `gpu${g.index} ${part}`);
        if (parts.includes("load") && g.util_percent !== null && g.util_percent !== undefined) {
          out.push(percentSeries(`gpu${g.index}-load`, name("load"), g.util_percent));
        }
        if (parts.includes("mem") && g.mem_total_bytes) {
          out.push(capacitySeries(`gpu${g.index}-mem`, name("mem"),
            Math.round((g.mem_used_bytes / g.mem_total_bytes) * 1000) / 10, g.mem_used_bytes, g.mem_total_bytes, cfg));
        }
        if (parts.includes("temp") && g.temp_c !== null && g.temp_c !== undefined) {
          out.push({ key: `gpu${g.index}-temp`, label: name("temp"), value: g.temp_c, max: 100, text: formatTemperature(g.temp_c) });
        }
      });
      return out;
    },
  },
  "host": {
    label: "HOST", canMerge: false, canLevel: false, defaultView: "list", views: ["list"],
    ids: { panel: "host-panel", list: "host-list" },
    series: (snap) => {
      const h = snap.host || {};
      const rows = [];
      const add = (key, label, text) => rows.push({ key, label, value: 0, max: 0, text });
      if (h.hostname) add("hostname", "Host", h.hostname);
      if (h.os) add("os", "OS", h.os);
      if (h.kernel) add("kernel", "Kernel", h.arch ? `${h.kernel} (${h.arch})` : h.kernel);
      if (h.cpu_model || h.cpu_threads) {
        const threads = h.cpu_threads ? `${h.cpu_threads} thread${h.cpu_threads === 1 ? "" : "s"}` : "";
        add("cpu", "CPU", [h.cpu_model, h.cpu_model && threads ? `(${threads})` : threads].filter(Boolean).join(" "));
      }
      if (h.uptime_seconds !== undefined) add("uptime", "Uptime", formatDuration(h.uptime_seconds));
      if (h.tasks) add("tasks", "Tasks", `${h.tasks.running} running / ${h.tasks.total}`);
      if (h.battery) add("battery", "Battery", `${h.battery.percent}% ${h.battery.status.toLowerCase()}`);
      return rows;
    },
  },
};

// The one place a series gets its colour and its hiding. A metric returns what there is, in order; every series
// takes the next colour of the theme's palette from the metric's `colorBase`, so anything with more than one thing
// in a display tells them apart, and the ones a panel has hidden (its `hidden` list, by key) are left out after
// colouring, so hiding one does not recolour the rest.
for (const metric of Object.values(METRICS)) {
  const raw = metric.series;
  metric.series = (snap, ctx) => raw(snap, ctx)
    .map((s, i) => ({ ...s, label: nameOf(ctx.cfg, s.key, s.label), color: colorAt(ctx.palette, (metric.colorBase || 0) + i) }))
    .filter((s) => !isHidden(ctx.cfg, s.key));
}

// The views a panel may use: every metric draws as a series, the host facts only as a list.
function viewsFor(id) {
  return METRICS[id].views || VIEWS;
}

// How a panel's series share the display: "overlay" (all on one dial, chart or stack of bars), "stack"
// (a strip's charts one above the other, like merged bars) or "separate" (one display each).
// Numbers are always separate, laid over each other they cannot be read. A metric that cannot be merged
// (load: its three averages) overlays on a dial or chart and lists on bars.
// Views that always draw one display per series, so there is nothing to merge.
const ALWAYS_SEPARATE = ["number", "list", "ring", "steps", "flip", "dots"];

function layoutFor(cfg) {
  const metric = METRICS[cfg.id];
  if (ALWAYS_SEPARATE.includes(cfg.view)) return "separate";
  if (!metric.canMerge) return cfg.view === "bars" ? "separate" : "overlay";
  if (!cfg.merge) return "separate";
  return cfg.view === "strip" ? "stack" : "overlay";
}

// The parts of a panel that can be switched on and off (a GPU's load, memory and temperature): the saved ones that
// exist, in the metric's own order, or all of them. Never none, a panel with nothing to show is not a choice.
function shownParts(cfg, id) {
  const all = (METRICS[id || cfg.id].parts || []).map((p) => p[0]);
  const chosen = all.filter((p) => Array.isArray(cfg && cfg.parts) && cfg.parts.includes(p));
  return chosen.length ? chosen : all;
}

// Whether the machine can report a part at all (an Intel GPU has no memory or temperature of its own). Metrics
// that cannot tell leave partAvailable out and every part counts. No snapshot yet counts as available.
function partIsAvailable(metric, snap, part) {
  return !metric.partAvailable || !snap || metric.partAvailable(snap, part);
}

// The parts the panel actually shows: the chosen ones that exist here, or, when none of those exist, every part
// that does (a saved choice of "memory only" must not leave an Intel GPU's panel empty).
function visibleParts(cfg, id, snap) {
  const metric = METRICS[id || cfg.id];
  const exists = (p) => partIsAvailable(metric, snap, p);
  const shown = shownParts(cfg, id).filter(exists);
  return shown.length ? shown : metric.parts.map((p) => p[0]).filter(exists);
}

const DEFAULT_PANEL_IDS = ["cpu-composite", "mem", "net", "disk"];

function defaultPanel(id) {
  return { id, view: METRICS[id].defaultView, merge: false, pct: "used", amount: "off", total: false, size: 12 };
}

// The three capacity choices of a saved panel. The older switches map onto them: "free" became
// the percentage showing both, "usage" the size showing both.
function capacityChoices(given, allowed) {
  if (!allowed) return { pct: "used", amount: "off", total: false };
  const pct = PCT_MODES.includes(given.pct) ? given.pct : (given.free === true ? "both" : "used");
  const amount = AMOUNT_MODES.includes(given.amount) ? given.amount : (given.usage === true ? "both" : "off");
  const m = capacityMode({ pct, amount, total: given.total });
  return { pct: m.pct, amount: m.amount, total: m.total };
}

// The names a panel keeps: { names } when there are any, each cleaned, none empty, at most 200.
function keptNames(given) {
  if (!given || typeof given !== "object" || Array.isArray(given)) return {};
  const names = {};
  for (const [id, name] of Object.entries(given).slice(0, 200)) {
    const clean = typeof name === "string" ? cleanName(name) : "";
    if (clean) names[id] = clean;
  }
  return Object.keys(names).length ? { names } : {};
}

// Accepts the old string list, the new object list, or nothing at all.
// Unknown ids and duplicates are dropped, bad fields fall back to defaults.
function normalizePanels(raw) {
  const source = Array.isArray(raw) ? raw : DEFAULT_PANEL_IDS;
  const seen = new Set();
  const panels = [];
  for (const item of source) {
    const given = typeof item === "string" ? { id: item } : (item || {});
    if (!METRICS[given.id] || seen.has(given.id)) continue;
    seen.add(given.id);
    const base = defaultPanel(given.id);
    panels.push({
      id: given.id,
      view: viewsFor(given.id).includes(given.view) ? given.view : base.view,
      merge: METRICS[given.id].canMerge && given.merge === true,
      ...Object.fromEntries(Object.entries(VIEW_STYLES).filter(([view, s]) => s.options.some(([v]) => v === given[view])).map(([view]) => [view, given[view]])),
      ...(METRICS[given.id].parts ? { parts: shownParts(given, given.id) } : {}),
      ...(METRICS[given.id].items && Array.isArray(given.hidden) ? { hidden: given.hidden.filter((h) => typeof h === "string").slice(0, 200) } : {}),
      ...(METRICS[given.id].items ? keptNames(given.names) : {}),
      ...capacityChoices(given, !!METRICS[given.id].canAbsolute),
      size: SIZES.includes(given.size) ? given.size : base.size,
    });
  }
  return panels;
}
