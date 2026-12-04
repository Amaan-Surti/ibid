/**
 * Locate quotes inside a source text so they can be highlighted in place.
 *
 * Matching mirrors the backend's verification (agents/extraction.py
 * quote_in_text): case-insensitive, whitespace collapsed, typographic quotes
 * and dashes folded. We normalise the text while keeping a map from each
 * normalised character back to its original index, so a match can be drawn
 * over the original, unmodified text.
 */

const FOLD = { '“': '"', '”': '"', '‘': "'", '’': "'", '–': '-', '—': '-', ' ': ' ' };

function normalise(text) {
  let out = '';
  const map = [];
  let lastSpace = true;
  for (let i = 0; i < text.length; i++) {
    let ch = FOLD[text[i]] ?? text[i];
    if (/\s/.test(ch)) {
      if (lastSpace) continue;
      ch = ' ';
      lastSpace = true;
    } else {
      lastSpace = false;
    }
    out += ch.toLowerCase();
    map.push(i);
  }
  return { out, map };
}

function cleanQuote(q) {
  return normalise(q).out.trim().replace(/^[\s."']+|[\s."']+$/g, '');
}

/** Returns [{start, end, kind}] in original-text indices, sorted, non-overlapping. */
export function findRanges(text, quotes) {
  if (!text) return [];
  const { out, map } = normalise(text);
  const ranges = [];
  for (const { text: quote, kind } of quotes) {
    const q = cleanQuote(quote || '');
    if (q.length < 15) continue;
    const at = out.indexOf(q);
    if (at === -1) continue;
    ranges.push({ start: map[at], end: map[at + q.length - 1] + 1, kind });
  }
  ranges.sort((a, b) => a.start - b.start);
  return ranges.filter((r, i) => i === 0 || r.start >= ranges[i - 1].end);
}

/** Split text into [{text, kind|null}] segments for rendering. */
export function segments(text, quotes) {
  const ranges = findRanges(text, quotes);
  const parts = [];
  let pos = 0;
  for (const r of ranges) {
    if (r.start > pos) parts.push({ text: text.slice(pos, r.start), kind: null });
    parts.push({ text: text.slice(r.start, r.end), kind: r.kind });
    pos = r.end;
  }
  if (pos < text.length) parts.push({ text: text.slice(pos), kind: null });
  return parts;
}
