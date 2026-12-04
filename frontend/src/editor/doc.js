// Helpers for the manuscript document (TipTap/ProseMirror JSON).

export const SECTIONS = [
  { key: 'abstract', label: 'Abstract', hint: 'Summarise the question, methods, main results and conclusion.' },
  { key: 'introduction', label: 'Introduction', hint: 'Why the question matters and what is already known. Ibid can draft this from your library.', ai: true },
  { key: 'literature_review', label: 'Literature review', hint: 'What prior studies found and where they disagree. Ibid can draft this from your library.', ai: true },
  { key: 'methods', label: 'Methods', hint: 'Your design, participants or data, procedure and analysis. Your own work: Ibid can polish it but will not write it.' },
  { key: 'results', label: 'Results', hint: 'What you found. Your own work: Ibid can polish it but will not write it.' },
  { key: 'discussion', label: 'Discussion', hint: 'How your results compare with prior studies. Ibid can draft this once your Results are written.', ai: true },
  { key: 'conclusion', label: 'Conclusion', hint: 'The answer to your question and what should happen next.' },
];

const text = (t, marks) => (t ? [{ type: 'text', text: t, ...(marks ? { marks } : {}) }] : []);

export function template(title) {
  const content = [{ type: 'heading', attrs: { level: 1 }, content: text(title || 'Untitled manuscript') }];
  for (const s of SECTIONS) {
    content.push({ type: 'heading', attrs: { level: 2 }, content: text(s.label) });
    content.push({ type: 'paragraph' });
  }
  return { type: 'doc', content };
}

/** The section a position falls under: the nearest level-2 heading above it. */
export function sectionAt(doc, pos) {
  let label = null;
  doc.nodesBetween(0, Math.max(0, Math.min(pos, doc.content.size)), (node) => {
    if (node.type.name === 'heading' && node.attrs.level === 2) label = node.textContent;
    return node.type.name === 'doc';
  });
  return SECTIONS.find((s) => s.label.toLowerCase() === (label || '').trim().toLowerCase()) || null;
}

/** Text of one section (e.g. the author's Results), for drafting the Discussion. */
export function sectionText(doc, label) {
  let inside = false;
  const parts = [];
  doc.forEach((node) => {
    if (node.type.name === 'heading' && node.attrs.level <= 2) {
      inside = node.textContent.trim().toLowerCase() === label.toLowerCase();
      return;
    }
    if (inside) parts.push(node.textContent);
  });
  return parts.join('\n').trim();
}

/** Where to insert new content for a section: the end of that section (before
 *  the next heading of the same or a higher level), or the end of the doc. */
export function sectionEnd(doc, label) {
  const tops = [];
  doc.forEach((node, offset) => tops.push({ node, offset }));
  const i = tops.findIndex(({ node }) => node.type.name === 'heading' && node.attrs.level <= 2
    && node.textContent.trim().toLowerCase() === label.toLowerCase());
  if (i < 0) return { pos: doc.content.size, exists: false };
  const next = tops.slice(i + 1).find(({ node }) => node.type.name === 'heading' && node.attrs.level <= 2);
  return { pos: next ? next.offset : doc.content.size, exists: true };
}

/** Writer output (paragraphs of verified sentences) → editor nodes, with each
 *  sentence wrapped in a claim mark and its citation placed before the full stop. */
export function writerParagraphs(paras, { subheadings = false } = {}) {
  const out = [];
  for (const p of paras) {
    if (subheadings && p.heading) out.push({ type: 'heading', attrs: { level: 3 }, content: text(p.heading) });
    const content = [];
    for (const s of p.sentences || []) {
      if (s.status === 'removed' || s.status === 'unsupported') continue;
      const m = s.text.trim().match(/^([\s\S]*?)([.!?]+)$/);
      const body = m ? m[1] : s.text.trim();
      const punct = m ? m[2] : '.';
      const mark = [{ type: 'claim', attrs: { id: s.id || Math.random().toString(36).slice(2, 10), status: s.status,
        kind: s.kind, note: s.note || '', evidence: (s.evidence || []).filter((e) => e.verified) } }];
      if (content.length) content.push({ type: 'text', text: ' ' });
      content.push(...text(body, mark));
      if (s.citations?.length) {
        content.push({ type: 'text', text: ' ', marks: mark });
        content.push({ type: 'citation', attrs: { ids: s.citations } });
      }
      content.push(...text(punct, mark));
    }
    if (content.length) out.push({ type: 'paragraph', content });
  }
  return out;
}

