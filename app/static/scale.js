// The colours that mean "how full": the Colours scale, the Ring's LED and the flip board's flaps and the dot matrix. One job, and
// one place: every one of them is worked out from the theme's own `up` (healthy, the quiet end) and `down` (not
// healthy, the loud end) colours, so a theme's green and red set them all. Nothing here knows about panels.

const rootStyle = getComputedStyle(document.documentElement);

// [r, g, b] (0 to 255) of #rgb, #rrggbb or #rrggbbaa, or null.
function parseHex(text) {
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.exec((text || "").trim());
  if (!m) return null;
  const h = m[1].length === 3 ? [...m[1]].map((c) => c + c).join("") : m[1];
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}

function rgbToHsl([r, g, b]) {
  r /= 255; g /= 255; b /= 255;
  const hi = Math.max(r, g, b), lo = Math.min(r, g, b), l = (hi + lo) / 2, d = hi - lo;
  if (d === 0) return [0, 0, l * 100];
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = hi === r ? ((g - b) / d) % 6 : hi === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [(h * 60 + 360) % 360, s * 100, l * 100];
}

function hslToRgb([h, s, l]) {
  s /= 100; l /= 100;
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2;
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return [r, g, b].map((v) => Math.round((v + m) * 255));
}

const mixRgb = (a, b, t) => a.map((v, i) => Math.round(v + (b[i] - v) * t));
const rgbText = (c) => `rgb(${c[0]}, ${c[1]}, ${c[2]})`;
const luminance = ([r, g, b]) => 0.299 * r + 0.587 * g + 0.114 * b;

// The theme's colour of that name as [r, g, b], or the fallback when the page has no theme yet.
function themeRgb(name, fallback) {
  return parseHex(rootStyle.getPropertyValue(name)) || parseHex(fallback);
}

// How full a thing is (0..1) as a colour: the `up` colour until half, then a steady slide through the hues between
// up and down (green, amber, red for the usual pair) to the `down` colour by 90%. The hue takes the short way round
// the wheel, so a green of 106 degrees and a red of 349 pass through yellow, not through blue and purple.
function gradeHsl(f) {
  const t = Math.min(Math.max((f - 0.5) / 0.4, 0), 1);
  const up = rgbToHsl(themeRgb("--ok", "#6fbf6f")), down = rgbToHsl(themeRgb("--bad", "#d1605f"));
  let turn = down[0] - up[0];
  if (turn > 180) turn -= 360;
  if (turn < -180) turn += 360;
  return [(up[0] + turn * t + 360) % 360, up[1] + (down[1] - up[1]) * t, up[2] + (down[2] - up[2]) * t];
}

function gradeColor(f) {
  const [h, s, l] = gradeHsl(f);
  return `hsl(${Math.round(h)}, ${Math.round(s)}%, ${Math.round(l)}%)`;
}

// Where the three bands of the Ring's LED and the flaps sit on the scale: quiet, climbing, high.
const BANDS = [0, 0.7, 1];
const bandOf = (f) => (f < 0.6 ? 0 : f < 0.8 ? 1 : 2);

// The Ring's LED readout: three flat colours, no blends, the scale at the middle of each band.
function ledColor(f) {
  return gradeColor(BANDS[bandOf(f)]);
}

// The flip board's flaps and the dot matrix's paper and overlay are printed cards, so their faces are the printer's process inks (cyan, yellow,
// magenta; never RGB) for the same three bands, each taken a third of the way towards the theme's own colour for
// that band, with ink on them that is the darker of the theme's page and text colours.
const PROCESS_INKS = [[0, 174, 239], [255, 242, 0], [236, 0, 140]];
const FLAP_TINT = 0.35;

function flapFace(f) {
  const band = bandOf(f);
  return rgbText(mixRgb(PROCESS_INKS[band], hslToRgb(gradeHsl(BANDS[band])), FLAP_TINT));
}

function flapInk() {
  const page = themeRgb("--bg", "#14110e"), text = themeRgb("--text", "#14110e");
  return rgbText(luminance(page) < luminance(text) ? page : text);
}
