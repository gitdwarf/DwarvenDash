// DwarvenDash frontend. Vanilla JS, no build step, no framework.
// Drawing lives in widgets.js, what each panel shows lives in metrics.js.
// This file wires them to the page: panels, launcher, themes, saving.

// Live panels, by metric id: { view, metric, cfg, state }. Rebuilt with the DOM.
const panelViews = {};
let latestSnap = null;

function buildPanel(cfg) {
  const metric = METRICS[cfg.id];
  const div = document.createElement("div");
  div.className = "panel";
  div.id = metric.ids.panel;
  div.dataset.size = cfg.size;
  div.dataset.view = cfg.view;

  const head = document.createElement("div");
  head.className = "panel-head";
  const label = document.createElement("span");
  label.className = "panel-label";
  label.textContent = metric.label.toUpperCase();
  if (metric.help) label.title = metric.help;
  head.appendChild(label);
  if (metric.ids.val) {
    const val = document.createElement("span");
    val.className = "panel-val";
    val.id = metric.ids.val;
    val.textContent = "--";
    val.hidden = headerRepeatsView(cfg.view, []);
    head.appendChild(val);
  }
  div.appendChild(head);

  const body = document.createElement("div");
  body.className = "panel-body";
  div.appendChild(body);
  return { div, body };
}

function makeSelect(className, title, options, current, onChange) {
  const select = document.createElement("select");
  select.className = className;
  select.title = title;
  for (const [value, text] of options) {
    const opt = document.createElement("option");
    opt.value = String(value);
    opt.textContent = text;
    select.appendChild(opt);
  }
  select.value = String(current);
  select.onchange = () => onChange(select.value);
  select.draggable = false;
  return select;
}

function changePanel(id, change) {
  Object.assign(currentConfig.panels.find((p) => p.id === id), change);
  renderMeters(currentConfig.panels, id);
  persistConfig();
  // A new kind of display wakes up too, when the sweep is on.
  if (change.view !== undefined && currentConfig.startup_sweep === true) startSweep([id]);
}

// Everything that edits a panel lives here, and only exists in Modify mode.
function buildPanelControls(cfg) {
  const metric = METRICS[cfg.id];
  const box = document.createElement("span");
  box.className = "panel-controls";

  const views = viewsFor(cfg.id);
  if (views.length > 1) {
    box.appendChild(makeSelect("panel-view", `View for ${metric.label}`,
      views.map((v) => [v, viewLabel(v, 2)]), cfg.view, (v) => changePanel(cfg.id, { view: v })));
  }
  if (VIEW_STYLES[cfg.view]) {
    box.appendChild(makeSelect("panel-style", `${VIEW_STYLES[cfg.view].title} (${metric.label})`,
      VIEW_STYLES[cfg.view].options, styleOf(cfg), (v) => changePanel(cfg.id, { [cfg.view]: v })));
  }
  box.appendChild(makeSelect("panel-size", `Size of ${metric.label}`,
    SIZES.map((s) => [s, SIZE_LABELS[s]]), cfg.size, (v) => changePanel(cfg.id, { size: parseInt(v, 10) })));

  if (metric.parts) {
    const chosen = shownParts(cfg);
    const visible = visibleParts(cfg, cfg.id, latestSnap);
    for (const [part, text] of metric.parts) {
      const exists = partIsAvailable(metric, latestSnap, part);
      const on = exists && visible.includes(part);
      const button = document.createElement("button");
      button.className = `panel-part panel-part-${part}` + (on ? " on" : "") + (exists ? "" : " unavailable");
      button.textContent = text;
      button.title = exists ? `${on ? "Hide" : "Show"} ${text.toLowerCase()} in ${metric.label}` : `${text} is not reported by this machine's ${metric.label}`;
      // The last one on stays on: a panel needs something to show. One that does not exist here cannot be switched.
      button.disabled = !exists || (on && visible.length === 1);
      button.onclick = () => changePanel(cfg.id, { parts: on ? chosen.filter((p) => p !== part) : metric.parts.map((p) => p[0]).filter((p) => p === part || chosen.includes(p)) });
      box.appendChild(button);
    }
  }

  if (metric.items) {
    const list = itemsList(cfg, metric);
    if (list) box.appendChild(list);
  }

  if (metric.canAbsolute) {
    box.appendChild(makeSelect("panel-pct", `Percentage shown for ${metric.label}`,
      PCT_MODES.map((m) => [m, PCT_LABELS[m]]), cfg.pct, (v) => changePanel(cfg.id, capacityChoices({ ...cfg, pct: v }, true))));
    box.appendChild(makeSelect("panel-amount", `Size shown for ${metric.label}`,
      AMOUNT_MODES.map((m) => [m, AMOUNT_LABELS[m]]), cfg.amount, (v) => changePanel(cfg.id, capacityChoices({ ...cfg, amount: v }, true))));
    const total = document.createElement("button");
    total.className = "panel-total" + (cfg.total ? " on" : "");
    total.textContent = "Total";
    total.title = `Show the total size of ${metric.label}`;
    total.onclick = () => changePanel(cfg.id, { total: !cfg.total });
    box.appendChild(total);
  }

  if (metric.canMerge && !ALWAYS_SEPARATE.includes(cfg.view)) {
    const merge = document.createElement("button");
    merge.className = "panel-merge" + (cfg.merge ? " on" : "");
    merge.textContent = cfg.merge ? "Merged" : "Separate";
    merge.title = `Merged lays the parts of ${metric.label} over each other on one display, separate gives each its own`;
    merge.onclick = () => changePanel(cfg.id, { merge: !cfg.merge });
    box.appendChild(merge);
  }

  const removeBtn = document.createElement("button");
  removeBtn.className = "panel-remove";
  removeBtn.textContent = "×";
  removeBtn.title = `Remove ${metric.label}`;
  removeBtn.onclick = () => removePanel(cfg.id);
  box.appendChild(removeBtn);
  return box;
}

