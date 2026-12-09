// SIMSelect public page: search -> results -> equipment details.
// Each screen has its own address (#/results?q=..., #/item/SIM-010), so the
// browser Back button, refresh, and shared links all work.
import { buildSearchIndex, runSearch } from "./search.js";

const byId = id => document.getElementById(id);
const settings = document.body.dataset;
const staticBase = settings.staticBase || "/static/";
const contactEmail = /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(settings.contactEmail ?? "")
  ? settings.contactEmail
  : "";

const views = {
  search: byId("search-view"),
  results: byId("results-view"),
  details: byId("details-view")
};
const query = byId("query");
const cards = byId("cards");

let inventory = [];
let loaded = false;
let currentQuery = "";
let moveFocus = false;      // stay quiet on first load, move focus on later navigation
let lastItemId = null;      // item we just left, so Back can restore focus and scroll
let resultsScroll = 0;

function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function showView(name, focusTarget, title) {
  for (const [key, view] of Object.entries(views)) view.hidden = key !== name;
  document.title = title ? `${title} | SIMSelect` : "SIMSelect | Simulation Equipment Finder";
  if (moveFocus && focusTarget) focusTarget.focus();
  if (moveFocus) window.scrollTo(0, 0);
}

// ---------------------------------------------------------------- addresses

const resultsHash = q => `#/results?q=${encodeURIComponent(q)}`;
const itemHash = (id, q) =>
  `#/item/${encodeURIComponent(id)}${q === null ? "" : `?q=${encodeURIComponent(q)}`}`;

