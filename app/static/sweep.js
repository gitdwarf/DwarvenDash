// DwarvenDash startup sweep: the dashboard waking up, an option like the hostname.
//
// One job: the choreography and the arithmetic, with no knowledge of how a panel is drawn.
// A panel with Colours on wakes in stages: blank (zero, no colour), the header data appears,
// the display comes alive in colour, the footer lights up, then the needles run from empty to
// full, back to empty, and up to the real reading. A panel without Colours skips the stages and
// just does the run. Panels go all at once ("together") or one after another ("in-turn").
// Pure functions (testable without a browser) and one frame loop.

const SWEEP_STAGE_MS = 250;
const SWEEP_UP_MS = 700;
const SWEEP_DOWN_MS = 700;
const SWEEP_SETTLE_MS = 500;
const SWEEP_RUN_MS = SWEEP_UP_MS + SWEEP_DOWN_MS + SWEEP_SETTLE_MS;
const SWEEP_VIEWS = ["strip", "gauge", "ring", "steps", "flip", "dots", "bars", "number"];
const SWEEP_ORDERS = ["together", "in-turn"];
// Readings to wait for every panel to have data before starting anyway.
const SWEEP_WAIT_READINGS = 5;

// The timetable of one panel, in milliseconds from its start. parts is how many series it shows, run how long each
// part's run is (the dot matrix has a sequence of its own, see dots.js).
// In turn, each part (a needle, a bar, a line, a number) makes its run after the one before it,
// whether the parts share one display (merged) or each has its own (separate).
function sweepPlan(withColour, parts = 1, order = "together", run = SWEEP_RUN_MS) {
  const stage = withColour ? SWEEP_STAGE_MS : 0;
  const plan = { headerAt: stage, colourAt: 2 * stage, footerAt: 3 * stage, rampAt: 4 * stage };
  plan.partGap = order === "in-turn" ? run : 0;
  plan.total = plan.rampAt + run + (Math.max(parts, 1) - 1) * plan.partGap;
  return plan;
}

// What has appeared by now.
function sweepStage(elapsed, plan) {
  return { header: elapsed >= plan.headerAt, colour: elapsed >= plan.colourAt, footer: elapsed >= plan.footerAt };
}

function easeInOut(t) {
  return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
}

// Where a value is, elapsed milliseconds in: nothing until its run starts, then 0 to max, back to 0, then to value.
// plan only needs rampAt here, the moment this value's own run begins.
function sweepValue(elapsed, value, max, plan) {
  const t = elapsed - plan.rampAt;
  if (t < 0) return 0;
  if (t >= SWEEP_RUN_MS) return value;
  if (t < SWEEP_UP_MS) return max * easeInOut(t / SWEEP_UP_MS);
  if (t < SWEEP_UP_MS + SWEEP_DOWN_MS) return max * (1 - easeInOut((t - SWEEP_UP_MS) / SWEEP_DOWN_MS));
  return value * easeInOut((t - SWEEP_UP_MS - SWEEP_DOWN_MS) / SWEEP_SETTLE_MS);
}

// "57.8%" at a ratio of 0.5 reads "28.9%". Every number in the text moves together and keeps its decimals.
function scaleNumbers(text, ratio) {
  if (typeof text !== "string") return text;
  return text.replace(/\d+(\.\d+)?/g, (m) => {
    const decimals = m.includes(".") ? m.split(".")[1].length : 0;
    return (parseFloat(m) * ratio).toFixed(decimals);
  });
}

// The same series list, caught part way through the sweep. A reading of zero has nothing to scale, so its text stays.
function sweepSeries(list, elapsed, plan) {
  return list.map((s, i) => {
    const value = sweepValue(elapsed, s.value, s.max, { rampAt: plan.rampAt + i * plan.partGap });
    const ratio = s.value > 0 ? value / s.value : null;
    const say = (t) => (ratio === null ? t : scaleNumbers(t, ratio));
    return {
      ...s, value, text: say(s.text),
      detail: s.detail && { ...s.detail, text: say(s.detail.text), big: say(s.detail.big) },
    };
  });
}

// Views with a sequence of their own: it is not a value running up and down, so the readings are not scaled, and the
// run is as long as the sequence.
const SWEEP_OWN_RUN = ["dots"];
const sweepHasOwnRun = (view) => SWEEP_OWN_RUN.includes(view);
const sweepRunMs = (cfg, graded) => (sweepHasOwnRun(cfg.view) ? dotsSweepMs(styleOf(cfg), graded) : SWEEP_RUN_MS);

// How far into its own run a part is: negative before it starts. Part i starts one gap after the part before it.
function sweepLocal(elapsed, plan, part = 0) {
  return elapsed - plan.rampAt - part * plan.partGap;
}

// When each panel starts: all at 0, or each as the one before finishes.
function sweepOffsets(plans, order) {
  let next = 0;
  return plans.map((p) => {
    const start = order === "in-turn" ? next : 0;
    next += p.total;
    return start;
  });
}

// The app status dots have a short plan of their own.
// off, up (green, or U), down (red, or D), off, then the real state.
const SWEEP_DOT_STEPS = ["dark", "lit", "down", "dark"];
const SWEEP_DOT_STEP_MS = 300;
const SWEEP_DOT_PLAN = { total: SWEEP_DOT_STEPS.length * SWEEP_DOT_STEP_MS };

function sweepDots(elapsed) {
  return SWEEP_DOT_STEPS[Math.min(Math.floor(elapsed / SWEEP_DOT_STEP_MS), SWEEP_DOT_STEPS.length - 1)];
}

// How far across a strip chart the sweep's line has drawn, 0..1; null while the panel is still waking.
function sweepTrailAt(elapsed, plan) {
  const t = elapsed - plan.rampAt;
  return t < 0 ? null : Math.min(t / (plan.total - plan.rampAt), 1);
}

// Runs the plans. draw(i, elapsedMs) on every frame of panel i, finish(i) once when it is over, done() at the end.
// A panel waiting its turn is drawn at time zero: blank, as a dash that has not been switched on.
// Returns stop(), which ends every panel at once, on its real reading.
function runSweep(plans, order, draw, finish, done) {
  const offsets = sweepOffsets(plans, order);
  const over = plans.map(() => false);
  const start = performance.now();
  let stopped = false;
  const end = (i) => { over[i] = true; finish(i); };
  const frame = (now) => {
    if (stopped) return;
    plans.forEach((plan, i) => {
      if (over[i]) return;
      const local = now - start - offsets[i];
      if (local >= plan.total) end(i); else draw(i, Math.max(local, 0));
    });
    if (over.every(Boolean)) done(); else requestAnimationFrame(frame);
  };
  frame(start);
  return () => {
    if (stopped) return;
    stopped = true;
    plans.forEach((p, i) => { if (!over[i]) end(i); });
    done();
  };
}

// People who have asked their system for less motion do not get one, whatever the option says.
function sweepAllowed() {
  return !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}