// A Show list closes like any dropdown: a press anywhere else, or Escape (which first belongs to a name being typed).
// Opening another one is a press outside the first, so only one is ever open.
function closeItemsLists(pressed = null) {
  for (const box of document.querySelectorAll(".panel-items[open]")) {
    if (!(pressed && box.contains(pressed))) box.open = false;
  }
}
document.addEventListener("pointerdown", (e) => closeItemsLists(e.target), true);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !(e.target.closest && e.target.closest(".panel-item-name"))) closeItemsLists();
}, true);

// Which panel's Show list is open, so it stays open while a click rebuilds the panel.
let openItemsPanel = null;

// A Show list: a tick box for each disk or sensor the panel could show. The last one ticked stays ticked, a panel
// needs something to show. Nothing until the first sample says what there is.
function itemsList(cfg, metric) {
  const items = itemsOf(metric, latestSnap);
  if (items.length < 2) return null;
  const shown = items.filter(([id]) => !isHidden(cfg, id)).map(([id]) => id);
  const box = document.createElement("details");
  box.className = "panel-items";
  box.open = openItemsPanel === cfg.id;
  box.ontoggle = () => { if (box.open) openItemsPanel = cfg.id; else if (openItemsPanel === cfg.id) openItemsPanel = null; };
  const summary = document.createElement("summary");
  summary.textContent = `Show ${shown.length}/${items.length}`;
  summary.title = `Choose what ${metric.label} shows`;
  box.appendChild(summary);
  const menu = document.createElement("div");
  menu.className = "panel-items-menu";
  for (const [id, label, unknown] of items) {
    const line = document.createElement("div");
    line.className = "panel-item";
    const row = document.createElement("label");
    const tick = document.createElement("input");
    tick.type = "checkbox";
    tick.checked = shown.includes(id);
    tick.disabled = tick.checked && shown.length === 1;
    tick.onchange = () => changePanel(cfg.id, { hidden: items.map(([i]) => i).filter((i) => (i === id ? !tick.checked : !shown.includes(i))) });
    const shownName = nameOf(cfg, id, label);
    const name = document.createElement("span");
    name.textContent = ` ${shownName}`;
    if (shownName !== label) name.title = label;
    row.append(tick, name);
    line.appendChild(row);
    if (unknown) line.appendChild(renameButton(cfg, id, label, name));
    menu.appendChild(line);
  }
  box.appendChild(menu);
  return box;
}

// Rename: the one way a person names what the kernel does not (an unlabelled board input). The name replaces the label
// in the box; Enter or leaving the box keeps it, Escape drops the edit, and an empty name goes back to the original.
function renameButton(cfg, id, label, nameEl) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "panel-item-rename";
  button.textContent = "rename";
  button.title = `Name ${label} yourself`;
  button.onclick = () => {
    const field = document.createElement("input");
    field.type = "text";
    field.className = "panel-item-name";
    field.maxLength = MAX_NAME_LENGTH;
    field.value = nameOf(cfg, id, label);
    field.placeholder = label;
    let settled = false;
    const finish = (keep) => {
      if (settled) return;
      settled = true;
      const clean = cleanName(field.value);
      if (!keep || clean === nameOf(cfg, id, label)) { renderMeters(currentConfig.panels, cfg.id); return; }
      const names = { ...(cfg.names || {}) };
      if (clean && clean !== label) names[id] = clean; else delete names[id];
      changePanel(cfg.id, { names: Object.keys(names).length ? names : undefined });
    };
    field.onkeydown = (e) => { if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); };
    field.onblur = () => finish(true);
    nameEl.replaceWith(field);
    const panel = field.closest(".panel");
    if (panel) panel.draggable = false; // a dragged panel would not let the text be selected (Firefox)
    button.remove();
    field.focus();
    field.select();
  };
  return button;
}

// The view menu names each view in the singular or plural by how many series the panel draws (set on every update).
function labelViews(live, count) {
  const panel = document.getElementById(live.metric.ids.panel);
  if (!panel) return;
  for (const option of panel.querySelectorAll(".panel-view option")) {
    const text = viewLabel(option.value, count);
    if (option.textContent !== text) option.textContent = text;
  }
}

function updatePanel(live, snap, palette, sweep = null) {
  // A panel whose ceiling appears or goes (a cable plugged in) is drawn again, graded or not.
  const graded = isGraded(live.cfg, snap);
  if (live.graded !== graded) {
    live.graded = graded;
    reinitPanel(live);
    return;
  }
  const series = gradedScale(live.metric.series(snap, { palette, state: live.state, cfg: live.cfg }), isGraded(live.cfg));
  labelViews(live, series.length);
  if (sweep === null) live.view.update(series);
  else live.view.update(sweepHasOwnRun(live.cfg.view) ? series : sweepSeries(series, sweep.elapsed, sweep.plan), { trailAt: sweepTrailAt(sweep.elapsed, sweep.plan), sweep: { elapsed: sweep.elapsed, plan: sweep.plan } });
  const valEl = live.metric.ids.val && document.getElementById(live.metric.ids.val);
  if (valEl) {
    valEl.textContent = live.metric.headline(snap, live.cfg);
    valEl.hidden = headerRepeatsView(live.cfg.view, series);
  }
}

// The startup sweep (sweep.js has the timetable). While a panel is in it, it is driven by the sweep and
// the live readings skip it; strips and lists carry on as normal. Stage classes on the panel hide
// the header, the colour and the footer until their turn, the stylesheet does the hiding.
const sweeping = new Set();
const isSwept = (live) => SWEEP_VIEWS.includes(live.cfg.view);
const SWEEP_CLASSES = { header: "sweep-noheader", colour: "sweep-nocolour", footer: "sweep-nofooter" };

function setSweepStage(live, stage) {
  const panel = document.getElementById(live.metric.ids.panel);
  if (!panel) return;
  for (const [name, cls] of Object.entries(SWEEP_CLASSES)) panel.classList.toggle(cls, stage ? !stage[name] : false);
}

