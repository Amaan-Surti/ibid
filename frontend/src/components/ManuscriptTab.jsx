import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { EditorContent, useEditor } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import Placeholder from '@tiptap/extension-placeholder';
import {
  AtSign, Bold, CheckCheck, ChevronDown, CircleAlert, Download, Heading2, Heading3, Italic, List,
  Loader2, PenLine, ScanSearch,
} from 'lucide-react';
import { api } from '../lib/api';
import { Citation, Claim, StaleClaims, CHECK_META, citeRegistry } from '../editor/extensions';
import {
  SECTIONS, template, sectionAt, sectionText, sectionEnd, writerParagraphs, sentencesOf,
  sliceToTokens, tokensToContent, citationOrder, claimTally,
} from '../editor/doc';

const STATUS = {
  verified: 'Verified against its source',
  weak: 'Partly supported',
  unsupported: 'Not supported by the cited papers',
  needs_citation: 'Needs a citation',
  unchecked: 'Not checked yet',
  connective: 'Linking sentence',
  own: 'Your own work',
};

function surnameOf(name = '') {
  const parts = name.replace(/[.,]/g, ' ').trim().split(/\s+/);
  const last = parts[parts.length - 1] || '';
  return parts.length > 1 && last.length <= 2 && last === last.toUpperCase() ? parts[0] : last;
}

function apaOne(p, suffix = '') {
  const a = p.authors || [];
  const who = !a.length ? (p.title || '').split(' ').slice(0, 3).join(' ')
    : a.length === 1 ? surnameOf(a[0]) : a.length === 2 ? `${surnameOf(a[0])} & ${surnameOf(a[1])}` : `${surnameOf(a[0])} et al.`;
  return `${who}, ${p.year || 'n.d.'}${suffix}`;
}

/** APA 2024a / 2024b: same first author and year among the cited papers, ordered by title (matches the exports). */
function yearSuffixes(ids, papers) {
  const groups = {};
  for (const id of ids) {
    const p = papers[id];
    if (!p) continue;
    const k = `${surnameOf((p.authors || [])[0] || p.title || '').toLowerCase()}|${p.year}`;
    (groups[k] ||= []).push(id);
  }
  const out = {};
  for (const g of Object.values(groups)) {
    if (g.length < 2) continue;
    g.sort((x, y) => (papers[x].title || '').toLowerCase().localeCompare((papers[y].title || '').toLowerCase()));
    g.forEach((id, i) => { out[id] = 'abcdefghijklmnopqrstuvwxyz'[i]; });
  }
  return out;
}

/**
 * The researcher's own paper. A plain document editor with three Ibid
 * additions: citations from the library (type @), sentences checked against
 * the papers they cite (and marked unchecked again when edited), and
 * sections drafted from the library with every claim verified.
 */
export default function ManuscriptTab({ result, onResultChange, selectedKey, onSelect }) {
  const [loaded, setLoaded] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    let off = false;
    api.getManuscript(result.job_id)
      .then((m) => { if (!off) setLoaded({ ...m, doc: m.doc || template(result.title || result.query) }); })
      .catch((e) => !off && setError(e.message));
    return () => { off = true; };
  }, [result.job_id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <p className="inline-error"><CircleAlert size={14} aria-hidden="true" /> Couldn’t open the manuscript: {error}</p>;
  if (!loaded) return <p className="tab-empty">Opening your manuscript…</p>;
  return <Editor key={result.job_id} initial={loaded} result={result} onResultChange={onResultChange}
                 selectedKey={selectedKey} onSelect={onSelect} />;
}

