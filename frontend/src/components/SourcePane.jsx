import { useEffect, useRef } from 'react';
import { BookOpenText, Check, ChevronLeft, ChevronRight, CircleAlert, ExternalLink, FileText, Loader2, PanelRightClose } from 'lucide-react';
import { segments, findRanges } from '../lib/highlight';
import PaperChat from './PaperChat';
import { SOURCE_LABELS, formatAuthors } from '../lib/format';

/**
 * The printout: a paper's abstract with the evidence for the current
 * selection highlighted in place. `selection` is
 *   { label, value, items: [{ paper, quotes: [{text, kind}] }], note? }
 * Highlights re-mount (and so re-sweep) whenever the selection changes, and
 * the first one is scrolled into view so the evidence is never below the fold.
 */
export default function SourcePane({ selection, selectionKey, explicit, jobId, onPaperChange, canChat,
  extractions = [], libraryJob, onReadFull, papers = [], onPick, onCollapse }) {
  const paneRef = useRef(null);

  useEffect(() => {
    const pane = paneRef.current;
    if (!pane || !selection) return;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const narrow = window.matchMedia('(max-width: 960px)').matches;
    const mark = pane.querySelector('.source-text mark');
    // The paper's header (key, title, verification, legend) is sticky, so a
    // scroll target must land below it, not under it.
    const headH = mark?.closest('.source-doc')?.querySelector('.source-doc-top')?.offsetHeight || 0;

    if (narrow) {
      // Phones: the pane sits below the list. A tap jumps straight to the
      // highlighted sentence, clear of the top bar and the sticky header.
      if (!explicit) return;
      const spine = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--spine-h')) || 52;
      const target = mark || pane;
      const y = target.getBoundingClientRect().top + window.scrollY - spine - (mark ? headH + 12 : 0);
      window.scrollTo({ top: Math.max(0, y) });
      return;
    }

    if (!mark) { pane.scrollTop = 0; return; }
    // Position relative to the pane itself (offsetTop is measured from the
    // nearest positioned ancestor, which the pane is not).
    const markTop = mark.getBoundingClientRect().top - pane.getBoundingClientRect().top + pane.scrollTop;
    const fits = markTop + mark.offsetHeight + 24 < pane.clientHeight;
    const top = fits ? 0 : markTop - headH - 24;
    pane.scrollTo({ top: Math.max(0, top), behavior: reduce ? 'auto' : 'smooth' });
  }, [selectionKey, selection, explicit]);

  const current = selection?.items?.length === 1 ? selection.items[0].paper.id : null;
  const nav = (
    <SourceNav papers={papers} current={current} onPick={onPick} onCollapse={onCollapse} />
  );

  if (!selection || selection.items.length === 0) {
    return (
      <aside className="source-pane" aria-label="Source" ref={paneRef}>
        {nav}
        <div className="source-empty">
          <FileText size={20} strokeWidth={1.75} aria-hidden="true" />
          <p>Select a row, a cell or a claim to see the sentence it comes from.</p>
        </div>
      </aside>
    );
  }

  return (
    <aside className="source-pane" aria-label="Source" ref={paneRef}>
      {nav}
      {(selection.label || selection.note) && (
        <p className="source-context">
          {selection.note && <span className="source-note">{selection.note}</span>}
          <span className="source-context-text">
            {selection.label && <b>{selection.label}</b>}
            {selection.value && <span> {selection.value}</span>}
          </span>
        </p>
      )}
      {selection.items.map(({ paper, quotes, passages }) => (
        <SourceDoc key={`${selectionKey}-${paper.id}`} paper={paper} quotes={quotes} extra={passages} />
      ))}
      {selection.items.length === 1 && (
        <DeepRead paper={selection.items[0].paper} canRun={canChat} libraryJob={libraryJob} onReadFull={onReadFull}
                  ext={extractions.find((e) => e.paper_id === selection.items[0].paper.id)} />
      )}
      {canChat && selection.items.length === 1 && (
        <PaperChat key={selection.items[0].paper.id} jobId={jobId}
                   paper={selection.items[0].paper} onPaperChange={onPaperChange} />
      )}
    </aside>
  );
}

/** Move between papers without leaving the current tab, or fold the pane away. */
function SourceNav({ papers, current, onPick, onCollapse }) {
  const i = papers.findIndex((p) => p.id === current);
  const go = (d) => {
    if (!papers.length) return;
    const n = i < 0 ? 0 : (i + d + papers.length) % papers.length;
    onPick(papers[n].id);
  };
  return (
    <div className="source-nav">
      {onCollapse && <button className="icon-btn" onClick={onCollapse} aria-label="Hide the source pane" title="Hide the source pane"><PanelRightClose size={16} /></button>}
      {papers.length > 0 && onPick && (
        <>
          <button className="icon-btn" onClick={() => go(-1)} aria-label="Previous paper" title="Previous paper"><ChevronLeft size={16} /></button>
          <select value={current || ''} onChange={(e) => e.target.value && onPick(e.target.value)} aria-label="Choose a paper">
            {!current && <option value="">Choose a paper…</option>}
            {papers.map((p) => <option key={p.id} value={p.id}>{p.id} · {p.title}</option>)}
          </select>
          <button className="icon-btn" onClick={() => go(1)} aria-label="Next paper" title="Next paper"><ChevronRight size={16} /></button>
          {i >= 0 && <span className="source-pos">{i + 1}/{papers.length}</span>}
        </>
      )}
    </div>
  );
}

