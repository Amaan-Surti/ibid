import { useMemo, useRef, useState } from 'react';
import { Check, CircleAlert, Download, FilePlus2, GitFork, Loader2, Search, X } from 'lucide-react';
import { api } from '../lib/api';
import { SOURCE_LABELS, formatAuthors, shortDate } from '../lib/format';
import PrismaDiagram, { downloadPrisma } from './PrismaDiagram';

const ORIGINS = ['Google Scholar', 'Journal or publisher website', 'Colleague or supervisor',
  'Citation searching', 'Conference proceedings', 'University library database', 'My own reading list'];
const EXCLUDE_REASONS = ['Wrong population', 'Wrong intervention or exposure', 'Wrong outcome',
  'Wrong study design', 'Not peer reviewed', 'Duplicate publication', 'Not relevant to the question'];
const SEARCHABLE = ['openalex', 'semantic_scholar', 'arxiv', 'pubmed', 'europepmc'];
const PAGE = 25;

export default function LibraryTab({ result, onResultChange, selectedKey, onSelect }) {
  const svgRef = useRef(null);
  const [panel, setPanel] = useState(null);              // 'add' | 'search' | null
  const [filter, setFilter] = useState('included');
  const [text, setText] = useState('');
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(null);                // lid being decided
  const [excluding, setExcluding] = useState(null);      // lid with the reason picker open
  const [error, setError] = useState(null);

  const job = result.library_job;
  const running = job?.status === 'running';
  const idle = !running && ['done', 'failed'].includes(result.status);
  const lib = result.library || [];

  const counts = useMemo(() => ({
    included: lib.filter((e) => e.status === 'included').length,
    excluded: lib.filter((e) => e.status === 'excluded').length,
    all: lib.length,
  }), [lib]);

  const rows = useMemo(() => {
    const q = text.trim().toLowerCase();
    return lib
      .filter((e) => filter === 'all' || e.status === filter)
      .filter((e) => !q || `${e.title} ${(e.authors || []).join(' ')} ${e.reason || ''}`.toLowerCase().includes(q))
      .sort((a, b) => (a.status === b.status ? (b.relevance_score || 0) - (a.relevance_score || 0) : a.status === 'included' ? -1 : 1));
  }, [lib, filter, text]);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const shown = rows.slice(page * PAGE, page * PAGE + PAGE);

  const refresh = async () => onResultChange(await api.result(result.job_id));

  const snowball = async () => {
    setError(null);
    try {
      onResultChange({ ...result, library_job: await api.snowball(result.job_id, 'both', 10) });
    } catch (e) { setError(e.message); }
  };

  const decide = async (entry, decision, reason = '') => {
    setBusy(entry.lid);
    setError(null);
    try {
      await api.decide(result.job_id, entry.lid, decision, reason);
      await refresh();
      setExcluding(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  };

  const open = async (entry) => {
    const key = `lib:${entry.lid}`;
    const full = await api.libraryEntry(result.job_id, entry.lid).catch(() => entry);
    const paper = result.papers.find((p) => p.id === entry.paper_id) || { ...full, id: entry.paper_id || entry.lid };
    onSelect(key, { label: entry.status === 'included' ? 'Included' : `Excluded · ${entry.reason || ''}`,
      value: null, items: [{ paper, quotes: [] }] });
  };

  return (
    <section className="library-tab">
      <div className="toolbar">
        <h2>Library</h2>
        <span className="muted">{counts.all} records · {counts.included} included</span>
        <div className="toolbar-actions">
          <button className="btn" onClick={() => setPanel(panel === 'add' ? null : 'add')} aria-expanded={panel === 'add'} disabled={!idle}>
            <FilePlus2 size={15} aria-hidden="true" /> Add papers
          </button>
          <button className="btn" onClick={() => setPanel(panel === 'search' ? null : 'search')} aria-expanded={panel === 'search'} disabled={!idle}>
            <Search size={15} aria-hidden="true" /> Search more
          </button>
          <button className="btn" onClick={snowball} disabled={!idle || !result.papers.length}
                  title="Find papers that your included papers cite, or that cite them">
            <GitFork size={15} aria-hidden="true" /> Citation search
          </button>
        </div>
      </div>

      <JobLine job={job} />
      {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}
      {panel === 'add' && <AddPanel jobId={result.job_id} onStarted={(j) => { setPanel(null); onResultChange({ ...result, library_job: j }); }} />}
      {panel === 'search' && <SearchPanel jobId={result.job_id} query={result.query}
                                          onStarted={(j) => { setPanel(null); onResultChange({ ...result, library_job: j }); }} />}

      {result.prisma && (
        <section className="prisma" aria-labelledby="prisma-h">
          <div className="toolbar">
            <h3 id="prisma-h">PRISMA 2020 flow diagram</h3>
            <span className="muted">Updates as you add papers or change decisions</span>
            <div className="toolbar-actions">
              <button className="btn" onClick={() => downloadPrisma(svgRef.current, 'svg', fileName(result))}><Download size={15} aria-hidden="true" /> SVG</button>
              <button className="btn" onClick={() => downloadPrisma(svgRef.current, 'png', fileName(result))}><Download size={15} aria-hidden="true" /> PNG</button>
            </div>
          </div>
          <div className="prisma-frame"><PrismaDiagram ref={svgRef} prisma={result.prisma} title={result.title} /></div>
          <Strategy prisma={result.prisma} />
        </section>
      )}

      <section aria-labelledby="records-h">
        <div className="toolbar">
          <h3 id="records-h">Records</h3>
          <div className="segmented" role="group" aria-label="Show records">
            {['included', 'excluded', 'all'].map((f) => (
              <button key={f} aria-pressed={filter === f} onClick={() => { setFilter(f); setPage(0); }}>
                {f[0].toUpperCase() + f.slice(1)} <span className="count">{counts[f]}</span>
              </button>
            ))}
          </div>
          <label className="filter">
            <span className="sr-only">Filter records</span>
            <input type="search" placeholder="Filter by title, author or reason" value={text} onChange={(e) => { setText(e.target.value); setPage(0); }} />
          </label>
        </div>

        <div className="table-scroll">
          <table className="grid lib-grid">
            <thead>
              <tr><th>Record</th><th className="hide-sm">Found via</th><th className="num">Relevance</th><th>Decision</th><th><span className="sr-only">Change</span></th></tr>
            </thead>
            <tbody>
              {shown.map((e) => (
                <tr key={e.lid} className={selectedKey === `lib:${e.lid}` ? 'is-selected' : ''}>
                  <td className="lib-title">
                    <button className="cell-btn" onClick={() => open(e)}>
                      {e.paper_id && <span className="key">{e.paper_id}</span>} {e.title}
                    </button>
                    <span className="paper-meta">{[formatAuthors(e.authors || []), e.year || 'n.d.', e.venue].filter(Boolean).join(' · ')}</span>
                  </td>
                  <td className="hide-sm lib-src">
                    {e.origin === 'other' ? e.origin_detail : (e.sources || []).map((s) => SOURCE_LABELS[s] || s).join(' · ')}
                  </td>
                  <td className="num">{e.relevance_score ? `${Math.round(e.relevance_score * 100)}%` : '—'}</td>
                  <td className="lib-decision">
                    <span className={e.status === 'included' ? 'ok' : 'muted'}>
                      {e.status === 'included' ? 'Included' : e.reason || 'Excluded'}
                    </span>
                    {e.decided_by === 'user' && <span className="lib-by">by you</span>}
                  </td>
                  <td className="lib-actions">
                    {busy === e.lid ? <Loader2 size={15} className="spin" aria-label="Saving" /> : e.status === 'included' ? (
                      excluding === e.lid ? (
                        <ExcludePicker onPick={(r) => decide(e, 'exclude', r)} onCancel={() => setExcluding(null)} />
                      ) : (
                        <button className="link" onClick={() => setExcluding(e.lid)} disabled={!idle}>Exclude</button>
                      )
                    ) : (
                      <button className="link" onClick={() => decide(e, 'include')} disabled={!idle}>Include</button>
                    )}
                  </td>
                </tr>
              ))}
              {!shown.length && <tr><td colSpan={5} className="muted">No records match.</td></tr>}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="pager">
            <button className="btn btn-quiet" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</button>
            <span className="muted">Page {page + 1} of {pages}</span>
            <button className="btn btn-quiet" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </section>
    </section>
  );
}

function fileName(result) {
  return `prisma-${(result.title || result.query).toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 40)}`;
}

function JobLine({ job }) {
  if (!job) return null;
  if (job.status === 'running') {
    return <p className="inline-status job-line"><Loader2 size={14} className="spin" aria-hidden="true" /> {job.label}…</p>;
  }
  if (job.status === 'failed') {
    return <p className="inline-error job-line"><CircleAlert size={14} aria-hidden="true" /> {job.label} failed: {job.error}</p>;
  }
  const r = job.result || {};
  const parts = [];
  if (r.added != null) parts.push(`${r.added} paper${r.added === 1 ? '' : 's'} added`);
  if (r.already) parts.push(`${r.already} already in the library`);
  if (r.title) parts.push(`“${r.title.slice(0, 60)}”`);
  return (
    <div className="job-line">
      <p className="ok"><Check size={14} aria-hidden="true" /> {parts.join(' · ') || 'Done'}.</p>
      {r.unresolved?.length > 0 && (
        <p className="muted">Couldn’t find {r.unresolved.length} in OpenAlex, Semantic Scholar or Crossref: {r.unresolved.slice(0, 3).map((u) => `“${u.slice(0, 50)}”`).join(', ')}{r.unresolved.length > 3 ? '…' : ''}. Check the DOI or add the PDF instead.</p>
      )}
    </div>
  );
}

function ExcludePicker({ onPick, onCancel }) {
  const [reason, setReason] = useState(EXCLUDE_REASONS[0]);
  return (
    <span className="exclude-picker">
      <select value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason for excluding">
        {EXCLUDE_REASONS.map((r) => <option key={r}>{r}</option>)}
      </select>
      <button className="btn" onClick={() => onPick(reason)}>Exclude</button>
      <button className="icon-btn" onClick={onCancel} aria-label="Cancel"><X size={14} /></button>
    </span>
  );
}

function OriginField({ value, onChange }) {
  const custom = !ORIGINS.includes(value);
  return (
    <label>
      Where you found it
      <select value={custom ? 'Other' : value} onChange={(e) => onChange(e.target.value === 'Other' ? '' : e.target.value)}>
        {ORIGINS.map((o) => <option key={o}>{o}</option>)}
        <option>Other</option>
      </select>
      {custom && <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="Say where" maxLength={80} />}
    </label>
  );
}

function AddPanel({ jobId, onStarted }) {
  const [text, setText] = useState('');
  const [origin, setOrigin] = useState(ORIGINS[0]);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);

  const run = async (fn) => {
    setSending(true);
    setError(null);
    try { onStarted(await fn()); } catch (e) { setError(e.message); } finally { setSending(false); }
  };

  return (
    <div className="add-column lib-panel">
      <label className="grow">
        DOIs, titles, a reference list, BibTeX or RIS <em>one paper per line, or paste a whole reference list</em>
        <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)}
                  placeholder={'10.1038/s41586-021-03819-2\nAttention is all you need\n[3] Smith J, et al. Title of the paper. Journal. 2020.'} />
      </label>
      <OriginField value={origin} onChange={setOrigin} />
      <div className="add-column-actions">
        <button className="btn btn-primary" disabled={sending || text.trim().length < 3 || !origin.trim()}
                onClick={() => run(() => api.addPapers(jobId, text, origin))}>
          {sending ? <Loader2 size={15} className="spin" aria-hidden="true" /> : null} Add to library
        </button>
        <label className={`btn ${sending ? 'is-busy' : ''}`}>
          Add a PDF
          <input type="file" accept="application/pdf" className="sr-only" disabled={sending || !origin.trim()}
                 onChange={(e) => { const f = e.target.files[0]; e.target.value = ''; if (f) run(() => api.addPdf(jobId, f, origin)); }} />
        </label>
      </div>
      <p className="suggest">Added papers are included as your decision and counted under “other methods” in the PRISMA diagram. Ibid looks each one up in OpenAlex, Semantic Scholar and Crossref.</p>
      {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}
    </div>
  );
}