function Editor({ initial, result, onResultChange, selectedKey, onSelect }) {
  const jobId = result.job_id;
  const papers = useMemo(() => Object.fromEntries(result.papers.map((p) => [p.id, p])), [result.papers]);
  const [style, setStyle] = useState(initial.style || 'apa');
  const [save, setSave] = useState({ state: 'saved' });          // saved | dirty | saving | error
  const [busy, setBusy] = useState(null);                          // 'check' | 'polish' | null
  const [notice, setNotice] = useState(null);
  const [polish, setPolish] = useState(null);                      // {from, to, before, after, changes, problems}
  const [picker, setPicker] = useState(null);                      // {x, y}
  const [menu, setMenu] = useState(null);                          // 'draft' | 'export' | null
  const [tally, setTally] = useState({});
  const version = useRef(initial.version || 0);
  const timer = useRef(null);
  const wrap = useRef(null);
  const styleRef = useRef(style);
  styleRef.current = style;

  // The library picker opens under the caret, or above it near the bottom of the screen.
  const openPicker = (view, pos) => {
    const c = view.coordsAtPos(pos);
    const box = wrap.current?.getBoundingClientRect() || { left: 0, top: 0 };
    const below = window.innerHeight - c.bottom > 340;
    setPicker({ x: c.left - box.left, y: below ? c.bottom - box.top + 4 : c.top - box.top - 330 });
  };

  const doSave = useCallback(async (editor) => {
    clearTimeout(timer.current);
    if (!editor) return;
    setSave({ state: 'saving' });
    try {
      const r = await api.saveManuscript(jobId, editor.getJSON(), version.current, styleRef.current);
      version.current = r.version;
      setSave({ state: 'saved', at: r.updated_at });
    } catch (e) {
      setSave({ state: 'error', message: e.message });
    }
  }, [jobId]);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ heading: { levels: [1, 2, 3] }, code: false, codeBlock: false, link: false }),
      Placeholder.configure({
        includeChildren: false,
        showOnlyCurrent: false,
        placeholder: ({ editor: ed, node, pos }) => {
          if (node.type.name === 'heading') return 'Heading';
          return sectionAt(ed.state.doc, pos)?.hint || 'Write here. Type @ to cite a paper from your library.';
        },
      }),
      Citation, Claim, StaleClaims,
    ],
    content: initial.doc,
    editorProps: {
      attributes: { class: 'ms-doc', 'aria-label': 'Manuscript', spellcheck: 'true' },
      handleTextInput(view, from, _to, text) {
        if (text !== '@') return false;
        openPicker(view, from);
        return true;
      },
    },
    onUpdate: ({ editor: ed }) => {
      setSave({ state: 'dirty' });
      clearTimeout(timer.current);
      timer.current = setTimeout(() => doSave(ed), 1500);
    },
  });

  // Citation labels: from the paper records, in the current style and order.
  const relabel = useCallback(() => {
    if (!editor) return;
    const order = citationOrder(editor.state.doc);
    const suffix = yearSuffixes(order, papers);
    citeRegistry.label = (ids) => {
      const known = ids.filter((i) => papers[i]);
      const missing = ids.length !== known.length;
      if (!known.length) return { text: `[${ids.join('; ')}?]`, missing: true, title: 'Not in this project’s library' };
      const title = known.map((i) => `${i}: ${papers[i].title}`).join('\n');
      if (style === 'ieee') return { text: `[${known.map((i) => order.indexOf(i) + 1).join(', ')}]`, missing, title };
      return { text: `(${known.map((i) => apaOne(papers[i], suffix[i] || '')).join('; ')})`, missing, title };
    };
    citeRegistry.refresh();
    setTally(claimTally(editor.state.doc));
  }, [editor, papers, style]);

  useEffect(() => {
    if (!editor) return undefined;
    relabel();
    editor.on('update', relabel);
    return () => editor.off('update', relabel);
  }, [editor, relabel]);

  useEffect(() => { if (editor && style !== initial.style) { setSave({ state: 'dirty' }); doSave(editor); } }, [style]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => clearTimeout(timer.current), []);

  // Clicking into a checked sentence shows its evidence in the Source pane.
  useEffect(() => {
    if (!editor) return undefined;
    const show = () => {
      const { $from } = editor.state.selection;
      const marks = [...$from.marks(), ...($from.nodeAfter?.marks || [])];
      const m = marks.find((x) => x.type.name === 'claim');
      if (!m || `claim:${m.attrs.id}` === selectedKey) return;
      const byPaper = {};
      for (const e of m.attrs.evidence || []) {
        if (!papers[e.paper_id]) continue;
        (byPaper[e.paper_id] ||= { paper: papers[e.paper_id], quotes: [], passages: [] });
        byPaper[e.paper_id].quotes.push({ text: e.quote, kind: 'support' });
        if (e.passage) byPaper[e.paper_id].passages.push(e.passage);
      }
      let sentence = '';
      editor.state.doc.descendants((node) => {
        if (node.isText && node.marks.some((x) => x.type.name === 'claim' && x.attrs.id === m.attrs.id)) sentence += node.text;
      });
      onSelect(`claim:${m.attrs.id}`, {
        label: STATUS[m.attrs.status] || m.attrs.status,
        value: m.attrs.note ? `${sentence.trim()} — ${m.attrs.note}` : sentence.trim(),
        items: Object.values(byPaper),
      });
    };
    editor.on('selectionUpdate', show);
    return () => editor.off('selectionUpdate', show);
  }, [editor, papers, onSelect, selectedKey]);

  // A section draft finished in the background: insert it once.
  const job = result.library_job;
  useEffect(() => {
    if (!editor || !job || job.kind !== 'write' || job.status !== 'done' || !job.result?.paragraphs) return;
    const seenKey = `ibid.inserted.${jobId}`;
    let seen = [];
    try { seen = JSON.parse(localStorage.getItem(seenKey) || '[]'); } catch { /* storage blocked */ }
    if (seen.includes(job.id)) return;
    insertSection(job.result.label, job.result.paragraphs, job.result.section === 'literature_review');
    try { localStorage.setItem(seenKey, JSON.stringify([...seen, job.id].slice(-50))); } catch { /* ignore */ }
    const r = job.result;
    setNotice({ kind: 'ok', text: `${r.label} drafted: ${r.metrics.verified} of ${r.metrics.claims} claims verified against their sources`
      + (r.removed.length ? `; ${r.removed.length} sentence${r.removed.length > 1 ? 's' : ''} removed because no cited paper supported ${r.removed.length > 1 ? 'them' : 'it'}.` : '.'),
    removed: r.removed });
  }, [editor, job]); // eslint-disable-line react-hooks/exhaustive-deps

  const insertSection = (label, paragraphs, subheadings) => {
    const nodes = writerParagraphs(paragraphs, { subheadings });
    const { pos, exists } = sectionEnd(editor.state.doc, label);
    const content = exists ? nodes : [{ type: 'heading', attrs: { level: 2 }, content: [{ type: 'text', text: label }] }, ...nodes];
    editor.chain().command(({ tr }) => { tr.setMeta(CHECK_META, true); return true; }).insertContentAt(pos, content).run();
  };

  const draft = async (section) => {
    setMenu(null);
    setNotice(null);
    const own = section === 'discussion' ? sectionText(editor.state.doc, 'Results') : '';
    if (section === 'discussion' && own.length < 40) {
      setNotice({ kind: 'warn', text: 'Write your Results first: the Discussion compares your results with prior studies.' });
      return;
    }
    try {
      const j = await api.draftSection(jobId, section, '', own);
      onResultChange({ ...result, library_job: j });
    } catch (e) { setNotice({ kind: 'fail', text: e.message }); }
  };

  const insertEarlierDraft = () => {
    setMenu(null);
    insertSection('Literature review', result.draft.paragraphs, true);
    setNotice({ kind: 'ok', text: 'Inserted your earlier literature-review draft under Literature review.' });
  };

  const check = async (scope) => {
    const { doc, selection } = editor.state;
    let targets = [];
    if (scope === 'paragraph') {
      const $f = selection.$from;
      for (let d = $f.depth; d > 0; d--) {
        if ($f.node(d).type.name === 'paragraph') { targets = sentencesOf($f.node(d), $f.before(d)); break; }
      }
    } else {
      doc.descendants((node, pos) => {
        if (node.type.name !== 'paragraph') return true;
        const sec = sectionAt(doc, pos);
        for (const s of sentencesOf(node, pos)) {
          let status = null;
          doc.nodesBetween(s.from, s.to, (n) => { const m = n.marks?.find((x) => x.type.name === 'claim'); if (m) status = m.attrs.status; });
          if (status === 'verified' || status === 'connective' || status === 'own') continue;
          if (s.citations.length || status || (sec && !['methods', 'results'].includes(sec.key))) targets.push(s);
        }
        return false;
      });
    }
    targets = targets.filter((t) => t.text.length >= 3).slice(0, 60);
    if (!targets.length) { setNotice({ kind: 'warn', text: scope === 'paragraph' ? 'Put the cursor in a paragraph to check it.' : 'Nothing new to check.' }); return; }
    setBusy('check');
    setNotice(null);
    editor.setEditable(false);
    try {
      const withIds = targets.map((t) => ({ ...t, id: Math.random().toString(36).slice(2, 10) }));
      const { results, metrics } = await api.checkManuscript(jobId, withIds.map(({ id, text, citations }) => ({ id, text, citations })));
      const type = editor.schema.marks.claim;
      const tr = editor.state.tr;
      // Clear earlier checks of these sentences everywhere they reach, so no
      // fragment of an old result (a trailing full stop, a space) survives.
      const old = new Set();
      for (const t of withIds) {
        tr.doc.nodesBetween(t.from, t.to, (n) => { for (const m of n.marks || []) if (m.type === type) old.add(m.attrs.id); });
      }
      tr.doc.descendants((n, pos) => {
        if (!n.isText) return;
        const m = n.marks.find((x) => x.type === type && old.has(x.attrs.id));
        if (m) tr.removeMark(pos, pos + n.nodeSize, m);
      });
      for (const r of results) {
        const t = withIds.find((x) => x.id === r.id);
        if (t) tr.addMark(t.from, t.to, type.create({ id: r.id, status: r.status, kind: r.kind, note: r.note, evidence: r.evidence }));
      }
      tr.setMeta(CHECK_META, true);
      editor.view.dispatch(tr);
      const c = results.reduce((a, r) => ({ ...a, [r.status]: (a[r.status] || 0) + 1 }), {});
      setNotice({ kind: c.unsupported || c.needs_citation ? 'warn' : 'ok',
        text: `Checked ${results.length} sentence${results.length > 1 ? 's' : ''}: ${Object.entries(c).map(([k, n]) => `${n} ${(STATUS[k] || k).toLowerCase()}`).join(', ')}. Click any sentence to see its evidence.` });
      onResultChange({ ...result, metrics });
    } catch (e) {
      setNotice({ kind: 'fail', text: `Check failed: ${e.message}` });
    } finally {
      editor.setEditable(true);
      setBusy(null);
    }
  };

  const startPolish = async () => {
    const { from, to } = editor.state.selection;
    const before = sliceToTokens(editor.state);
    if (before.length < 10) { setNotice({ kind: 'warn', text: 'Select the text you want polished first.' }); return; }
    setBusy('polish');
    setNotice(null);
    try {
      const r = await api.polish(jobId, before);
      if (r.rejected) setNotice({ kind: 'warn', text: `Ibid kept your text: the rewrite was rejected because ${r.problems.join(' and ')}.` });
      else setPolish({ from, to, before, after: r.text, changes: r.changes, doc: editor.state.doc });
    } catch (e) { setNotice({ kind: 'fail', text: e.message }); } finally { setBusy(null); }
  };

  const acceptPolish = () => {
    if (editor.state.doc !== polish.doc) { setNotice({ kind: 'warn', text: 'The text changed while Ibid was polishing; select it and try again.' }); setPolish(null); return; }
    editor.chain().focus().insertContentAt({ from: polish.from, to: polish.to }, tokensToContent(polish.after)).run();
    setPolish(null);
  };

  const cite = (ids) => {
    setPicker(null);
    editor.chain().focus().insertContent([{ type: 'citation', attrs: { ids } }, { type: 'text', text: ' ' }]).run();
  };

  const exportAs = async (format) => {
    setMenu(null);
    if (save.state !== 'saved') await doSave(editor);
    window.location.href = api.manuscriptExportUrl(jobId, format, style);
  };

  if (!editor) return null;
  const drafting = job?.status === 'running' && job.kind === 'write';
  const anyJob = job?.status === 'running';
  const toCheck = (tally.unchecked || 0) + (tally.weak || 0) + (tally.unsupported || 0) + (tally.needs_citation || 0);

  return (
    <section className="ms" ref={wrap}>
      <div className="ms-bar" role="toolbar" aria-label="Manuscript tools">
        <span className="ms-group">
          <ToolBtn on={editor.isActive('bold')} label="Bold" onClick={() => editor.chain().focus().toggleBold().run()}><Bold size={15} /></ToolBtn>
          <ToolBtn on={editor.isActive('italic')} label="Italic" onClick={() => editor.chain().focus().toggleItalic().run()}><Italic size={15} /></ToolBtn>
          <ToolBtn on={editor.isActive('heading', { level: 2 })} label="Section heading" onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}><Heading2 size={15} /></ToolBtn>
          <ToolBtn on={editor.isActive('heading', { level: 3 })} label="Subheading" onClick={() => editor.chain().focus().toggleHeading({ level: 3 }).run()}><Heading3 size={15} /></ToolBtn>
          <ToolBtn on={editor.isActive('bulletList')} label="Bulleted list" onClick={() => editor.chain().focus().toggleBulletList().run()}><List size={15} /></ToolBtn>
        </span>
        <span className="ms-group">
          <button className="btn" onClick={() => openPicker(editor.view, editor.state.selection.from)} title="Cite a paper (or type @)"><AtSign size={15} aria-hidden="true" /> Cite</button>
          <button className="btn" onClick={() => check('paragraph')} disabled={!!busy} title="Check the paragraph at the cursor against the papers it cites">
            {busy === 'check' ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <CheckCheck size={15} aria-hidden="true" />} Check paragraph
          </button>
          <button className="btn" onClick={() => check('all')} disabled={!!busy} title="Check every sentence that cites a paper or hasn’t been checked">
            <ScanSearch size={15} aria-hidden="true" /> Check all
          </button>
          <button className="btn" onClick={startPolish} disabled={!!busy} title="Rewrite the selected text for clarity, without adding facts">
            {busy === 'polish' ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <PenLine size={15} aria-hidden="true" />} Polish
          </button>
          <span className="ms-menu-wrap">
            <button className="btn btn-primary" onClick={() => setMenu(menu === 'draft' ? null : 'draft')} aria-expanded={menu === 'draft'} disabled={anyJob}>
              {drafting ? <><Loader2 size={15} className="spin" aria-hidden="true" /> Drafting…</> : <>Draft with Ibid <ChevronDown size={14} aria-hidden="true" /></>}
            </button>
            {menu === 'draft' && (
              <div className="ms-menu" role="menu">
                {SECTIONS.filter((s) => s.ai).map((s) => (
                  <button key={s.key} role="menuitem" onClick={() => draft(s.key)}>
                    <b>{s.label}</b><span>{s.key === 'discussion' ? 'Compares your Results with the library' : 'From your library, every claim checked'}</span>
                  </button>
                ))}
                <p className="ms-menu-note">Methods and Results describe your own work, so Ibid will polish them but not write them.</p>
                {result.draft?.status === 'done' && (
                  <button role="menuitem" onClick={insertEarlierDraft}><b>Insert earlier literature-review draft</b><span>From the Draft you generated before</span></button>
                )}
              </div>
            )}
          </span>
        </span>
        <span className="ms-group ms-right">
          <span className="segmented" role="group" aria-label="Citation style">
            <button aria-pressed={style === 'apa'} onClick={() => setStyle('apa')}>APA</button>
            <button aria-pressed={style === 'ieee'} onClick={() => setStyle('ieee')}>IEEE</button>
          </span>
          <span className="ms-menu-wrap">
            <button className="btn" onClick={() => setMenu(menu === 'export' ? null : 'export')} aria-expanded={menu === 'export'}><Download size={15} aria-hidden="true" /> Export</button>
            {menu === 'export' && (
              <div className="ms-menu ms-menu-right" role="menu">
                <button role="menuitem" onClick={() => exportAs('docx')}><b>Word (.docx)</b><span>With the reference list</span></button>
                <button role="menuitem" onClick={() => exportAs('latex')}><b>LaTeX + BibTeX</b><span>For Overleaf</span></button>
                <button role="menuitem" onClick={() => exportAs('md')}><b>Markdown</b></button>
              </div>
            )}
          </span>
        </span>
      </div>

      <div className="ms-status">
        <span className={`ms-save ms-save-${save.state}`}>
          {save.state === 'saving' ? 'Saving…' : save.state === 'dirty' ? 'Unsaved changes' : save.state === 'error' ? `Not saved: ${save.message}` : 'Saved'}
        </span>
        <span className="ms-tally">
          {tally.verified ? <span><i className="dot dot-verified" /> {tally.verified} verified</span> : null}
          {toCheck ? <span><i className="dot dot-check" /> {toCheck} to check</span> : null}
          {!tally.verified && !toCheck && <span className="muted">Type @ to cite · Check paragraph verifies what you wrote against the papers you cite</span>}
        </span>
      </div>

      {notice && (
        <div className={`ms-notice ms-notice-${notice.kind}`} role={notice.kind === 'fail' ? 'alert' : 'status'}>
          <p>{notice.text}</p>
          {notice.removed?.length > 0 && (
            <details><summary>Show removed sentences</summary>
              <ol>{notice.removed.map((r, i) => <li key={i}><s>{r.text}</s> <span className="removed-why">{r.note}</span></li>)}</ol>
            </details>
          )}
          <button className="link" onClick={() => setNotice(null)}>Dismiss</button>
        </div>
      )}

      {polish && (
        <div className="ms-polish" role="dialog" aria-label="Polished text">
          <p className="ms-polish-h">Polished version {polish.changes && <span className="muted">· {polish.changes}</span>}</p>
          <p className="ms-polish-text">{polish.after.replace(/\[@([^\]]+)\]/g, '[$1]')}</p>
          <span className="ms-polish-actions">
            <button className="btn btn-primary" onClick={acceptPolish}>Replace my text</button>
            <button className="btn btn-quiet" onClick={() => setPolish(null)}>Keep mine</button>
          </span>
          <p className="muted">Numbers and citations were checked to be unchanged. The replaced text will need checking again.</p>
        </div>
      )}

      <div className="ms-page">
        <EditorContent editor={editor} />
      </div>

      {picker && <CitePicker at={picker} papers={result.papers} onPick={cite} onClose={() => { setPicker(null); editor.commands.focus(); }} />}
    </section>
  );
}