/** A long-context model's reading of the whole paper, or the button to ask for one. */
function DeepRead({ paper, ext, canRun, libraryJob, onReadFull }) {
  const deep = ext?.deep;
  const reading = libraryJob?.status === 'running' && libraryJob.kind === 'read' && libraryJob.label.includes(paper.id);
  if (!deep) {
    if (paper.fulltext?.status !== 'available' || !canRun || !onReadFull) return null;
    return (
      <div className="deep-read">
        <p className="source-label">Read in full</p>
        <p className="muted">A long-context model reads the whole paper for its methods, results with numbers, and the limitations the authors state. Every quote is checked. About $0.02.</p>
        <button className="btn" onClick={() => onReadFull(paper.id)} disabled={reading || libraryJob?.status === 'running'}>
          {reading ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <BookOpenText size={14} aria-hidden="true" />}
          {reading ? 'Reading the paper…' : 'Read in full'}
        </button>
      </div>
    );
  }
  const item = (r, i) => (
    <li key={i}>
      {r.text}
      {r.quote && (
        <span className={`deep-quote ${r.verified ? '' : 'unverified'}`}>
          {r.verified ? <Check size={12} strokeWidth={2.5} aria-label="Quote found in the paper" /> : <CircleAlert size={12} aria-label="Quote not found in the paper" />}
          <q>{r.quote}</q>
        </span>
      )}
    </li>
  );
  return (
    <div className="deep-read">
      <p className="source-label">Read in full{ext.read_in_full ? ` · ${String(ext.read_in_full).split('/').pop()}` : ''}</p>
      {deep.methods_summary && <p className="deep-methods"><b>Methods.</b> {deep.methods_summary}</p>}
      {deep.key_results?.length > 0 && <><p className="deep-h">Key results</p><ul className="deep-list">{deep.key_results.map(item)}</ul></>}
      {deep.stated_limitations?.length > 0 && <><p className="deep-h">Limitations the authors state</p><ul className="deep-list">{deep.stated_limitations.map(item)}</ul></>}
    </div>
  );
}

function SourceDoc({ paper, quotes, extra }) {
  const ft = paper.fulltext || {};
  // Full-text passages that hold this paper's quotes (from extraction or the draft).
  const passages = [];
  for (const p of [...(ft.passages || []), ...(extra || [])]) {
    if (p && !passages.some((q) => q.page === p.page && q.text === p.text)) passages.push(p);
  }
  const asked = quotes.filter((q) => q.text && q.text.trim().length >= 15);
  const inAbstract = asked.filter((q) => findRanges(paper.abstract || '', [q]).length);
  const inFull = asked.filter((q) => !inAbstract.includes(q) && passages.some((p) => findRanges(p.text, [q]).length));
  const found = inAbstract.length + inFull.length;
  const where = inFull.length && inAbstract.length ? 'the abstract and full text' : inFull.length ? 'the full text' : 'the abstract';
  const kinds = new Set(quotes.map((q) => q.kind));
  const unit = ft.sections ? 'section' : 'page';

  return (
    <article className="source-doc">
      <div className="source-doc-top">
      <header className="source-doc-head">
        <span className="key">{paper.id}</span>
        <h3>{paper.title}</h3>
        <p className="source-doc-meta">
          {[formatAuthors(paper.authors), paper.year || 'n.d.', paper.venue].filter(Boolean).join(' · ')}
        </p>
        <p className="source-doc-links">
          {(paper.sources || [paper.source]).map((s) => SOURCE_LABELS[s] || s).join(', ')}
          {paper.doi && (
            <a href={`https://doi.org/${paper.doi}`} target="_blank" rel="noreferrer">
              DOI <ExternalLink size={12} aria-hidden="true" />
            </a>
          )}
          {paper.oa_pdf_url && (
            <a href={paper.oa_pdf_url} target="_blank" rel="noreferrer">
              Free PDF <ExternalLink size={12} aria-hidden="true" />
            </a>
          )}
          {ft.status === 'available' && (
            <span className="ft-tag">Full text · {ft.pages} {unit}s{ft.source === 'upload' ? ' · your PDF' : ''}</span>
          )}
        </p>
      </header>

      {asked.length > 0 && (
        <div className="verify-row">
          <p className={`verify ${found === asked.length ? 'ok' : 'fail'}`}>
            {found === asked.length ? (
              <><Check size={14} strokeWidth={2.5} aria-hidden="true" /> <mark className="hl hl-verified">Found verbatim</mark> in {where}</>
            ) : (
              <><CircleAlert size={14} strokeWidth={2.25} aria-hidden="true" /> {asked.length - found} of {asked.length} quote{asked.length > 1 ? 's' : ''} not found in the source</>
            )}
          </p>
          <p className="legend">
            {kinds.has('support') && <mark className="hl hl-support">supports</mark>}
            {kinds.has('limit') && <mark className="hl hl-limit">limits or contradicts</mark>}
          </p>
        </div>
      )}
      {asked.length === 0 && quotes.length > 0 && (
        <p className="verify muted">No supporting sentence: the abstract doesn’t state this.</p>
      )}
      </div>

      {passages.length > 0 && <p className="source-label">Abstract</p>}
      <p className="source-text">
        {segments(paper.abstract || '', quotes).map((part, i) =>
          part.kind ? (
            <mark key={i} className={`hl hl-${part.kind} sweep`} style={{ animationDelay: `${i * 60}ms` }}>
              {part.text}
            </mark>
          ) : (
            <span key={i}>{part.text}</span>
          ),
        )}
      </p>
      {passages.map((p, j) => (
        <div key={j} className="ft-passage">
          <p className="source-label">Full text · {unit} {p.page}</p>
          <p className="source-text">
            {segments(p.text, quotes).map((part, i) => (part.kind
              ? <mark key={i} className={`hl hl-${part.kind} sweep`} style={{ animationDelay: `${i * 60}ms` }}>{part.text}</mark>
              : <span key={i}>{part.text}</span>))}
          </p>
        </div>
      ))}
    </article>
  );
}