// How many series a panel shows right now, so an in-turn sweep leaves room for each one's run.
function partsOf(live) {
  return live.metric.series(latestSnap, { palette: readPalette(), state: live.state, cfg: live.cfg }).length;
}

// runSweep with the skip: any click or key press ends it on the real readings.
const runningSweeps = new Set();

function runWithSkip(plans, order, draw, finish) {
  const skip = () => stop();
  const stop = runSweep(plans, order, draw, finish, () => {
    document.removeEventListener("pointerdown", skip, true);
    document.removeEventListener("keydown", skip, true);
    runningSweeps.delete(stop);
  });
  runningSweeps.add(stop);
  document.addEventListener("pointerdown", skip, true);
  document.addEventListener("keydown", skip, true);
}

// Ends every sweep on the real readings, before the panels are drawn again.
function stopSweeps() {
  for (const stop of [...runningSweeps]) stop();
}

// Set by the first press or key: a sweep that has not started yet then never does.
let userActed = false;
for (const kind of ["pointerdown", "keydown"]) document.addEventListener(kind, () => { userActed = true; }, true);

// A tap on a status lamp starts it over: the stream is reconnected, the lamp forgets what it was
// showing, and with the startup sweep on it runs its sequence before settling on the real state.
function resetDot(dot) {
  reconnectEvents();
  holdStatus(null, dot);
  if (!sweepAllowed() || currentConfig.startup_sweep !== true) return;
  runWithSkip([SWEEP_DOT_PLAN], "together", (i, elapsed) => holdStatus(sweepDots(elapsed), dot), () => holdStatus(null, dot));
}

// Builds a panel's display again from nothing, on the latest reading. A display that got stuck
// (a sweep that never finished, state from a broken connection) comes back right.
function reinitPanel(live) {
  sweeping.delete(live.cfg.id);
  const body = document.getElementById(live.metric.ids.panel).querySelector(".panel-body");
  live.view.destroy();
  body.textContent = "";
  live.view = makeView(live.cfg, live.metric, body);
  live.state = {};
  if (latestSnap) updatePanel(live, latestSnap, readPalette());
  // The new display has none of the row's matched text heights yet; without this the row is short until the next
  // reading arrives, and the panels in it jump up and back.
  alignDials();
}

// A tap on a panel's display: reconnect, rebuild it, and with the startup sweep on, its sequence.
function resetPanel(panelEl) {
  if (modifyMode) return;
  const live = Object.values(panelViews).find((l) => l.metric.ids.panel === panelEl.id);
  if (!live) return;
  reconnectEvents();
  reinitPanel(live);
  if (currentConfig.startup_sweep === true) startSweep([live.cfg.id]);
}

// ids: the panels to run, default all of them.
function startSweep(ids) {
  if (!latestSnap || !sweepAllowed()) return;
  const chosen = (ids || Object.keys(panelViews)).map((id) => panelViews[id]).filter((live) => live && isSwept(live) && !sweeping.has(live.cfg.id));
  // The status dots go first, with the whole dash and not with a single panel's view change.
  const dots = !ids && document.querySelector(".status-dot") !== null;
  if (!chosen.length && !dots) return;
  chosen.forEach((live) => sweeping.add(live.cfg.id));
  const order = currentConfig.sweep_order;
  const plans = chosen.map((live) => sweepPlan(isGraded(live.cfg), partsOf(live), order, sweepRunMs(live.cfg, isGraded(live.cfg))));
  if (dots) plans.unshift(SWEEP_DOT_PLAN);
  const lead = dots ? 1 : 0;
  const palette = readPalette();
  const current = (live) => panelViews[live.cfg.id] === live;
  runWithSkip(plans, order, (i, elapsed) => {
    if (i < lead) { holdStatus(sweepDots(elapsed)); return; }
    const live = chosen[i - lead];
    if (!current(live)) return;
    setSweepStage(live, sweepStage(elapsed, plans[i]));
    updatePanel(live, latestSnap, palette, { elapsed, plan: plans[i] });
  }, (i) => {
    if (i < lead) { holdStatus(null); return; }
    const live = chosen[i - lead];
    sweeping.delete(live.cfg.id);
    if (!current(live)) return;
    setSweepStage(live, null);
    updatePanel(live, latestSnap, readPalette());
  });
}

// Tapping a lamp or a display resets it, like tapping a real gauge. One listener for all of them.
// A lamp sits inside a launcher link, so its tap must not open the app.
document.addEventListener("click", (e) => {
  const cell = e.target.closest && e.target.closest(".status-cell");
  if (cell) {
    e.preventDefault();
    e.stopPropagation();
    resetDot(cell.querySelector(".status-dot"));
    return;
  }
  const panel = e.target.closest && e.target.closest("#meters .panel");
  if (panel && !e.target.closest(".panel-controls")) resetPanel(panel);
}, true);

// Colours is one switch for the whole dashboard. A panel takes it when its numbers have a ceiling to grade against:
// NET has one only when the hardware reports its link speed (a Wi-Fi card does not).
function isGraded(cfg, snap = latestSnap) {
  const metric = METRICS[cfg.id];
  if (currentConfig.colours !== true || !metric || !metric.canLevel) return false;
  return metric.ceilingKnown ? metric.ceilingKnown(snap) : true;
}

// The one place a panel's display is made, when it is first drawn and when a tap rebuilds it.
function makeView(cfg, metric, body) {
  return createView(cfg.view, body, { canvasId: metric.ids.canvas, barsId: metric.ids.bars, listId: metric.ids.list, graded: isGraded(cfg), layout: layoutFor(cfg), style: styleOf(cfg) });
}