function ToolBtn({ on, label, onClick, children }) {
  return <button className={`ms-tool${on ? ' is-on' : ''}`} onClick={onClick} aria-label={label} aria-pressed={on} title={label}>{children}</button>;
}

function CitePicker({ at, papers, onPick, onClose }) {
  const [q, setQ] = useState('');
  const [i, setI] = useState(0);
  const list = papers.filter((p) => !q || `${p.id} ${p.title} ${(p.authors || []).join(' ')}`.toLowerCase().includes(q.toLowerCase())).slice(0, 8);
  const key = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setI((i + 1) % Math.max(1, list.length)); }
    if (e.key === 'ArrowUp') { e.preventDefault(); setI((i - 1 + list.length) % Math.max(1, list.length)); }
    if (e.key === 'Enter' && list[i]) { e.preventDefault(); onPick([list[i].id]); }
    if (e.key === 'Escape') onClose();
  };
  return (
    <div className="cite-picker" style={{ left: Math.max(0, at.x), top: at.y }} role="dialog" aria-label="Cite a paper">
      <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setI(0); }} onKeyDown={key} onBlur={() => setTimeout(onClose, 150)}
             placeholder="Search your library by author, title or key" aria-label="Search papers to cite" />
      <ul role="listbox">
        {list.map((p, n) => (
          <li key={p.id} role="option" aria-selected={n === i}>
            <button onMouseDown={(e) => { e.preventDefault(); onPick([p.id]); }}>
              <span className="key">{p.id}</span> <span>{p.title}</span>
            </button>
          </li>
        ))}
        {!list.length && <li className="muted">No paper matches. Add it in Library &amp; PRISMA first.</li>}
      </ul>
    </div>
  );
}
