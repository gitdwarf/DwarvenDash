// DwarvenDash title bar: size the hostname to fill the gap.
//
// One job: make the hostname in the middle of the bar as large as fits
// between the brand on the left and the buttons on the right, while it
// stays centred on the bar. style.css places it; this only picks the size.

const HOST_MIN_PX = 11;
const HOST_MAX_PX = 40;
const HOST_MARGIN_PX = 16;

// Width the hostname may use: twice the smaller side gap (so it stays
// centred), or the whole bar when the title bar stacks on a phone.
function hostAvailableWidth(bar, host) {
  const rect = bar.getBoundingClientRect();
  if (getComputedStyle(host).gridColumnStart === "1") return rect.width;
  const centre = rect.left + rect.width / 2;
  const left = bar.querySelector(".brand-text").getBoundingClientRect().right;
  const right = bar.querySelector(".brand-actions").getBoundingClientRect().left;
  return 2 * Math.min(centre - left, right - centre) - 2 * HOST_MARGIN_PX;
}

function fitHostname() {
  const host = document.getElementById("brand-host");
  const bar = host && host.closest(".brand");
  if (!host || !host.textContent) return;
  host.style.fontSize = "20px";
  const natural = host.getBoundingClientRect().width;
  const avail = hostAvailableWidth(bar, host);
  if (!natural || avail <= 0) return;
  const size = Math.max(HOST_MIN_PX, Math.min(HOST_MAX_PX, (20 * avail) / natural));
  host.style.fontSize = `${size.toFixed(1)}px`;
}

// Refit whenever the bar or the buttons change width (window resize, Modify
// becoming Done, a font arriving).
const fitWatcher = new ResizeObserver(fitHostname);
for (const sel of [".brand", ".brand-id", ".brand-actions"]) {
  const node = document.querySelector(sel);
  if (node) fitWatcher.observe(node);
}
if (document.fonts && document.fonts.ready) document.fonts.ready.then(fitHostname);