// The panels are emptied and drawn again, and their contents size themselves a little later, so the page is briefly
// short and a browser pulls a reader near the bottom up it; a panel that changes height (a different display) moves
// what is below it. For a moment after, the area keeps its height and the edited panel (anchorId) is held at the
// same place on the screen. Scrolling or typing by the reader ends the hold at once.
const SETTLE_MS = 1000;
// Not a mouse press: letting go of the height then would move the page under a click that is part way through.
const READER_INPUT = ["wheel", "touchstart", "keydown"];
let endHold = null;

function renderMeters(panels, anchorId = null) {
  if (endHold) endHold();
  const container = document.getElementById("meters");
  const panelEl = () => (METRICS[anchorId] ? document.getElementById(METRICS[anchorId].ids.panel) : null);
  const wasAt = panelEl()?.getBoundingClientRect().top;
  container.style.minHeight = `${container.offsetHeight}px`;
  drawMeters(panels);

  const hold = () => {
    const el = panelEl();
    if (el && wasAt !== undefined) window.scrollBy(0, el.getBoundingClientRect().top - wasAt);
  };
  hold();
  const watcher = new ResizeObserver(hold);
  watcher.observe(container);
  const timer = setTimeout(() => endHold(), SETTLE_MS);
  endHold = () => {
    clearTimeout(timer);
    for (const type of READER_INPUT) window.removeEventListener(type, endHold, true);
    container.style.minHeight = "";
    hold();
    watcher.disconnect();
    endHold = null;
  };
  for (const type of READER_INPUT) window.addEventListener(type, endHold, { capture: true, once: true, passive: true });
}

function drawMeters(panels) {
  const container = document.getElementById("meters");
  for (const id of Object.keys(panelViews)) {
    panelViews[id].view.destroy();
    delete panelViews[id];
  }
  container.innerHTML = "";
  sweeping.clear();

  panels.forEach((cfg, index) => {
    const metric = METRICS[cfg.id];
    if (!metric) return;
    const { div, body } = buildPanel(cfg);

    if (modifyMode) {
      div.classList.add("modify");
      div.draggable = true;
      div.dataset.panelIndex = index;
      div.addEventListener("dragstart", onPanelDragStart);
      div.addEventListener("dragover", onPanelDragOver);
      div.addEventListener("drop", onPanelDrop);
      div.addEventListener("dragend", onPanelDragEnd);
      div.querySelector(".panel-head").appendChild(buildPanelControls(cfg));
    }

    // Attached before the view is made: a strip chart measures its canvas on creation.
    container.appendChild(div);
    const view = makeView(cfg, metric, body);
    panelViews[cfg.id] = { view, metric, cfg, state: {}, graded: isGraded(cfg) };
  });

  refreshPanels();
}

// Redraw every panel from the latest snapshot, so a change of colours shows now, not on the next tick.
function refreshPanels() {
  if (!latestSnap) return;
  const palette = readPalette();
  for (const live of Object.values(panelViews)) updatePanel(live, latestSnap, palette);
  alignDials();
}

function alignDials() {
  alignTops(document.getElementById("meters"));
}

let panelDragSource = null;

function onPanelDragStart(e) {
  panelDragSource = parseInt(e.currentTarget.dataset.panelIndex, 10);
  e.currentTarget.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move";
}

function onPanelDragOver(e) {
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
}

function onPanelDrop(e) {
  e.preventDefault();
  if (panelDragSource === null) return;
  const targetIndex = parseInt(e.currentTarget.dataset.panelIndex, 10);
  if (panelDragSource === targetIndex) return;

  const panels = currentConfig.panels;
  const [moved] = panels.splice(panelDragSource, 1);
  let insertIndex = targetIndex;
  if (panelDragSource < targetIndex) insertIndex -= 1;
  panels.splice(insertIndex, 0, moved);

  renderMeters(panels);
  persistConfig();
}

function onPanelDragEnd(e) {
  e.currentTarget.classList.remove("dragging");
  panelDragSource = null;
}

function removePanel(id) {
  currentConfig.panels = currentConfig.panels.filter((p) => p.id !== id);
  renderMeters(currentConfig.panels);
  renderAvailablePanels();
  persistConfig();
}

function addPanel(id) {
  currentConfig.panels.push(defaultPanel(id));
  renderMeters(currentConfig.panels);
  renderAvailablePanels();
  persistConfig();
}

function renderAvailablePanels() {
  const container = document.getElementById("available-panels");
  if (!modifyMode) {
    container.innerHTML = "";
    container.style.display = "none";
    return;
  }
  const present = new Set(currentConfig.panels.map((p) => p.id));
  // A metric with an available() check is offered only once the host has shown it can report it.
  const offered = (id) => !METRICS[id].available || (latestSnap !== null && METRICS[id].available(latestSnap));
  const available = Object.keys(METRICS).filter((id) => !present.has(id) && offered(id));
  container.innerHTML = "";
  if (available.length === 0) {
    container.style.display = "none";
    return;
  }
  container.style.display = "";

  const title = document.createElement("div");
  title.className = "available-apps-title";
  title.textContent = "AVAILABLE PANELS";
  container.appendChild(title);

  const list = document.createElement("div");
  list.className = "available-apps-list";
  for (const id of available) {
    const row = document.createElement("div");
    row.className = "available-app-row";
    const name = document.createElement("span");
    name.textContent = METRICS[id].label;
    row.appendChild(name);
    const addBtn = document.createElement("button");
    addBtn.textContent = "Add";
    addBtn.title = `Add the ${METRICS[id].label} panel to the dashboard`;
    addBtn.onclick = () => addPanel(id);
    row.appendChild(addBtn);
    list.appendChild(row);
  }
  container.appendChild(list);
}

const BOOKMARK_GROUP = "Bookmarks";