function SearchPanel({ jobId, query, onStarted }) {
  const [queries, setQueries] = useState('');
  const [sources, setSources] = useState(['openalex', 'semantic_scholar']);
  const [maxNew, setMaxNew] = useState(10);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const list = queries.split('\n').map((q) => q.trim()).filter(Boolean);

  const toggle = (s) => setSources((cur) => (cur.includes(s) ? cur.filter((x) => x !== s) : [...cur, s]));
  const go = async () => {
    setSending(true);
    setError(null);
    try { onStarted(await api.searchMore(jobId, list, sources, maxNew)); } catch (e) { setError(e.message); } finally { setSending(false); }
  };

  return (
    <div className="add-column lib-panel">
      <label className="grow">
        Keywords <em>one search per line (up to 8)</em>
        <textarea rows={3} value={queries} onChange={(e) => setQueries(e.target.value)} placeholder={`e.g. ${query.split(' ').slice(0, 5).join(' ')} randomized trial`} />
      </label>
      <fieldset className="lib-sources">
        <legend>Sources</legend>
        {SEARCHABLE.map((s) => (
          <label key={s} className="check">
            <input type="checkbox" checked={sources.includes(s)} onChange={() => toggle(s)} /> {SOURCE_LABELS[s] || s}
          </label>
        ))}
      </fieldset>
      <label>
        New papers to include, at most
        <input type="number" min={1} max={100} value={maxNew} onChange={(e) => setMaxNew(Math.max(1, Math.min(100, Number(e.target.value) || 1)))} />
      </label>
      <div className="add-column-actions">
        <button className="btn btn-primary" onClick={go} disabled={sending || !list.length || !sources.length || list.length > 8}>
          {sending ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <Search size={15} aria-hidden="true" />} Search
        </button>
      </div>
      <p className="suggest">Results already in your library are skipped. New ones are screened against your question, and only those that pass are included, up to your limit.</p>
      {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}
    </div>
  );
}

