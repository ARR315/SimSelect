// SIMSelect search: synonym groups, typo correction, ranking, "why it matched".
// Pure functions with no DOM access, so it can be tested in Node.
const STOPWORDS = new Set([
  "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "at", "with", "by",
  "my", "our", "i", "we", "is", "are", "can", "do", "does", "how", "what", "that",
  "want", "need", "use", "using", "teach", "teaching", "learn", "learning",
  "student", "students", "class", "scenario", "skill", "simulate", "equipment"
]);

// Groups of terms that mean roughly the same thing to faculty.
// Typing any term in a group also searches the others (shown as "related to").
// Nursing faculty should review and extend this list.
const SYNONYM_GROUPS = [
  ["cardiac arrest", "code blue", "cpr", "cardiopulmonary resuscitation", "resuscitation",
    "chest compressions", "bls", "basic life support", "defibrillator", "defibrillation",
    "aed", "crash cart"],
  ["airway", "airway emergency", "airway management", "intubation", "laryngoscope",
    "video laryngoscope", "glidescope", "ventilation", "ventilator", "difficult airway"],
  ["capnography", "etco2", "end tidal co2", "carbon dioxide"],
  ["birthing", "childbirth", "labor and delivery", "labour", "delivery", "obstetrics",
    "obstetric", "maternal", "maternity", "pregnancy", "pregnant", "postpartum", "mother"],
  ["leopold maneuvers", "fetal position", "abdominal palpation", "fundal height", "fetus", "fetal"],
  ["pelvis", "pelvic", "birth anatomy"],
  ["newborn", "neonatal", "neonate", "nicu", "infant", "baby"],
  ["pediatric", "paediatric", "peds", "child", "children", "kid", "infant", "adolescent", "young child"],
  ["iv", "intravenous", "peripheral iv", "venipuncture", "blood draw", "phlebotomy",
    "vascular access", "cannulation", "iv start"],
  ["central line", "cvc", "picc", "ij", "subclavian", "femoral", "central venous catheter"],
  ["arterial access", "arterial stick", "arterial line", "art line"],
  ["iv pump", "infusion pump", "alaris", "pca", "patient controlled analgesia", "pain pump",
    "feeding pump", "enteral feeding", "tube feeding"],
  ["medication", "meds", "drug", "medication safety", "medication management",
    "medication cart", "med cart", "pharmacology", "med administration"],
  ["foley", "urinary catheter", "catheterization", "catheter", "urinary", "genitourinary",
    "gu", "bladder"],
  ["ultrasound", "sonography", "sonogram", "probe", "pocus", "ultrasound guided"],
  ["trauma", "bleeding", "bleeding control", "hemorrhage", "stop the bleed", "tourniquet"],
  ["suture", "suturing", "stitches", "wound closure"],
  ["auscultation", "stethoscope", "heart sounds", "lung sounds", "breath sounds"],
  ["breast exam", "breast examination", "breast palpation", "mammacare", "breast"],
  ["otoscope", "otoscopy", "ear exam", "ear"],
  ["ophthalmoscope", "eye exam", "funduscopic", "eye"],
  ["surgery", "surgical", "operating room", "anesthesia", "anaesthesia", "gas machine"],
  ["telehealth", "telemedicine", "virtual visit", "remote care"],
  ["bed", "hospital bed", "stretcher", "gurney", "exam table"],
  ["epidural", "spinal", "regional anesthesia", "lumbar puncture", "nerve block", "caudal"],
  ["ng tube", "nasogastric", "nasogastric tube", "tracheostomy", "trach", "feeding tube"],
  ["manikin", "mannequin", "patient simulator", "high fidelity"],
  ["monitor", "vital signs", "patient monitor"]
];

const FIELD_WEIGHTS = { Name: 6, Keyword: 5, Capability: 4, Category: 2, Contents: 2, Description: 2 };

function words(value) {
  return String(value).toLowerCase().match(/[a-z0-9]+/g) ?? [];
}

// Light stemming so "pumps" matches "pump" and "tones" matches "tone".
function stem(word) {
  if (word.length > 4 && word.endsWith("ies")) return word.slice(0, -3) + "y";
  if (word.length > 3 && word.endsWith("s") &&
      !word.endsWith("ss") && !word.endsWith("us") && !word.endsWith("is")) {
    return word.slice(0, -1);
  }
  return word;
}

function tokens(value) {
  return words(value).map(stem);
}

function wordMatch(query, candidate) {
  if (query === candidate) return true;
  if (query.length >= 3 && candidate.startsWith(query)) return true;
  // "catheterization" should find "catheter", but "childbirth" must not find "child"
  return candidate.length >= 6 && query.startsWith(candidate);
}

function phraseIn(entryWords, phraseWords) {
  for (let start = 0; start + phraseWords.length <= entryWords.length; start++) {
    if (phraseWords.every((word, offset) => wordMatch(word, entryWords[start + offset]))) {
      return true;
    }
  }
  return false;
}

function editDistance(a, b) {
  let previous = Array.from({ length: b.length + 1 }, (_, index) => index);
  for (let i = 1; i <= a.length; i++) {
    const current = [i];
    for (let j = 1; j <= b.length; j++) {
      current[j] = Math.min(
        previous[j] + 1,
        current[j - 1] + 1,
        previous[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)
      );
    }
    previous = current;
  }
  return previous[b.length];
}

