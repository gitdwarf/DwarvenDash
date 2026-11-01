// DwarvenDash app status dots.
//
// One job: the small up/down dot at the end of a launcher button for an
// app DwarvenDash provisioned. Optional, switched on in Modify mode. The
// server says which of the user's instances are listening (it rides on
// the same live stream as the stats), this file only shows it.
//
// A dot is a coloured lamp, or with the letters option a U (up) or a D (down)
// for anyone who cannot tell red from green. The startup sweep (and a tap on
// a dot) can hold a dot "dark", "lit" (up) or "down" for a moment: dot._hold
// is that, or unset for the real state.

let statusLetters = false;
let lastStatus = null;

function statusDot(link) {
  const dot = document.createElement("span");
  dot.className = "status-dot";
  dot.dataset.app = link.title;
  dot.title = "checking";
  return dot;
}

// The lamp sits in a cell of its own after the app's button, so in a list the lamps line up down
// the right-hand side, and the lamp can be tapped without opening the app.
function statusCell(link) {
  const cell = document.createElement("button");
  cell.type = "button";
  cell.className = "status-cell";
  cell.title = `${link.title}: tap to check again`;
  cell.appendChild(statusDot(link));
  return cell;
}

function setStatusLetters(on) {
  statusLetters = on === true;
  applyStatus(lastStatus);
}

// mode: "dark", "lit", "down" or null (the real state). dot: one dot, or every dot when left out.
function holdStatus(mode, dot) {
  for (const d of dot ? [dot] : document.querySelectorAll(".status-dot")) d._hold = mode || null;
  applyStatus(lastStatus);
}

function paintDot(dot, statusMap) {
  const known = statusMap && dot.dataset.app in statusMap;
  const up = known && statusMap[dot.dataset.app] === true;
  const down = known && statusMap[dot.dataset.app] === false;
  const lit = dot._hold ? dot._hold === "lit" : up;
  const shownDown = dot._hold ? dot._hold === "down" : down;
  dot.classList.toggle("letter", statusLetters);
  dot.classList.toggle("up", lit);
  dot.classList.toggle("down", shownDown);
  dot.textContent = statusLetters ? (lit ? "U" : shownDown ? "D" : "") : "";
  const word = dot._hold ? "checking" : !known ? "status unknown" : up ? "running" : "not running";
  dot.title = word;
  if (dot.parentNode && dot.parentNode.classList.contains("status-cell")) dot.parentNode.title = `${dot.dataset.app}: ${word}, tap to check again`;
}

// statusMap: { app: true | false }. An app with no entry stays "unknown".
function applyStatus(statusMap) {
  lastStatus = statusMap;
  for (const dot of document.querySelectorAll(".status-dot")) paintDot(dot, statusMap);
}
