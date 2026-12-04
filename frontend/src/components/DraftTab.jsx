import { useEffect, useMemo, useState } from 'react';
import { Check, CircleAlert, Download, Loader2, PenLine, RotateCcw } from 'lucide-react';
import { api } from '../lib/api';

const STAGES = [
  { key: 'planning', label: 'Outline' },
  { key: 'writing', label: 'Write' },
  { key: 'verifying', label: 'Verify' },
  { key: 'revising', label: 'Revise' },
];

const STATUS_LABEL = {
  verified: 'Verified claim',
  weak: 'Partly supported',
  connective: 'Linking sentence',
  removed: 'Removed by the verifier',
};

/**
 * The verified literature-review draft. Every claim sentence is a button:
 * selecting it shows, in the Source pane, the exact sentences in the cited
 * papers that support it. Sentences the verifier could not support are
 * removed from the text and listed underneath.
 */
export default function DraftTab({ result, onResultChange, selectedKey, onSelect }) {
  const draft = result.draft;
  const running = draft?.status === 'running';
  const [style, setStyle] = useState(draft?.style || 'apa');
  const [error, setError] = useState(null);
  const papers = useMemo(() => Object.fromEntries(result.papers.map((p) => [p.id, p])), [result.papers]);

  // Poll while the writer works; the run's SSE stream is closed by then.
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(() => {
      api.result(result.job_id).then(onResultChange).catch(() => {});
    }, 2000);
    return () => clearInterval(t);
  }, [running, result.job_id, onResultChange]);

  const start = async () => {
    setError(null);
    try {
      await api.startDraft(result.job_id, style);
      onResultChange({ ...result, draft: { status: 'running', stage: 'planning', style } });
    } catch (e) {
      setError(e.message);
    }
  };

  if (!result.extractions.length || result.status !== 'done') {
    return <p className="tab-empty">The review can be drafted once the research has finished and papers have been extracted.</p>;
  }

  if (!draft || draft.status === 'failed') {
    return (
      <section className="draft-intro">
        <h2>Draft a literature review</h2>
        <p>
          Ibid writes a literature-review section from these {result.extractions.length} papers. Every claim
          carries the exact sentence it rests on; a second model checks that the sentence really supports
          it, and anything it can’t support is removed and listed, not kept.
        </p>
        <div className="draft-start">
          <label className="filter">
            <span>Citation style</span>
            <select value={style} onChange={(e) => setStyle(e.target.value)}>
              <option value="apa">APA 7 (author–date)</option>
              <option value="ieee">IEEE (numbered)</option>
            </select>
          </label>
          <button className="btn btn-primary" onClick={start}>
            <PenLine size={15} aria-hidden="true" /> Write the review
          </button>
          <span className="hint">About a minute · roughly $0.10</span>
        </div>
        {draft?.status === 'failed' && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> The last attempt failed: {draft.error}</p>}
        {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}
      </section>
    );
  }

  if (running) {
    const current = STAGES.findIndex((s) => s.key === draft.stage);
    const log = (result.agent_trace || []).filter((t) => t.agent === 'writer').slice(-4);
    return (
      <section className="draft-intro" aria-live="polite">
        <h2>Writing the review…</h2>
        <ol className="steps draft-steps">
          {STAGES.map((s, i) => {
            const state = i < current ? 'done' : i === current ? 'active' : 'todo';
            return (
              <li key={s.key} className={`step ${state}`}>
                {state === 'done' && <Check size={14} strokeWidth={2.5} aria-hidden="true" />}
                {state === 'active' && <Loader2 size={14} className="spin" aria-hidden="true" />}
                {s.label}
              </li>
            );
          })}
        </ol>
        {log.length > 0 && <ul className="draft-log">{log.map((t, i) => <li key={i}>{t.detail}</li>)}</ul>}
      </section>
    );
  }

  const m = draft.metrics || {};
  const first = m.first_pass || {};
  const removed = draft.paragraphs.flatMap((p) => p.sentences.filter((s) => s.status === 'removed').map((s) => ({ ...s, heading: p.heading })));
  const refs = draft.references?.[style] || [];

  const select = (s) => {
    const byPaper = {};
    const passages = {};
    for (const e of s.evidence || []) {
      if (!e.verified || !papers[e.paper_id]) continue;
      (byPaper[e.paper_id] ||= []).push({ text: e.quote, kind: 'support' });
      if (e.passage) (passages[e.paper_id] ||= []).push(e.passage);
    }
    const items = s.citations.filter((c) => papers[c])
      .map((c) => ({ paper: papers[c], quotes: byPaper[c] || [], passages: passages[c] }));
    onSelect(`draft:${s.id}`, {
      label: STATUS_LABEL[s.status],
      value: s.note || (s.status === 'verified' ? `Supported by ${Object.values(byPaper).flat().length} verbatim quote(s)` : ''),
      items,
    });
  };

  return (
    <section className="draft">
      <div className="toolbar">
        <p className="draft-score">
          <Check size={15} strokeWidth={2.5} className="ok" aria-hidden="true" />
          <b>{m.verified}/{m.claims}</b> claims verified
          {m.weak > 0 && <span> · <b>{m.weak}</b> partly supported</span>}
          {m.removed > 0 && <span> · <b>{m.removed}</b> removed</span>}
          <span className="muted"> · first draft had {first.verified}/{first.claims} verified</span>
        </p>
        <div className="segmented" role="group" aria-label="Citation style">
          <button aria-pressed={style === 'apa'} onClick={() => setStyle('apa')}>APA</button>
          <button aria-pressed={style === 'ieee'} onClick={() => setStyle('ieee')}>IEEE</button>
        </div>
        <div className="toolbar-actions">
          <a className="btn" href={api.draftExportUrl(result.job_id, 'docx', style)}><Download size={15} aria-hidden="true" /> Word</a>
          <a className="btn" href={api.draftExportUrl(result.job_id, 'latex', style)}><Download size={15} aria-hidden="true" /> LaTeX</a>
          <a className="btn" href={api.draftExportUrl(result.job_id, 'md', style)}><Download size={15} aria-hidden="true" /> Markdown</a>
        </div>
      </div>

      <article className="doc">
        <h2 className="doc-title">{draft.title}</h2>
        <p className="doc-hint">Select any sentence to see the evidence behind it. A dotted underline marks a claim the checker found only partly supported.</p>
        {draft.paragraphs.map((p) => {
          const kept = p.sentences.filter((s) => s.status !== 'removed');
          if (!kept.length) return null;
          return (
            <section key={p.id} className="doc-para">
              <h3>{p.heading}</h3>
              <p>
                {kept.map((s) => {
                  const key = `draft:${s.id}`;
                  const marker = s.cite?.[style] ?? (s.citations.length ? `(${s.citations.join('; ')})` : '');
                  if (s.status === 'connective') return <span key={s.id} className="sent sent-connective">{s.text} </span>;
                  return (
                    <span key={s.id}>
                      {/* An inline span, not a <button>: buttons lay out as inline-blocks,
                          which would break the paragraph into one block per sentence. */}
                      <span role="button" tabIndex={0}
                            className={`sent sent-${s.status} ${selectedKey === key ? 'is-selected' : ''}`}
                            onClick={() => select(s)}
                            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(s); } }}
                            aria-pressed={selectedKey === key}
                            title={STATUS_LABEL[s.status]}>
                        {withMarker(s.text, marker)}
                      </span>{' '}
                    </span>
                  );
                })}
              </p>
            </section>
          );
        })}

        <section className="doc-refs">
          <h3>References</h3>
          <ol className={style === 'apa' ? 'refs-apa' : 'refs-ieee'}>
            {refs.map((r, i) => <li key={i}>{r}</li>)}
          </ol>
        </section>
      </article>

      {removed.length > 0 && (
        <section className="removed">
          <h3>Removed by the verifier <span className="count">{removed.length}</span></h3>
          <p className="muted">These sentences were written but couldn’t be supported by the papers, so they were left out of the review and every export.</p>
          <ol>
            {removed.map((s) => (
              <li key={s.id}><s>{s.text}</s> <span className="removed-why">{s.note}</span></li>
            ))}
          </ol>
        </section>
      )}

      <p className="draft-again">
        <button className="link" onClick={start}><RotateCcw size={14} aria-hidden="true" /> Write a new draft</button>
        {error && <span className="inline-error"> {error}</span>}
      </p>
    </section>
  );
}

/** Put the citation marker before the sentence's final punctuation. */
function withMarker(text, marker) {
  if (!marker) return text;
  const m = text.match(/^([\s\S]*?)([.!?]+)\s*$/);
  return m ? `${m[1]} ${marker}${m[2]}` : `${text} ${marker}`;
}
