import { Extension, Mark, Node, mergeAttributes } from '@tiptap/core';
import { Plugin, PluginKey } from '@tiptap/pm/state';

/**
 * An inline citation: an atom holding one or more paper ids from the
 * project's library. Its label ("(Gao, 2023)" or "[3]") is filled in by the
 * editor from the paper records, so it always matches the reference list.
 */
export const Citation = Node.create({
  name: 'citation',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,
  addAttributes() {
    return {
      ids: {
        default: [],
        parseHTML: (el) => (el.getAttribute('data-ids') || '').split(',').filter(Boolean),
        renderHTML: (attrs) => ({ 'data-ids': (attrs.ids || []).join(',') }),
      },
    };
  },
  parseHTML() { return [{ tag: 'span[data-cite]' }]; },
  renderHTML({ HTMLAttributes, node }) {
    return ['span', mergeAttributes(HTMLAttributes, { 'data-cite': '', class: 'cite', contenteditable: 'false' }),
      `[${(node.attrs.ids || []).join('; ')}]`];
  },
  renderText({ node }) { return (node.attrs.ids || []).map((i) => `[@${i}]`).join(''); },
  // A node view so the label can be re-rendered (style switch, renumbering)
  // without ProseMirror treating the change as an edit.
  addNodeView() {
    return ({ node }) => {
      const dom = document.createElement('span');
      dom.className = 'cite';
      dom.contentEditable = 'false';
      dom.setAttribute('data-cite', '');
      const view = {
        dom,
        node,
        render() {
          const r = citeRegistry.label(view.node.attrs.ids || []);
          dom.textContent = r.text;
          dom.title = r.title || '';
          dom.classList.toggle('cite-missing', Boolean(r.missing));
        },
        update(n) {
          if (n.type.name !== 'citation') return false;
          view.node = n;
          view.render();
          return true;
        },
        ignoreMutation: () => true,
        destroy() { citeRegistry.views.delete(view); },
      };
      citeRegistry.views.add(view);
      view.render();
      return view;
    };
  },
});

/** The editor sets `label` (it knows the papers, the style and the order);
 *  `refresh` re-renders every citation on screen. */
export const citeRegistry = {
  label: (ids) => ({ text: `[${ids.join('; ')}]` }),
  views: new Set(),
  refresh() { this.views.forEach((v) => v.render()); },
};

/**
 * A checked sentence. Carries the verification result: status, the checker's
 * note and the evidence quotes. Not inclusive, so typing after a sentence
 * doesn't extend it.
 */
export const Claim = Mark.create({
  name: 'claim',
  inclusive: false,
  addAttributes() {
    const json = (name, fallback) => ({
      default: fallback,
      parseHTML: (el) => { try { return JSON.parse(el.getAttribute(`data-${name}`)); } catch { return fallback; } },
      renderHTML: (attrs) => ({ [`data-${name}`]: JSON.stringify(attrs[name] ?? fallback) }),
    });
    return {
      id: { default: null, parseHTML: (el) => el.getAttribute('data-claim'), renderHTML: (a) => ({ 'data-claim': a.id }) },
      status: { default: 'unchecked', parseHTML: (el) => el.getAttribute('data-status'), renderHTML: (a) => ({ 'data-status': a.status }) },
      kind: { default: 'claim', parseHTML: (el) => el.getAttribute('data-kind'), renderHTML: (a) => ({ 'data-kind': a.kind }) },
      note: { default: '', parseHTML: (el) => el.getAttribute('data-note') || '', renderHTML: (a) => (a.note ? { 'data-note': a.note } : {}) },
      evidence: json('evidence', []),
    };
  },
  parseHTML() { return [{ tag: 'span[data-claim]' }]; },
  renderHTML({ HTMLAttributes }) {
    return ['span', mergeAttributes(HTMLAttributes, { class: `ms-claim ms-claim-${HTMLAttributes["data-status"] || "unchecked"}` }), 0];
  },
});

export const CHECK_META = 'ibid-check';
const STALE_KEY = new PluginKey('ibid-claim-stale');

/**
 * When the author edits inside a checked sentence, its check no longer
 * applies: mark the whole sentence "unchecked" (it keeps its evidence for
 * reference, but loses its verified status until it is checked again).
 */
export const StaleClaims = Extension.create({
  name: 'staleClaims',
  addProseMirrorPlugins() {
    return [new Plugin({
      key: STALE_KEY,
      appendTransaction(transactions, oldState, newState) {
        if (!transactions.some((tr) => tr.docChanged && !tr.getMeta(CHECK_META))) return null;
        const touched = new Set();
        for (const tr of transactions) {
          if (!tr.docChanged || tr.getMeta(CHECK_META)) continue;
          tr.mapping.maps.forEach((map, i) => {
            map.forEach((_os, _oe, ns, ne) => {
              const rest = tr.mapping.slice(i + 1);
              let from = rest.map(ns, -1);
              let to = rest.map(ne, 1);
              // A deletion leaves an empty range: look at the characters either side.
              if (to <= from) { from = Math.max(0, from - 1); to = Math.min(newState.doc.content.size, to + 1); }
              newState.doc.nodesBetween(from, to, (node) => {
                for (const m of node.marks || []) {
                  if (m.type.name === 'claim' && !['unchecked', 'own'].includes(m.attrs.status)) touched.add(m.attrs.id);
                }
              });
            });
          });
        }
        // Only sentences that existed before the change can have been edited;
        // freshly inserted ones (a pasted or drafted paragraph) keep their status.
        if (touched.size) {
          const before = new Set();
          oldState.doc.descendants((node) => {
            if (node.isText) for (const m of node.marks) if (m.type.name === 'claim' && touched.has(m.attrs.id)) before.add(m.attrs.id);
          });
          for (const id of [...touched]) if (!before.has(id)) touched.delete(id);
        }
        if (!touched.size) return null;
        const type = newState.schema.marks.claim;
        const tr = newState.tr;
        newState.doc.descendants((node, pos) => {
          if (!node.isText) return;
          const m = node.marks.find((x) => x.type === type && touched.has(x.attrs.id));
          if (m) tr.addMark(pos, pos + node.nodeSize, type.create({ ...m.attrs, status: 'unchecked', note: 'Edited since it was checked' }));
        });
        tr.setMeta(CHECK_META, true);
        return tr;
      },
    })];
  },
});