function renderLauncher(groups) {
  const container = document.getElementById("launcher");
  container.innerHTML = "";

  // Always rendered now, not just when there are existing links:
  // this is the single gateway into both editing what's already added
  // AND discovering what's available to add, a brand-new user with
  // nothing added yet still needs a way in.
  const header = document.createElement("div");
  header.className = "launcher-header";

  // The modify-mode options sit in a row of their own under the title bar.
  const tools = document.getElementById("brand-tools");
  tools.textContent = "";
  setStatusLetters(currentConfig.status_letters === true);
  if (modifyMode) {
    header.appendChild(renderToggle("App status", currentConfig.app_status === true, (on) => {
      currentConfig.app_status = on;
      renderLauncher(currentConfig.launcher);
      persistConfig();
    }, "status-toggle", "App status: a lamp on each app button showing whether that app is running"));
    header.appendChild(renderSegmented([
      { id: "lamps", label: "Lamps", title: "Coloured lamps: green for running, red for not running" },
      { id: "text", label: "Text", title: "Text indicators: U for running, D for not running (for anyone who cannot tell red from green)" },
    ], currentConfig.status_letters === true ? "text" : "lamps", (style) => {
      currentConfig.status_letters = style === "text";
      setStatusLetters(currentConfig.status_letters);
      persistConfig();
      renderLauncher(currentConfig.launcher);
    }, "status-style", "status-style-btn"));
    if (themeChoices) tools.appendChild(renderThemeSwitcher());
  }
  renderLayoutControls();
  if (modifyMode) {
    tools.appendChild(renderToggle("Hostname", currentConfig.show_hostname === true, (on) => {
      currentConfig.show_hostname = on;
      renderHostname();
      persistConfig();
    }, "hostname-toggle", "Hostname: show this machine's name in the title bar"));
    const colours = spell("Colours", "Colors");
    tools.appendChild(renderToggle(colours, currentConfig.colours === true, (on) => {
      currentConfig.colours = on;
      persistConfig();
      renderMeters(currentConfig.panels);
    }, "colours-toggle", `${colours}: ${spell("colour", "color")} the panels by level, green to red (or cyan, yellow and magenta on flaps). NET only when the kernel reports its link speed`));
    tools.appendChild(makeSelect("temperature-unit", "The unit temperatures are shown in: Auto follows your browser's language",
      [["auto", `Auto (${TEMPERATURE_UNITS[localeTemperatureUnit(navigator.language)]})`], ["C", "\u00b0C"], ["F", "\u00b0F"]],
      ["C", "F"].includes(currentConfig.temperature_unit) ? currentConfig.temperature_unit : "auto",
      (v) => { currentConfig.temperature_unit = v; setTemperatureUnit(v); persistConfig(); refreshPanels(); }));
    tools.appendChild(renderToggle("Startup sweep", currentConfig.startup_sweep === true, (on) => {
      currentConfig.startup_sweep = on;
      persistConfig();
      renderLauncher(currentConfig.launcher);
      if (on) startSweep();
    }, "sweep-toggle", "Startup sweep: wake the dashboard up like a car dash when the page opens and when a view changes. Tap a lamp or a panel to run it again"));
    if (currentConfig.startup_sweep === true) {
      tools.appendChild(makeSelect("sweep-order", "Run the panels together or one after another",
        [["together", "Simultaneous"], ["in-turn", "Sequential"]], currentConfig.sweep_order === "in-turn" ? "in-turn" : "together",
        (v) => { currentConfig.sweep_order = v; persistConfig(); }));
    }
  }
  const modifyButton = document.getElementById("launcher-modify-toggle");
  modifyButton.textContent = modifyMode ? "Done" : "Modify";
  modifyButton.title = modifyMode ? "Done: leave Modify mode" : "Modify: add, remove, move and restyle the panels and apps";
  container.appendChild(header);

  // Page order is panels, apps, bookmarks. Bookmarks get their own slot below
  // the "available to add" box so that box never splits them.
  const bookmarkBox = document.getElementById("launcher-bookmarks");
  bookmarkBox.textContent = "";
  groups.forEach((group, groupIndex) => {
    const target = group.group === BOOKMARK_GROUP ? bookmarkBox : container;
    target.appendChild(buildLauncherGroup(group, groupIndex));
  });
}

// One launcher group as an element. Knows nothing about where it will sit.
function buildLauncherGroup(group, groupIndex) {
  const groupEl = document.createElement("div");
  groupEl.className = "launcher-group";

  const title = document.createElement("div");
  title.className = "launcher-group-title";
  title.textContent = group.group;
  groupEl.appendChild(title);

  const links = document.createElement("div");
  links.className = "launcher-links";

  (group.links || []).forEach((link, linkIndex) => {
    const item = document.createElement("div");
    item.className = "launcher-link-item";

    const a = document.createElement("a");
    a.href = link.url;
    a.textContent = link.title;
    a.target = "_blank";
    a.rel = "noopener noreferrer";

    if (modifyMode) {
      item.classList.add("modify");
      item.draggable = true;
      item.dataset.groupIndex = groupIndex;
      item.dataset.linkIndex = linkIndex;
      item.addEventListener("dragstart", onLauncherDragStart);
      item.addEventListener("dragover", onLauncherDragOver);
      item.addEventListener("drop", onLauncherDrop);
      item.addEventListener("dragend", onLauncherDragEnd);
      // Dragging to reorder and clicking to open conflict on the
      // same element, disable the actual navigation while rearranging,
      // "Done" restores normal link behaviour immediately after.
      a.onclick = (e) => e.preventDefault();
    }

    a.prepend(linkIcon(link));
    item.appendChild(a);
    if (currentConfig.app_status === true && link.type === "app") item.appendChild(statusCell(link));

    if (modifyMode) {
      const removeBtn = document.createElement("button");
      removeBtn.className = "launcher-link-remove";
      removeBtn.textContent = "\u00d7";
      removeBtn.title = `Remove ${link.title}`;
      removeBtn.onclick = () => removeLauncherLink(groupIndex, linkIndex, removeBtn);
      item.appendChild(removeBtn);
    }

    links.appendChild(item);
  });

  groupEl.appendChild(links);
  return groupEl;
}