function Strategy({ prisma }) {
  const searches = (prisma.searches || []).filter((s) => s.kind === 'initial' || s.kind === 'extra' || s.kind === 'snowball');
  if (!searches.length) return null;
  const c = prisma.criteria || {};
  return (
    <details className="strategy">
      <summary>Search strategy ({searches.length} search{searches.length === 1 ? '' : 'es'}) · for your methods section</summary>
      {(c.year_from || c.year_to || c.notes) && (
        <p className="muted">Criteria: {[c.year_from || c.year_to ? `published ${c.year_from || '…'}–${c.year_to || 'now'}` : null, c.notes].filter(Boolean).join(' · ')}</p>
      )}
      <table className="grid compact">
        <thead><tr><th>Date</th><th>Search</th><th>Sources</th><th>Queries</th><th className="num">Hits</th><th className="num">Included</th></tr></thead>
        <tbody>
          {searches.map((s) => (
            <tr key={s.id}>
              <td>{shortDate(s.created_at)}</td>
              <td>{s.label}</td>
              <td>{Object.entries(s.by_source || {}).map(([k, n]) => `${SOURCE_LABELS[k] || k} ${n}`).join(' · ')}</td>
              <td className="query">{(s.queries || []).join(' | ')}</td>
              <td className="num">{Object.values(s.by_source || {}).reduce((a, b) => a + b, 0)}</td>
              <td className="num">{s.included ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
