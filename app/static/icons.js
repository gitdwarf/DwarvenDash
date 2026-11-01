// DwarvenDash launcher icons.
//
// One job: the small picture next to a launcher link. It starts as a
// letter tile and is swapped for the real icon only once that has
// loaded, so a missing or slow icon never shows as a broken image.
// Only apps DwarvenDash provisioned get a real icon (served by
// /app-icon/<app>, which fetches it from the user's own instance).
// Bookmarks and other links keep the tile.

function iconTile(title) {
  const tile = document.createElement("span");
  tile.className = "link-icon link-icon-tile";
  // The letter is drawn from a data attribute so the link's text stays just its title.
  tile.dataset.letter = (title || "?").trim().charAt(0).toUpperCase() || "?";
  return tile;
}

function linkIcon(link) {
  const tile = iconTile(link.title);
  if (link.type === "app") {
    const img = document.createElement("img");
    img.className = "link-icon";
    img.alt = "";
    img.draggable = false;
    img.onload = () => tile.replaceWith(img);
    img.src = `/app-icon/${encodeURIComponent(link.title)}`;
  }
  return tile;
}
