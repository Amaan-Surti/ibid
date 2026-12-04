import { useEffect, useMemo, useState } from 'react';
import { BookOpen, ChevronDown, ChevronRight, CircleAlert, Loader2, Upload } from 'lucide-react';
import { api } from '../lib/api';
import { SOURCE_LABELS, domainLabel, extractionQuotes, formatAuthors } from '../lib/format';

export default function PapersTab({ result, onResultChange, selectedKey, onSelect }) {
  const [logOpen, setLogOpen] = useState(false);
  const [ftError, setFtError] = useState(null);
  const [uploading, setUploading] = useState(null);         // paper id
  const [uploadErr, setUploadErr] = useState({});           // paper id → message
  const job = result.fulltext_job;
  const fetching = job?.status === 'running';
  const done = result.status === 'done' || result.status === 'failed';
  const available = result.papers.filter((p) => p.fulltext?.status === 'available').length;

  // Poll while full text is being fetched; the run's live stream has closed.
  useEffect(() => {
    if (!fetching) return undefined;
    const t = setInterval(() => api.result(result.job_id).then(onResultChange).catch(() => {}), 2000);
    return () => clearInterval(t);
  }, [fetching, result.job_id, onResultChange]);

  const fetchFulltext = async () => {
    setFtError(null);
    try {
      await api.startFulltext(result.job_id);
      onResultChange({ ...result, fulltext_job: { status: 'running', done: 0, total: result.papers.length, found: 0 } });
    } catch (e) {
      setFtError(e.message);
    }
  };

  const upload = async (paper, file) => {
    if (!file) return;
    setUploading(paper.id);
    setUploadErr((m) => ({ ...m, [paper.id]: null }));
    try {
      await api.uploadPdf(result.job_id, paper.id, file);
      onResultChange(await api.result(result.job_id));
    } catch (e) {
      setUploadErr((m) => ({ ...m, [paper.id]: e.message }));
    } finally {
      setUploading(null);
    }
  };
  const extractions = useMemo(
    () => Object.fromEntries(result.extractions.map((e) => [e.paper_id, e])),
    [result.extractions],
  );
  const log = result.search_log || [];
  const s = result.screening;
  const sources = [...new Set(log.map((e) => e.source))];
  const failed = log.filter((e) => e.error);

  const select = (p) => {
    const ext = extractions[p.id];
    onSelect(`paper:${p.id}`, {
      label: ext ? 'Key finding' : 'Abstract',
      value: ext?.key_finding,
      items: [{ paper: p, quotes: ext ? extractionQuotes(ext) : [] }],
    });
  };

  if (result.papers.length === 0) {
    return <p className="tab-empty">{result.status === 'retrieving' || result.status === 'queued' ? 'Searching the databases…' : 'No papers were retrieved for this question.'}</p>;
  }

  return (
    <section className="papers-tab">
      <div className="search-summary">
        <p className="search-line">
          {result.domain && <span className="field">{domainLabel(result.domain)}</span>}
          <span>Searched {sources.map((x) => SOURCE_LABELS[x] || x).join(', ') || '—'}</span>
          {s && (
            <span className="funnel" aria-label="Screening counts">
              <b>{s.identified}</b> found <i>→</i> <b>{s.unique}</b> unique <i>→</i> <b>{s.screened}</b> screened <i>→</i> <b>{s.included}</b> kept
            </span>
          )}
          {log.length > 0 && (
            <button className="link" onClick={() => setLogOpen(!logOpen)} aria-expanded={logOpen}>
              {logOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
              Search log ({log.length} queries)
            </button>
          )}
        </p>
        {failed.length > 0 && (
          <p className="inline-error"><CircleAlert size={14} aria-hidden="true" /> {failed.length} search{failed.length > 1 ? 'es' : ''} failed ({failed.map((e) => SOURCE_LABELS[e.source] || e.source).join(', ')}); results come from the others.</p>
        )}
        {logOpen && (
          <table className="grid compact">
            <thead><tr><th>Source</th><th>Query</th><th className="num">Hits</th></tr></thead>
            <tbody>
              {log.map((e, i) => (
                <tr key={i}>
                  <td>{SOURCE_LABELS[e.source] || e.source}</td>
                  <td className="query">{e.query}</td>
                  <td className="num">{e.error ? <span className="fail">failed</span> : e.hits}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {done && result.extractions.length > 0 && (
        <div className="ft-bar">
          <BookOpen size={16} aria-hidden="true" />
          <span>
            <b>{available}</b> of {result.papers.length} papers have full text
            {available < result.papers.length && ' · the rest use their abstracts'}
          </span>
          {fetching ? (
            <span className="inline-status"><Loader2 size={14} className="spin" aria-hidden="true" />
              {job.stage === 'extracting' ? 'Re-extracting from full text…' : `Checking ${job.done}/${job.total} · ${job.found} found`}</span>
          ) : (
            <button className="btn" onClick={fetchFulltext}>Find open-access full text</button>
          )}
          {job?.status === 'done' && !fetching && (
            <span className="muted">Last check: {job.found} found, {job.deepened ?? 0} re-extracted.</span>
          )}
        </div>
      )}
      {ftError && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {ftError}</p>}

      <ol className="paper-list">
        {result.papers.map((p) => {
          const key = `paper:${p.id}`;
          const ext = extractions[p.id];
          return (
            <li key={p.id} className={selectedKey === key ? 'is-selected' : ''}>
              <button className="paper-row" onClick={() => select(p)} aria-pressed={selectedKey === key}>
                <span className="key">{p.id}</span>
                <span className="paper-main">
                  <span className="paper-title">{p.title}</span>
                  <span className="paper-meta">
                    {[formatAuthors(p.authors), p.year || 'n.d.', p.venue].filter(Boolean).join(' · ')}
                  </span>
                </span>
                <span className="paper-facts">
                  <span title="Citations">{p.citation_count != null ? `${p.citation_count.toLocaleString()} cites` : '—'}</span>
                  <span title="Relevance to your question, as screened">{Math.round((p.relevance_score || 0) * 100)}% relevant</span>
                  <span className="paper-src">{(p.sources || [p.source]).map((x) => SOURCE_LABELS[x] || x).join(' · ')}</span>
                  {!ext && result.extractions.length > 0 && <span className="muted">not extracted</span>}
                </span>
              </button>
              {done && (
                <div className="paper-ft">
                  {p.fulltext?.status === 'available' ? (
                    <span className="ft-ok">Full text · {p.fulltext.pages} {p.fulltext.sections ? 'sections' : 'pages'}{p.fulltext.source === 'upload' ? ' · your PDF' : ' · open access'}</span>
                  ) : (
                    <>
                      <span className="muted">{p.fulltext?.status === 'unavailable' ? 'No open-access copy' : 'Abstract only'}</span>
                      <label className={`link upload ${uploading ? 'is-busy' : ''}`}>
                        {uploading === p.id ? <Loader2 size={13} className="spin" aria-hidden="true" /> : <Upload size={13} aria-hidden="true" />}
                        {uploading === p.id ? 'Reading PDF…' : 'Upload PDF'}
                        <input type="file" accept="application/pdf" className="sr-only" disabled={!!uploading}
                               onChange={(e) => { upload(p, e.target.files[0]); e.target.value = ''; }} />
                      </label>
                    </>
                  )}
                  {uploadErr[p.id] && <span className="fail">{uploadErr[p.id]}</span>}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