let currentConfig = null;
let modifyMode = false;
let dragSource = null;

// One labelled checkbox. onChange gets the new state.
function renderToggle(text, checked, onChange, className, title) {
  const label = document.createElement("label");
  label.className = className;
  label.title = title || text;
  const box = document.createElement("input");
  box.type = "checkbox";
  box.checked = checked;
  box.onchange = () => onChange(box.checked);
  label.append(box, ` ${text}`);
  return label;
}

// One row of exclusive buttons. items: [{ id, label }]. The two class names
// keep each use individually addressable (tests, styling) on top of .seg.
// items: [{ id, label, title? }]. A button without a title of its own says what it picks.
function renderSegmented(items, current, onPick, wrapClass, btnClass) {
  const wrap = document.createElement("div");
  wrap.className = `seg ${wrapClass}`;
  for (const item of items) {
    const btn = document.createElement("button");
    btn.textContent = item.label;
    btn.className = `seg-btn ${btnClass}`;
    btn.title = item.title || item.label;
    if (item.id === current) btn.classList.add("active");
    btn.onclick = () => onPick(item.id);
    wrap.appendChild(btn);
  }
  return wrap;
}

// The themes on offer are the valid XML files in the themes directory, asked
// for each time Modify is opened so a file dropped in there shows up at once.
let themeChoices = null;

async function loadThemes() {
  try {
    themeChoices = await fetch("/themes").then((r) => r.json());
  } catch (e) {
    themeChoices = null;
  }
}

function renderThemeSwitcher() {
  const wrap = document.createElement("label");
  wrap.className = "theme-switcher";
  wrap.title = "Theme: the colours of the whole dashboard";
  wrap.append("theme: ", makeSelect("theme-switcher-select", "Theme", themeChoices.themes.map((t) => [t.id, t.label]), themeChoices.active, setTheme));
  return wrap;
}

// The server writes the chosen theme as CSS into the user's own directory and
// remembers the choice. The page then just loads that stylesheet again.
async function setTheme(theme) {
  const resp = await fetch("/theme", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ theme }),
  });
  if (!resp.ok) {
    // The file went away or stopped being valid since the list was read.
    await loadThemes();
    renderLauncher(currentConfig.launcher);
    return;
  }
  currentConfig.theme = theme;
  themeChoices.active = theme;
  await reloadThemeCss();
  // The gauge's zones and the other scale colours come from the theme when a panel is built, so panels are rebuilt.
  renderMeters(currentConfig.panels);
  renderLauncher(currentConfig.launcher);
}

function reloadThemeCss() {
  return new Promise((resolve) => {
    const old = document.getElementById("theme-css");
    const link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = `theme.css?v=${Date.now()}`;
    link.onload = link.onerror = () => {
      old.remove();
      link.id = "theme-css";
      resolve();
    };
    old.after(link);
  });
}

async function setLayout(next) {
  currentConfig.layout = normalizeLayout(next);
  applyLayout(currentConfig.layout);
  // Panel widths changed with no window resize, and a strip chart only
  // measures its canvas when built, so the panels are rebuilt.
  renderMeters(currentConfig.panels);
  renderLauncher(currentConfig.launcher);
  await persistConfig();
}

// Modify-mode controls: how the sections are arranged (top row, beside the
// theme), and per section its place in the order and its list style.
function renderLayoutControls() {
  const layout = normalizeLayout(currentConfig.layout);
  if (modifyMode) {
    document.getElementById("brand-tools").appendChild(renderSegmented(
      LAYOUT_MODES.map((id) => ({ id, label: MODE_LABELS[id], title: MODE_TITLES[id] })), layout.mode,
      (mode) => setLayout({ ...layout, mode }), "layout-switcher", "layout-switcher-btn"));
  }

  // Arrows follow what is on screen: a narrow window stacks the columns.
  const sideways = sectionsSideBySide(layout);
  const [earlier, later] = sideways ? ["\u25c0", "\u25b6"] : ["\u25b2", "\u25bc"];
  const [earlierWord, laterWord] = sideways ? ["left", "right"] : ["up", "down"];
  for (const name of SECTIONS) {
    const box = document.getElementById(`tools-${name}`);
    box.textContent = "";
    if (!modifyMode) continue;

    const label = document.createElement("span");
    label.className = "sec-name";
    label.textContent = SECTION_LABELS[name];
    box.appendChild(label);

    if (name !== "panels") {
      box.appendChild(renderSegmented(
        LIST_STYLES.map((id) => ({ id, label: LIST_LABELS[id], title: `${SECTION_LABELS[name]}: ${LIST_TITLES[id]}` })), layout[name],
        (style) => setLayout({ ...layout, [name]: style }), "list-switcher", "list-switcher-btn"));
    }

    const position = layout.order.indexOf(name);
    for (const [glyph, word, delta, disabled] of [
      [earlier, earlierWord, -1, position === 0],
      [later, laterWord, 1, position === layout.order.length - 1],
    ]) {
      const btn = document.createElement("button");
      btn.className = "sec-move";
      btn.textContent = glyph;
      btn.title = `Move ${SECTION_LABELS[name]} ${word}`;
      btn.disabled = disabled;
      btn.onclick = () => setLayout(moveSection(layout, name, delta));
      box.appendChild(btn);
    }
  }
}

function onLauncherDragStart(e) {
  dragSource = {
    groupIndex: parseInt(e.currentTarget.dataset.groupIndex, 10),
    linkIndex: parseInt(e.currentTarget.dataset.linkIndex, 10),
  };
  e.currentTarget.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move";
}

function onLauncherDragOver(e) {
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
}