// phrase (stemmed, space-joined) -> list of synonym groups containing it
const phraseIndex = new Map();
let longestPhrase = 1;
for (const group of SYNONYM_GROUPS) {
  for (const phrase of group) {
    const key = tokens(phrase).join(" ");
    longestPhrase = Math.max(longestPhrase, key.split(" ").length);
    if (!phraseIndex.has(key)) phraseIndex.set(key, []);
    phraseIndex.get(key).push(group);
  }
}

let searchIndex = [];
let vocabulary = [];

function buildFields(item) {
  const fields = [];
  const add = (label, value) => {
    if (!value) return;
    const text = String(value);
    fields.push({ label, weight: FIELD_WEIGHTS[label], text, words: tokens(text) });
  };
  add("Name", item.name);
  for (const value of item.keywords ?? []) add("Keyword", value);
  for (const value of item.capabilities ?? []) add("Capability", value);
  add("Category", item.category);
  for (const value of item.contents ?? []) add("Contents", value);
  add("Description", item.description);
  return fields;
}

function buildSearchIndex(items) {
  searchIndex = items.map(item => ({ item, fields: buildFields(item) }));
  const vocab = new Set();
  for (const entry of searchIndex) {
    for (const field of entry.fields) field.words.forEach(word => vocab.add(word));
  }
  for (const key of phraseIndex.keys()) key.split(" ").forEach(word => vocab.add(word));
  vocabulary = [...vocab].filter(word => !STOPWORDS.has(word));
}

function knownWord(word) {
  return vocabulary.some(candidate => wordMatch(word, candidate));
}

function nearestWord(word) {
  const limit = word.length <= 7 ? 1 : 2;
  let best = null;
  let bestDistance = limit + 1;
  for (const candidate of vocabulary) {
    if (candidate.length < 4 || Math.abs(candidate.length - word.length) > limit) continue;
    const distance = editDistance(word, candidate);
    if (distance < bestDistance) {
      best = candidate;
      bestDistance = distance;
    }
  }
  return best;
}

function conceptForPhrase(key, typed) {
  const terms = new Map();
  for (const group of phraseIndex.get(key)) {
    for (const phrase of group) {
      const phraseKey = tokens(phrase).join(" ");
      if (!terms.has(phraseKey)) {
        terms.set(phraseKey, { words: phraseKey.split(" "), direct: phraseKey === key });
      }
    }
  }
  return { label: typed, terms: [...terms.values()] };
}

function parseQuery(text) {
  const corrections = [];
  const typedWords = words(text).map(word => {
    const stemmed = stem(word);
    if (STOPWORDS.has(word) || stemmed.length < 5 || knownWord(stemmed)) return word;
    const fix = nearestWord(stemmed);
    if (!fix) return word;
    corrections.push({ from: word, to: fix });
    return fix;
  });
  const stemmed = typedWords.map(stem);

  const concepts = [];
  let position = 0;
  while (position < stemmed.length) {
    let length = Math.min(longestPhrase, stemmed.length - position);
    while (length > 0 && !phraseIndex.has(stemmed.slice(position, position + length).join(" "))) {
      length--;
    }
    if (length > 0) {
      const key = stemmed.slice(position, position + length).join(" ");
      concepts.push(conceptForPhrase(key, typedWords.slice(position, position + length).join(" ")));
      position += length;
    } else {
      if (!STOPWORDS.has(typedWords[position])) {
        concepts.push({
          label: typedWords[position],
          terms: [{ words: [stemmed[position]], direct: true }]
        });
      }
      position++;
    }
  }
  return { concepts, corrections, corrected: typedWords.join(" ") };
}

function evaluate(fields, concepts) {
  let score = 0;
  const reasons = [];
  const hits = [];
  concepts.forEach((concept, index) => {
    let best = null;
    for (const field of fields) {
      for (const term of concept.terms) {
        // Category labels are broad, so only count the words the user actually typed.
        if (field.label === "Category" && !term.direct) continue;
        if (!phraseIn(field.words, term.words)) continue;
        const value = field.weight * (term.direct ? 1 : 0.7);
        if (!best || value > best.value) best = { value, field, term };
      }
    }
    if (!best) return;
    score += best.value;
    hits.push(index);
    const related = best.term.direct ? "" : ` (related to “${concept.label}”)`;
    reasons.push(`${best.field.label}: ${best.field.text}${related}`);
  });
  return { score, hits, reasons: [...new Set(reasons)] };
}

function runSearch(searchText) {
  const parsed = parseQuery(searchText);
  if (!searchText.trim()) {
    return { ...parsed, results: searchIndex.map(({ item }) => ({ item, reasons: [], hits: [], score: 0 })), unmatched: [], topicCount: 0 };
  }
  const results = searchIndex
    .map(({ item, fields }) => ({ item, ...evaluate(fields, parsed.concepts) }))
    .filter(result => result.hits.length > 0);

  const matchedConcepts = new Set(results.flatMap(result => result.hits));
  const unmatched = parsed.concepts
    .filter((_, index) => !matchedConcepts.has(index))
    .map(concept => concept.label);

  results.sort((a, b) =>
    b.hits.length - a.hits.length ||
    b.score - a.score ||
    a.item.name.localeCompare(b.item.name)
  );
  return { ...parsed, results, unmatched, topicCount: matchedConcepts.size };
}

export { buildSearchIndex, runSearch, SYNONYM_GROUPS };
