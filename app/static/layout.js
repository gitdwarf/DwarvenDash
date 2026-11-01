// DwarvenDash layout: where the three sections sit and how link lists read.
//
// One job: keep the saved layout valid and put it on the page. The sections
// are panels (stats), apps and bookmarks. A saved layout is
//   { mode, order, apps, bookmarks }
// mode:      "stack" (one under another) or "columns" (side by side, in order)
// order:     the three section names, first to last
// apps, bookmarks: "flow" (buttons wrap) or "list" (one below the other)
// Anything missing or invalid falls back to the defaults, so an old config
// without a layout looks exactly as it always did.

const SECTIONS = ["panels", "apps", "bookmarks"];
const SECTION_LABELS = { panels: "Panels", apps: "Apps", bookmarks: "Bookmarks" };
const LAYOUT_MODES = ["stack", "columns"];
const MODE_LABELS = { stack: "Stacked", columns: "Columns" };
const LIST_STYLES = ["flow", "list"];
const LIST_LABELS = { flow: "Flow", list: "List" };
const MODE_TITLES = { stack: "Sections one under the other", columns: "Sections side by side when the window is wide enough" };
const LIST_TITLES = { flow: "items run across and wrap", list: "one item to a line" };

// Below this window width, columns fall back to a stack (style.css has the
// matching max-width media query, a test checks the two agree).
const COLUMNS_MIN_WIDTH = 900;
const COLUMNS_FIT = `(min-width: ${COLUMNS_MIN_WIDTH + 1}px)`;

// True when the sections really are side by side right now.
function sectionsSideBySide(layout) {
  return layout.mode === "columns" && window.matchMedia(COLUMNS_FIT).matches;
}

function normalizeLayout(raw) {
  const given = raw && typeof raw === "object" ? raw : {};
  const order = [];
  if (Array.isArray(given.order)) {
    for (const name of given.order) {
      if (SECTIONS.includes(name) && !order.includes(name)) order.push(name);
    }
  }
  for (const name of SECTIONS) {
    if (!order.includes(name)) order.push(name);
  }
  return {
    mode: LAYOUT_MODES.includes(given.mode) ? given.mode : "stack",
    order,
    apps: LIST_STYLES.includes(given.apps) ? given.apps : "flow",
    bookmarks: LIST_STYLES.includes(given.bookmarks) ? given.bookmarks : "flow",
  };
}

// Swap a section with its neighbour (delta -1 earlier, +1 later). Pure.
function moveSection(layout, name, delta) {
  const order = layout.order.slice();
  const from = order.indexOf(name);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= order.length) return layout;
  [order[from], order[to]] = [order[to], order[from]];
  return { ...layout, order };
}

function applyLayout(raw) {
  const layout = normalizeLayout(raw);
  document.getElementById("dash").dataset.mode = layout.mode;
  layout.order.forEach((name, index) => {
    const section = document.getElementById(`sec-${name}`);
    section.style.order = index;
    if (name !== "panels") section.dataset.list = layout[name];
  });
}