function safeDecode(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

function parseHash() {
  const raw = location.hash.replace(/^#\/?/, "");
  const cut = raw.indexOf("?");
  const path = cut === -1 ? raw : raw.slice(0, cut);
  const params = new URLSearchParams(cut === -1 ? "" : raw.slice(cut + 1));
  return { path, q: params.has("q") ? params.get("q") : null };
}

// ------------------------------------------------------------------- pieces

function photoBox(item, photo) {
  const fallback = "Equipment photo unavailable";
  const box = element("div", fallback);
  box.className = "photo";

  if (typeof photo?.src === "string" && /^(?:\.\/)?images\//.test(photo.src)) {
    const image = element("img");
    image.alt = photo.alt || item.name;
    image.loading = "lazy";
    image.addEventListener("error", () => {
      box.textContent = fallback;
    });
    box.replaceChildren(image);
    image.src = staticBase + photo.src.replace(/^\.\//, "");
  }
  return box;
}

function addSection(parent, title, entries, fallback, makeContent) {
  const section = element("section");
  section.append(element("h2", title));

  if (entries.length === 0) {
    section.append(element("p", fallback));
  } else {
    const list = element("ul");
    for (const entry of entries) {
      const row = element("li");
      row.append(makeContent(entry));
      list.append(row);
    }
    section.append(list);
  }
  parent.append(section);
}

function resourceLink(resource) {
  const link = element("a", resource.title || "Open resource");
  link.href = resource.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.append(" (opens in a new tab)");
  return link;
}

// ------------------------------------------------------------------ screens

function renderSearch(message = "") {
  lastItemId = null;
  query.value = currentQuery;
  byId("load-status").textContent = message;
  showView("search", query);
}

function renderNoResults(text) {
  const panel = byId("no-results");
  panel.replaceChildren();
  if (!text) {
    panel.hidden = true;
    return;
  }

  panel.append(element("strong", "Nothing matched. A few things to try:"));
  const tips = element("ul");
  for (const tip of [
    "A related word, such as “newborn” instead of “infant”.",
    "Fewer words, or just the skill or equipment type (for example “airway” or “IV”).",
    "Browsing everything, then using your browser's find (Ctrl+F or ⌘F)."
  ]) {
    tips.append(element("li", tip));
  }
  panel.append(tips);

  const actions = element("div");
  actions.className = "actions";
  const all = element("a", "Show all equipment");
  all.className = "button secondary";
  all.href = resultsHash("");
  actions.append(all);

  if (contactEmail) {
    const subject = encodeURIComponent("SIMSelect: can't find equipment");
    const message = encodeURIComponent(`I searched SIMSelect for “${text}” and couldn't find what I need.`);
    const mail = element("a", "Email the simulation team");
    mail.className = "button secondary";
    mail.href = `mailto:${contactEmail}?subject=${subject}&body=${message}`;
    actions.append(mail);
  }
  panel.append(actions);
  panel.hidden = false;
}

function renderResults(q) {
  currentQuery = q;
  const text = q.trim();
  const search = runSearch(text);
  const { results, corrections, unmatched, topicCount } = search;
  const count = results.length;

  const countText = `${count} ${count === 1 ? "match" : "matches"}`;
  let summary;
  if (!count) {
    summary = "No equipment found.";
  } else if (!text) {
    summary = `Showing all ${count} items.`;
  } else if (corrections.length) {
    summary = `${countText} for “${search.corrected}” (you searched for “${text}”).`;
  } else {
    summary = `${countText} for “${text}”.`;
  }
  if (count && unmatched.length) {
    summary += ` Nothing matched: ${unmatched.map(label => `“${label}”`).join(", ")}.`;
  }
  byId("result-count").textContent = summary;
  renderNoResults(count ? "" : text);

  cards.replaceChildren();
  for (const result of results) {
    const { item, reasons, hits } = result;
    const row = element("li");
    const card = element("article");
    card.className = "card";

    const info = element("div");
    info.append(element("h2", item.name));
    if (item.category) info.append(element("p", item.category));

    if (reasons.length) {
      const reason = element("div");
      reason.className = "reasons";
      reason.append(element("strong", "Why it matched"));
      const list = element("ul");
      for (const line of reasons.slice(0, 3)) list.append(element("li", line));
      reason.append(list);
      if (topicCount > 1) {
        reason.append(element("p", `Matches ${hits.length} of ${topicCount} search topics`));
      }
      info.append(reason);
    }

    const link = element("a", "View details");
    link.className = "button";
    link.href = itemHash(item.id, q);
    link.dataset.itemId = item.id;
    link.setAttribute("aria-label", `View details for ${item.name}`);
    info.append(link);

    card.append(photoBox(item, item.photos?.[0]), info);
    row.append(card);
    cards.append(row);
  }

  const heading = byId("results-heading");
  showView("results", heading, text ? `Results for ${text}` : "All equipment");

  if (lastItemId) {
    const link = cards.querySelector(`a[data-item-id="${CSS.escape(lastItemId)}"]`);
    lastItemId = null;
    if (link) {
      link.focus({ preventScroll: true });
      window.scrollTo(0, resultsScroll);
    }
  }
}

function renderDetails(id, q) {
  const item = inventory.find(candidate => candidate.id === id);
  if (!item) {
    currentQuery = q ?? "";
    renderSearch("That equipment item could not be found. It may have been retired.");
    return;
  }
  if (q !== null) currentQuery = q;

  const back = byId("back");
  back.href = q === null ? "#/" : resultsHash(q);
  back.textContent = q === null ? "← Back to search" : "← Back to results";

  byId("item-heading").textContent = item.name;
  byId("item-description").textContent = item.description || item.category || "";

  const photos = item.photos?.length ? item.photos : [null];
  byId("item-photo").replaceChildren(...photos.map(photo => photoBox(item, photo)));

  const fields = byId("item-fields");
  fields.replaceChildren();

  const resources = (item.resources ?? []).filter(resource =>
    typeof resource?.url === "string" && /^https?:\/\//i.test(resource.url)
  );

  addSection(fields, "Capabilities", item.capabilities ?? [], "No capabilities listed.", String);
  if (item.contents?.length) addSection(fields, "Contents", item.contents, "", String);
  addSection(fields, "Manuals and how-to videos", resources, "No links yet.", resourceLink);

  const quantity = item.quantity == null
    ? "Not listed yet"
    : [item.quantity, item.unit].filter(value => value != null && value !== "").join(" ");
  const metadata = element("dl");
  metadata.append(
    element("dt", "Storage location"),
    element("dd", item.location || "Not listed yet"),
    element("dt", "Quantity on hand"),
    element("dd", quantity)
  );
  fields.append(metadata);

  showView("details", byId("item-heading"), item.name);
}

function route() {
  if (!loaded) return;
  const { path, q } = parseHash();
  if (path === "results") renderResults(q ?? "");
  else if (path.startsWith("item/")) renderDetails(safeDecode(path.slice(5)), q);
  else renderSearch();
  moveFocus = true;
}

// ------------------------------------------------------------------- events

byId("search-form").addEventListener("submit", event => {
  event.preventDefault();
  const text = query.value.trim();
  lastItemId = null;

  const now = parseHash();
  if (now.path === "results" && now.q === text) route();  // same address: no hashchange fires
  else location.hash = resultsHash(text);
});

cards.addEventListener("click", event => {
  const link = event.target.closest("a[data-item-id]");
  if (link) {
    lastItemId = link.dataset.itemId;
    resultsScroll = window.scrollY;
  }
});

window.addEventListener("hashchange", route);

try {
  const response = await fetch(settings.apiEquipment);
  if (!response.ok) throw new Error("Inventory request failed");
  inventory = await response.json();
  buildSearchIndex(inventory);
  loaded = true;
  byId("find").disabled = false;
  byId("load-status").textContent = "";
  route();
} catch {
  byId("load-status").textContent =
    "Could not load the equipment list. Please refresh the page, or try again in a few minutes.";
}