function onLauncherDrop(e) {
  e.preventDefault();
  if (!dragSource) return;

  const target = {
    groupIndex: parseInt(e.currentTarget.dataset.groupIndex, 10),
    linkIndex: parseInt(e.currentTarget.dataset.linkIndex, 10),
  };
  if (dragSource.groupIndex === target.groupIndex &&
      dragSource.linkIndex === target.linkIndex) {
    return;
  }

  const groups = currentConfig.launcher;
  const [moved] = groups[dragSource.groupIndex].links.splice(dragSource.linkIndex, 1);

  let insertIndex = target.linkIndex;
  if (dragSource.groupIndex === target.groupIndex &&
      dragSource.linkIndex < target.linkIndex) {
    insertIndex -= 1;
  }
  groups[target.groupIndex].links.splice(insertIndex, 0, moved);

  renderLauncher(groups);
  persistConfig();
}

function onLauncherDragEnd(e) {
  e.currentTarget.classList.remove("dragging");
  dragSource = null;
}

async function removeLauncherLink(groupIndex, linkIndex, buttonEl) {
  const link = currentConfig.launcher[groupIndex].links[linkIndex];

  if (buttonEl) {
    buttonEl.disabled = true;
    buttonEl.textContent = "...";
  }

  // Bookmarks have no backing process at all, calling /deprovision-app
  // on one would just 404 ("not a registered app"), correctly, since
  // it isn't one. Missing type means it predates this field, the only
  // kind that existed then was a real app, treated as one here too.
  if (link.type === "bookmark") {
    currentConfig.launcher[groupIndex].links.splice(linkIndex, 1);
    renderLauncher(currentConfig.launcher);
    await persistConfig();
    return;
  }

  try {
    const resp = await fetch("/deprovision-app", {
      method: "POST",
      body: JSON.stringify({ app: link.title }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      alert(`Could not remove ${link.title}: ${err.error || resp.status}`);
      if (buttonEl) {
        buttonEl.disabled = false;
        buttonEl.textContent = "\u00d7";
      }
      return;
    }
  } catch (e) {
    alert(`Could not remove ${link.title}: ${e}`);
    if (buttonEl) {
      buttonEl.disabled = false;
      buttonEl.textContent = "\u00d7";
    }
    return;
  }

  // Re-fetch rather than splice locally: the server only drops the
  // launcher entry once the real teardown actually succeeded, so the
  // server's config is the source of truth here, not an optimistic
  // guess made before we knew the removal worked.
  currentConfig = await fetch("/config.json").then((r) => r.json());
  setTemperatureUnit(currentConfig.temperature_unit);
  renderLauncher(currentConfig.launcher);
  await loadAvailableApps();
}

async function showVersion() {
  try {
    const { version } = await fetch("/version.json").then((r) => r.json());
    document.getElementById("version").textContent = `v${version}`;
  } catch (e) {
    // A version label is not worth an error, leave it empty.
  }
}

// The machine's name, in the middle of the title bar, when the option is on.
let hostName = null;

function renderHostname() {
  const text = currentConfig && currentConfig.show_hostname === true && hostName ? hostName : "";
  const el = document.getElementById("brand-host");
  if (el.textContent === text) return;
  el.textContent = text;
  fitHostname();
}

async function toggleModify() {
  stopSweeps();
  modifyMode = !modifyMode;
  if (modifyMode) await loadThemes();
  renderMeters(currentConfig.panels);
  renderAvailablePanels();
  renderLauncher(currentConfig.launcher);
  loadAvailableApps();
  renderAddBookmark();
}

// Ends the session on the server (the cookie alone would not), then back to the sign-in page.
async function logOut() {
  try {
    await fetch("/logout", { method: "POST", credentials: "same-origin", redirect: "manual" });
  } catch (e) {
    // Offline or the server is gone: the sign-in page is still where to go.
  }
  window.location.assign("/login");
}

async function persistConfig() {
  try {
    await fetch("/config.json", {
      method: "POST",
      body: JSON.stringify(currentConfig),
    });
  } catch (e) {
    alert(`Could not save dashboard layout: ${e}`);
  }
}

let sweepOffered = false;
let sweepWaits = 0;

// The first reading can be missing parts (a core's percentage needs two samples), and a sweep planned
// on nothing is over before the parts arrive. So it waits for every swept panel to have something to
// draw, for a few readings at most so that a panel with nothing to show cannot hold it up.
function sweepDue() {
  sweepWaits += 1;
  if (!currentConfig || currentConfig.startup_sweep !== true || userActed || sweepWaits > SWEEP_WAIT_READINGS) return true;
  return Object.values(panelViews).every((live) => !isSwept(live) || partsOf(live) > 0);
}

let eventSource = null;
let lastReading = Date.now();

// Closes the live stream and opens it again: a dropped or stalled connection starts afresh.
function reconnectEvents() {
  if (eventSource) eventSource.close();
  lastReading = Date.now();
  connectEvents();
}

// A mobile connection can stall without the browser noticing: no error, no close, the page just keeps
// the last reading. A reading comes every second and a half, so five seconds of silence in a visible
// page means the stream is dead, and it is opened again. The watchdog only ever does what a tap does.
const WATCHDOG_SILENT_MS = 5000;

function startWatchdog() {
  setInterval(() => {
    if (!document.hidden && Date.now() - lastReading > WATCHDOG_SILENT_MS) reconnectEvents();
  }, 1000);
}

function connectEvents() {
  const source = new EventSource("/events");
  eventSource = source;

  source.onmessage = (event) => {
    const snap = JSON.parse(event.data);
    lastReading = Date.now();

    latestSnap = snap;
    hostName = (snap.host && snap.host.hostname) || null;
    renderHostname();
    // Once per page load, on the first reading, when the option is on. Before the panels and the
    // status dots are drawn, so the first thing on screen is the blank dash, not a flash of real values.
    if (!sweepOffered && sweepDue()) {
      sweepOffered = true;
      if (currentConfig && currentConfig.startup_sweep === true && !userActed) startSweep();
    }
    applyStatus(snap.apps);
    const palette = readPalette();
    for (const live of Object.values(panelViews)) if (!(sweeping.has(live.cfg.id) && isSwept(live))) updatePanel(live, snap, palette);
    alignDials();
  };

  source.onerror = () => {
    // EventSource auto-reconnects on its own, nothing to do here beyond
    // letting the browser retry. Left deliberately empty, not a bug.
  };
}

async function loadAvailableApps() {
  const container = document.getElementById("available-apps");

  // Only shown in modify mode now, same gate as the remove/reorder
  // controls: "Modify" is the one single gateway into changing the
  // dashboard, adding included, not a separate always-visible section.
  if (!modifyMode) {
    container.innerHTML = "";
    container.style.display = "none";
    return;
  }

  const apps = await fetch("/available-apps").then((r) => r.json());

  container.innerHTML = "";
  if (apps.length === 0) {
    container.style.display = "none";
    return;
  }
  container.style.display = "";

  const title = document.createElement("div");
  title.className = "available-apps-title";
  title.textContent = "AVAILABLE TO ADD";
  container.appendChild(title);

  const list = document.createElement("div");
  list.className = "available-apps-list";
  for (const item of apps) {
    const row = document.createElement("div");
    row.className = "available-app-row";

    const name = document.createElement("span");
    name.textContent = item.app;
    row.appendChild(name);

    const addBtn = document.createElement("button");
    addBtn.textContent = "Add";
    addBtn.title = `Add ${item.app} to your launcher`;
    addBtn.onclick = () => addApp(item.app, addBtn);
    row.appendChild(addBtn);

    list.appendChild(row);
  }
  container.appendChild(list);
}

async function addApp(app, buttonEl) {
  buttonEl.disabled = true;
  buttonEl.textContent = "Adding...";
  try {
    const resp = await fetch("/provision-app", {
      method: "POST",
      body: JSON.stringify({ app }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      alert(`Could not add ${app}: ${err.error || resp.status}`);
      buttonEl.disabled = false;
      buttonEl.textContent = "Add";
      return;
    }
    // Refresh both, the app moves from "available" to the launcher grid.
    currentConfig = await fetch("/config.json").then((r) => r.json());
    setTemperatureUnit(currentConfig.temperature_unit);
    renderLauncher(currentConfig.launcher);
    await loadAvailableApps();
  } catch (e) {
    alert(`Could not add ${app}: ${e}`);
    buttonEl.disabled = false;
    buttonEl.textContent = "Add";
  }
}

function renderAddBookmark() {
  const container = document.getElementById("add-bookmark");

  // Same gate as available-apps: modify mode is the one entry point
  // into changing the dashboard. Unlike available-apps, this never
  // "runs out" and hides itself when empty, there's always a reason
  // someone might want to add one more bookmark.
  if (!modifyMode) {
    container.innerHTML = "";
    container.style.display = "none";
    return;
  }
  container.style.display = "";
  container.innerHTML = "";

  const title = document.createElement("div");
  title.className = "available-apps-title";
  title.textContent = "ADD A BOOKMARK";
  container.appendChild(title);

  const row = document.createElement("div");
  row.className = "add-bookmark-row";

  const titleInput = document.createElement("input");
  titleInput.type = "text";
  titleInput.placeholder = "Title";
  titleInput.className = "add-bookmark-title";
  titleInput.title = "The name shown on the bookmark's button";

  const urlInput = document.createElement("input");
  urlInput.type = "text";
  urlInput.placeholder = "https://";
  urlInput.className = "add-bookmark-url";
  urlInput.title = "The address the bookmark opens";

  const addBtn = document.createElement("button");
  addBtn.textContent = "Add";
  addBtn.title = "Add this bookmark to your launcher";
  addBtn.onclick = () => addBookmark(titleInput, urlInput, addBtn);

  row.appendChild(titleInput);
  row.appendChild(urlInput);
  row.appendChild(addBtn);
  container.appendChild(row);
}

async function addBookmark(titleInput, urlInput, buttonEl) {
  const title = titleInput.value.trim();
  const url = urlInput.value.trim();
  if (!title || !url) {
    alert("Both a title and a URL are needed.");
    return;
  }

  buttonEl.disabled = true;
  buttonEl.textContent = "Adding...";
  try {
    const resp = await fetch("/add-bookmark", {
      method: "POST",
      body: JSON.stringify({ title, url }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      alert(`Could not add bookmark: ${err.error || resp.status}`);
      buttonEl.disabled = false;
      buttonEl.textContent = "Add";
      return;
    }
    currentConfig = await resp.json();
    setTemperatureUnit(currentConfig.temperature_unit);
    renderLauncher(currentConfig.launcher);
    renderAddBookmark();
  } catch (e) {
    alert(`Could not add bookmark: ${e}`);
    buttonEl.disabled = false;
    buttonEl.textContent = "Add";
  }
}

async function init() {
  currentConfig = await fetch("/config.json").then((r) => r.json());
  setTemperatureUnit(currentConfig.temperature_unit);

  // Only matters in "system" mode. The stylesheet follows the OS by itself
  // (a media query), the charts hold colours they read earlier and need
  // reading again when the OS setting changes under an open tab.
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
    if (currentConfig.theme === "system") renderMeters(currentConfig.panels);
  });

  currentConfig.panels = normalizePanels(currentConfig.panels);
  currentConfig.layout = normalizeLayout(currentConfig.layout);
  applyLayout(currentConfig.layout);
  window.matchMedia(COLUMNS_FIT).addEventListener("change", () => renderLauncher(currentConfig.launcher));

  renderLauncher(currentConfig.launcher);
  renderMeters(currentConfig.panels);
  renderAvailablePanels();
  connectEvents();
  startWatchdog();
  window.addEventListener("resize", alignDials);
  loadAvailableApps();
  renderAddBookmark();
  showVersion();
  renderHostname();
  document.getElementById("launcher-modify-toggle").onclick = toggleModify;
  document.getElementById("logout-button").onclick = logOut;
}

init();
