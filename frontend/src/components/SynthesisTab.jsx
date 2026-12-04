import { useMemo, useState } from 'react';
import { CircleAlert, Loader2, RefreshCw } from 'lucide-react';
import { api } from '../lib/api';
import { extractionQuotes } from '../lib/format';

/** The library changed since the synthesis was written: offer to rewrite it. */
function StaleBanner({ result, onResultChange }) {
  const [error, setError] = useState(null);
  const job = result.library_job;
  if (job?.kind === 'synthesis' && job.status === 'running') {
    return <p className="banner banner-warn"><Loader2 size={16} className="spin" aria-hidden="true" /> Rewriting the synthesis and checking it with the critic…</p>;
  }
  if (!result.stale?.synthesis) return null;
  const refresh = async () => {
    setError(null);
    try {
      const j = await api.refreshSynthesis(result.job_id);
      onResultChange({ ...result, library_job: j });
    } catch (e) { setError(e.message); }
  };
  return (
    <p className="banner banner-warn">
      <CircleAlert size={16} aria-hidden="true" />
      Papers were added or removed since this synthesis was written.
      <button className="btn" onClick={refresh} disabled={job?.status === 'running'}><RefreshCw size={14} aria-hidden="true" /> Refresh synthesis</button>
      {error && <span className="fail">{error}</span>}
    </p>
  );
}

export default function SynthesisTab({ result, onResultChange, selectedKey, onSelect }) {
  const syn = result.synthesis;
  const papers = useMemo(() => Object.fromEntries(result.papers.map((p) => [p.id, p])), [result.papers]);
  const exts = useMemo(() => Object.fromEntries(result.extractions.map((e) => [e.paper_id, e])), [result.extractions]);

  if (!syn) {
    return <p className="tab-empty">The synthesis is written after every paper has been extracted and checked.</p>;
  }

  const select = (key, claim) =>
    onSelect(key, {
      label: claim.category === 'controversy' ? 'Controversy' : 'Consensus',
      value: claim.claim,
      items: claim.supporting_paper_ids
        .filter((id) => papers[id])
        .map((id) => ({ paper: papers[id], quotes: exts[id] ? extractionQuotes(exts[id]) : [] })),
    });

  const groups = [
    { title: 'Where studies agree', claims: syn.consensus_findings, kind: 'consensus' },
    { title: 'Where studies disagree', claims: syn.controversies, kind: 'controversy' },
  ];

  return (
    <section className="synthesis-tab">
      <StaleBanner result={result} onResultChange={onResultChange} />
      {syn.summary && <p className="syn-summary">{syn.summary}</p>}

      {syn.invalid_citations?.length > 0 && (
        <p className="inline-error" role="status">
          <CircleAlert size={14} aria-hidden="true" />
          The model cited {new Set(syn.invalid_citations).size} paper id(s) that aren’t in this set
          ({[...new Set(syn.invalid_citations)].join(', ')}). They were removed below and reported to the critic.
        </p>
      )}

      {groups.map((g) => (
        <div key={g.kind} className="claim-group">
          <h2>{g.title} <span className="count">{g.claims.length}</span></h2>
          {g.claims.length === 0 && <p className="muted">None identified.</p>}
          <ol className="claims">
            {g.claims.map((c, i) => {
              const key = `${g.kind}:${i}`;
              return (
                <li key={key} className={selectedKey === key ? 'is-selected' : ''}>
                  <button className="claim" onClick={() => select(key, c)} aria-pressed={selectedKey === key}>
                    <span className="claim-text">{c.claim}</span>
                    <span className="claim-cites">
                      {c.supporting_paper_ids.map((id) => (
                        <span key={id} className="key" title={papers[id]?.title}>{id}</span>
                      ))}
                      <span className="muted">· confidence {Math.round((c.confidence || 0) * 100)}%</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </section>
  );
}