const SPLIT = /(?<=[.!?])\s+(?=[A-Z0-9("“[])/;

/** The sentences of a paragraph node with their document positions and the
 *  paper ids cited inside each. */
export function sentencesOf(node, pos) {
  // Flatten the paragraph: text characters, and citations as single positions.
  const chars = [];
  node.forEach((child, offset) => {
    const at = pos + 1 + offset;
    if (child.isText) {
      for (let i = 0; i < child.text.length; i++) chars.push({ ch: child.text[i], at: at + i });
    } else if (child.type.name === 'citation') {
      chars.push({ ch: '\u0000', at, ids: child.attrs.ids || [] });
    }
  });
  const flat = chars.map((c) => c.ch).join('');
  const out = [];
  let start = 0;
  const pieces = flat.split(SPLIT);
  for (const piece of pieces) {
    const idx = flat.indexOf(piece, start);
    const slice = chars.slice(idx, idx + piece.length);
    start = idx + piece.length;
    const citations = [...new Set(slice.flatMap((c) => c.ids || []))];
    const textOnly = piece.replace(/\u0000/g, '').replace(/\s+/g, ' ').trim();
    if (textOnly.length < 3 || !slice.length) continue;
    out.push({ from: slice[0].at, to: slice[slice.length - 1].at + 1, text: textOnly, citations });
  }
  return out;
}

/** Selected content as plain text with citations written as [@Key] tokens (for polishing). */
export function sliceToTokens(state) {
  const { from, to } = state.selection;
  let out = '';
  state.doc.nodesBetween(from, to, (node, pos) => {
    if (node.isText) {
      const s = Math.max(from, pos) - pos;
      const e = Math.min(to, pos + node.nodeSize) - pos;
      out += node.text.slice(s, e);
    } else if (node.type.name === 'citation') {
      out += (node.attrs.ids || []).map((i) => `[@${i}]`).join('');
    } else if (node.isBlock && out && pos > from) {
      out += '\n\n';
    }
  });
  return out.trim();
}

/** Text with [@Key] tokens → inline editor content. */
export function tokensToContent(str) {
  const content = [];
  let last = 0;
  const re = /((?:\[@[A-Za-z0-9_:-]+\])+)/g;
  let m;
  while ((m = re.exec(str))) {
    if (m.index > last) content.push({ type: 'text', text: str.slice(last, m.index) });
    content.push({ type: 'citation', attrs: { ids: [...m[1].matchAll(/\[@([A-Za-z0-9_:-]+)\]/g)].map((x) => x[1]) } });
    last = m.index + m[1].length;
  }
  if (last < str.length) content.push({ type: 'text', text: str.slice(last) });
  return content.filter((c) => c.type !== 'text' || c.text);
}

/** Every citation in document order (for IEEE numbering and the reference list). */
export function citationOrder(doc) {
  const order = [];
  doc.descendants((node) => {
    if (node.type.name === 'citation') for (const id of node.attrs.ids || []) if (!order.includes(id)) order.push(id);
  });
  return order;
}

/** Claim counts for the status line. */
export function claimTally(doc) {
  const seen = new Map();
  doc.descendants((node) => {
    if (!node.isText) return;
    for (const m of node.marks) if (m.type.name === 'claim') seen.set(m.attrs.id, m.attrs.status);
  });
  const t = {};
  for (const s of seen.values()) t[s] = (t[s] || 0) + 1;
  return t;
}
