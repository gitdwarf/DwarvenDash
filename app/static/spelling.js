// Spelling by the region of the browser's language, for the words that differ. loginpage does the same on the server
// (app/spelling.py) and the region lists are the same two.
//   colour / color: American only in the United States, the Philippines and Liberia.
//   authorised / authorized: American in those and in Canada too (the "ize" spelling).
const AMERICAN_REGIONS = ["US", "PH", "LR"];
const IZE_REGIONS = AMERICAN_REGIONS.concat(["CA"]);

function spell(british, american, ize = false, language = navigator.language) {
  try {
    const region = new Intl.Locale(language).region;
    return (ize ? IZE_REGIONS : AMERICAN_REGIONS).includes(region) ? american : british;
  } catch (e) {
    return british;
  }
}
