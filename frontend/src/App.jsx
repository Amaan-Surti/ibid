import { useCallback, useEffect, useMemo, useState } from 'react';
import { CircleAlert, PanelLeftClose, PanelLeftOpen, PanelRightOpen, Plus } from 'lucide-react';
import { useSSE } from './hooks/useSSE';
import { api } from './lib/api';
import { domainLabel, extractionQuotes, money } from './lib/format';
import Home from './components/Home';
import Sidebar from './components/Sidebar';
import ThemeSwitch from './components/ThemeSwitch';
import RunStatus from './components/RunStatus';
import PapersTab from './components/PapersTab';
import LibraryTab from './components/LibraryTab';
import TableTab from './components/TableTab';
import SynthesisTab from './components/SynthesisTab';
import CriticTab from './components/CriticTab';
import ManuscriptTab from './components/ManuscriptTab';
import SourcePane from './components/SourcePane';

const TABS = [
  { key: 'table', label: 'Table' },
  { key: 'papers', label: 'Papers' },
  { key: 'library', label: 'Library & PRISMA' },
  { key: 'synthesis', label: 'Synthesis' },
  { key: 'critic', label: 'Critic log' },
  { key: 'manuscript', label: 'Manuscript' },
];
const TAB_KEYS = TABS.map((t) => t.key);

/** URL state: "/" is home, "/?run=<id>&tab=<tab>" is a research run. */
function readUrl() {
  const q = new URLSearchParams(window.location.search);
  const tab = q.get('tab');
  const t = tab === 'draft' ? 'manuscript' : tab;          // old links to the Draft tab
  return { run: q.get('run'), tab: TAB_KEYS.includes(t) ? t : null };
}
function writeUrl(run, tab, push) {
  const url = run ? `?run=${encodeURIComponent(run)}${tab ? `&tab=${tab}` : ''}` : window.location.pathname;
  if (url === `${window.location.search}` || (!run && !window.location.search)) return;
  window.history[push ? 'pushState' : 'replaceState']({}, '', url);
}

export default function App() {
  const [view, setView] = useState('home');
  const [jobId, setJobId] = useState(null);
  const [result, setResult] = useState(null);
  const [live, setLive] = useState(false);
  const [startedAt, setStartedAt] = useState(null);
  const [tab, setTab] = useState('papers');
  const [selection, setSelection] = useState(null);       // { key, value: {label, value, items} }
  const [history, setHistory] = useState([]);
  const [historyError, setHistoryError] = useState(null);
  const [railOpen, setRailOpen] = useState(() => {
    if (window.matchMedia('(max-width: 960px)').matches) return false;
    try { return localStorage.getItem('ibid.rail') !== 'closed'; } catch { return true; }
  });
  const [themePref, setThemePref] = useState(() => {
    try { return localStorage.getItem('ibid.theme') || 'system'; } catch { return 'system'; }
  });
  const [sourceOpen, setSourceOpen] = useState(() => {
    try { return localStorage.getItem('ibid.source') !== 'closed'; } catch { return true; }
  });
  const toggleSource = (open) => {
    setSourceOpen(open);
    try { localStorage.setItem('ibid.source', open ? 'open' : 'closed'); } catch { /* storage blocked */ }
  };
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState(null);
  const { events, isDone, error: streamError, connect, disconnect } = useSSE();

  // Light, dark, or follow the system (and keep following it if it changes).
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      const t = themePref === 'system' ? (mq.matches ? 'dark' : 'light') : themePref;
      document.documentElement.dataset.theme = t;
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', t === 'dark' ? '#0a0a0a' : '#ffffff');
    };
    apply();
    try { localStorage.setItem('ibid.theme', themePref); } catch { /* storage blocked */ }
    mq.addEventListener('change', apply);
    return () => mq.removeEventListener('change', apply);
  }, [themePref]);

  const refreshHistory = useCallback(() => {
    api.history().then((h) => { setHistory(h); setHistoryError(null); })
      .catch((e) => setHistoryError(`${e.message}. Is the Ibid server running?`));
  }, []);
  useEffect(() => { refreshHistory(); }, [refreshHistory]);

  const goHome = useCallback((push = true) => {
    disconnect();
    setView('home');
    setLive(false);
    setSelection(null);
    refreshHistory();
    if (push) writeUrl(null, null, true);
  }, [disconnect, refreshHistory]);

  const begin = (job_id) => {
    setJobId(job_id);
    setResult(null);
    setSelection(null);
    setTab('papers');
    setLive(true);
    setStartedAt(Date.now());
    setView('run');
    writeUrl(job_id, 'papers', true);
    connect(job_id);
    refreshHistory();
  };

  const importProject = async (data) => {
    setStarting(true);
    setError(null);
    try {
      const { job_id } = await api.importProject(data);
      begin(job_id);
    } catch (e) {
      setError(`Couldn’t import your files: ${e.message}`);
    } finally {
      setStarting(false);
    }
  };

  const rename = async (id, title) => {
    await api.rename(id, title);
    if (id === jobId) setResult((r) => r && { ...r, title });
    refreshHistory();
  };

  const removeProject = async (id) => {
    await api.remove(id);
    if (id === jobId && view === 'run') goHome();
    refreshHistory();
  };

  const ask = async (query, opts) => {
    setStarting(true);
    setError(null);
    try {
      const { job_id } = await api.start(query, opts);
      refreshHistory();
      setJobId(job_id);
      setResult(null);
      setSelection(null);
      setTab('papers');
      setLive(true);
      setStartedAt(Date.now());
      setView('run');
      writeUrl(job_id, 'papers', true);
      connect(job_id);
    } catch (e) {
      setError(`Couldn’t start the research: ${e.message}. Is the Ibid server running?`);
    } finally {
      setStarting(false);
    }
  };

  const open = useCallback(async (id, { push = true, tab: wanted = null } = {}) => {
    try {
      const data = await api.result(id);
      disconnect();
      const t = wanted || (data.extractions?.length ? 'table' : 'papers');
      setJobId(id);
      setResult(data);
      setSelection(null);
      setTab(t);
      setView('run');
      writeUrl(id, t, push);
      const running = !['done', 'failed'].includes(data.status);
      setLive(running);
      if (running) connect(id);              // a shared link to a run still in progress
    } catch (e) {
      setError(`Couldn’t open that research: ${e.message}`);
      goHome(false);
    }
  }, [connect, disconnect, goHome]);

  // Deep links and the browser's Back/Forward buttons.
  useEffect(() => {
    const sync = () => {
      const { run, tab: t } = readUrl();
      if (run) open(run, { push: false, tab: t });
      else goHome(false);
    };
    const { run } = readUrl();
    if (run) sync();
    window.addEventListener('popstate', sync);
    return () => window.removeEventListener('popstate', sync);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const switchTab = (t) => {
    setTab(t);
    writeUrl(jobId, t, false);
  };

  // While live, re-fetch whenever the pipeline's counts or stage change, so
  // papers and extractions appear as they are produced.
  const latest = events[events.length - 1];
  const progressKey = latest
    ? `${latest.papers_count}-${latest.extractions_count}-${latest.critiques_count}-${latest.stage}`
    : '';
  const finished = isDone || Boolean(streamError);

  useEffect(() => {
    if (!live || !jobId || (!progressKey && !finished)) return undefined;
    let cancelled = false;
    api.result(jobId).then((d) => { if (!cancelled) setResult(d); }).catch(() => {});
    return () => { cancelled = true; };
  }, [live, jobId, progressKey, finished]);

  useEffect(() => {
    if (live && finished) {
      // One last fetch for the final state; the live re-fetch above stops
      // as soon as the run is marked finished, so it can't be relied on.
      api.result(jobId).then(setResult).catch(() => {}).finally(() => {
        setLive(false);
        refreshHistory();
        setTab((t) => (t === 'papers' ? 'table' : t));
      });
    }
  }, [live, finished, jobId, refreshHistory]);

  // Library tasks (extra searches, added papers, synthesis refresh) run in the
  // background after the run's stream has closed: poll until they finish.
  const libraryRunning = result?.library_job?.status === 'running';
  useEffect(() => {
    if (!libraryRunning || !jobId) return undefined;
    const t = setInterval(() => api.result(jobId).then(setResult).catch(() => {}), 2000);
    return () => clearInterval(t);
  }, [libraryRunning, jobId]);

  // Never leave the Source pane blank: while a run is live, show the newest
  // verified extraction; afterwards, the first row of the table.
  const autoSelection = useMemo(() => {
    const exts = result?.extractions || [];
    if (!exts.length) return null;
    const ext = live ? exts[exts.length - 1] : exts[0];
    const paper = result.papers.find((p) => p.id === ext.paper_id);
    if (!paper) return null;
    return {
      key: `auto:${ext.paper_id}:${live}`,
      value: {
        note: live ? 'Latest extraction' : 'First paper · select any row, cell or claim',
        label: 'Key finding',
        value: ext.key_finding,
        items: [{ paper, quotes: extractionQuotes(ext) }],
      },
    };
  }, [result, live]);
  const shown = selection || autoSelection;

  // A paper changed (e.g. a chat answer): update it in the results and in the
  // open selection, which holds its own copy of the paper.
  const updatePaper = useCallback((paper) => {
    setResult((r) => r && { ...r, papers: r.papers.map((p) => (p.id === paper.id ? paper : p)) });
    setSelection((s) => s && { ...s, value: { ...s.value,
      items: s.value.items.map((it) => (it.paper.id === paper.id ? { ...it, paper } : it)) } });
  }, []);

  const readFull = useCallback(async (paperId) => {
    try {
      const j = await api.readFull(jobId, paperId);
      setResult((r) => r && { ...r, library_job: j });
    } catch (e) {
      setResult((r) => r && { ...r, library_job: { status: 'failed', kind: 'read', label: `Reading ${paperId}`, error: e.message } });
    }
  }, [jobId]);

  // Show one paper (with its extraction's quotes) in the source pane.
  const pickPaper = useCallback((id) => {
    const paper = result?.papers.find((p) => p.id === id);
    if (!paper) return;
    const ext = result.extractions.find((e) => e.paper_id === id);
    setSelection({ key: `paper:${id}`, value: { label: ext ? 'Key finding' : 'Abstract', value: ext?.key_finding,
      items: [{ paper, quotes: ext ? extractionQuotes(ext) : [] }] } });
  }, [result]);

  const select = useCallback((key, value) => {
    setSelection((cur) => (cur?.key === key ? null : { key, value }));
  }, []);

  const toggleRail = () => setRailOpen((o) => {
    try { localStorage.setItem('ibid.rail', o ? 'closed' : 'open'); } catch { /* storage blocked */ }
    return !o;
  });
  const narrow = () => window.matchMedia('(max-width: 960px)').matches;
  const rail = railOpen && (
    <Sidebar projects={history} activeId={view === 'run' ? jobId : null} error={historyError}
             onOpen={(id) => { if (narrow()) setRailOpen(false); open(id); }}
             onNew={() => { if (narrow()) setRailOpen(false); goHome(); }}
             onRename={rename} onDelete={removeProject}
             onClose={narrow() ? () => setRailOpen(false) : null} />
  );
  const frame = (main) => (
    <div className="app">
      <TopBar onHome={() => goHome()} result={view === 'run' ? result : null} live={live}
              railOpen={railOpen} onToggleRail={toggleRail} onNew={() => goHome()}
              theme={themePref} onTheme={setThemePref} />
      <div className={`shell${railOpen ? ' rail-open' : ''}`}>
        {rail}
        {railOpen && <div className="rail-scrim" onClick={() => setRailOpen(false)} aria-hidden="true" />}
        <div className="shell-main">{main}</div>
      </div>
    </div>
  );

  if (view === 'home') {
    return frame(
      <Home onAsk={ask} onImport={importProject} starting={starting} error={error}
            firstVisit={!historyError && history.length === 0} />,
    );
  }

  const status = live ? (latest?.status || 'queued') : result?.status;
  const stage = live ? latest?.stage : result?.stage;
  const failure = status === 'failed'
    ? [...(result?.agent_trace || [])].reverse().find((t) => t.event === 'pipeline_failed')?.detail
      || streamError || 'The run stopped before it finished.'
    : null;
  const unresolved = (result?.agent_trace || []).filter((t) => t.event === 'unresolved_critique');
  const counts = {
    papers: result?.papers?.length,
    library: result?.library?.length || undefined,
    table: result?.extractions?.length,
    critic: (result?.critic_log || []).filter((c) => !c.passed).length || undefined,
  };
  const traceEvents = live ? events : (result?.agent_trace || []).map((trace) => ({ trace }));

  return frame(
      <div className={`workspace${sourceOpen ? '' : ' no-source'}`}>
        <div className="work-main">
          <RunStatus live={live} stage={stage} status={status} events={traceEvents} startedAt={startedAt} />

          {failure && <p className="banner banner-fail" role="alert"><CircleAlert size={16} aria-hidden="true" /> {failure}</p>}
          {!failure && !live && unresolved.length > 0 && (
            <p className="banner banner-warn">
              <CircleAlert size={16} aria-hidden="true" />
              {unresolved.length} stage{unresolved.length > 1 ? 's' : ''} finished with issues the critic couldn’t resolve. They’re listed in the Critic log.
            </p>
          )}

          <nav className="tabs" role="tablist" aria-label="Results">
            {TABS.map((t) => (
              <button key={t.key} role="tab" aria-selected={tab === t.key} className="tab" onClick={() => switchTab(t.key)}>
                {t.label}
                {counts[t.key] != null && <span className="tab-count">{counts[t.key]}</span>}
              </button>
            ))}
          </nav>

          <div className="tab-panel" role="tabpanel">
            {!result && <p className="tab-empty">Planning the search…</p>}
            {result && tab === 'papers' && <PapersTab result={result} onResultChange={setResult} selectedKey={selection?.key} onSelect={select} />}
            {result && tab === 'table' && <TableTab result={result} onResultChange={setResult} selectedKey={selection?.key} onSelect={select} />}
            {result && tab === 'library' && <LibraryTab result={result} onResultChange={setResult} selectedKey={selection?.key} onSelect={select} />}
            {result && tab === 'synthesis' && <SynthesisTab result={result} onResultChange={setResult} selectedKey={selection?.key} onSelect={select} />}
            {result && tab === 'critic' && <CriticTab result={result} selectedKey={selection?.key} onSelect={select} />}
            {result && tab === 'manuscript' && <ManuscriptTab result={result} onResultChange={setResult} selectedKey={selection?.key} onSelect={select} />}
          </div>
        </div>

        {!sourceOpen ? (
          <div className="source-rail">
            <button className="icon-btn" onClick={() => toggleSource(true)} aria-label="Show the source pane" title="Show the source pane"><PanelRightOpen size={16} /></button>
          </div>
        ) : <SourcePane selection={shown?.value} selectionKey={shown?.key} explicit={Boolean(selection)}
                    jobId={jobId} canChat={!live && result?.status === 'done'} onPaperChange={updatePaper}
                    extractions={result?.extractions} libraryJob={result?.library_job} onReadFull={readFull}
                    papers={result?.papers || []} onPick={pickPaper} onCollapse={() => toggleSource(false)} />}
      </div>,
  );
}

function TopBar({ onHome, result, live, railOpen, onToggleRail, onNew, theme, onTheme }) {
  return (
    <header className="spine">
      <button className="spine-icon" onClick={onToggleRail} aria-label={railOpen ? 'Hide projects' : 'Show projects'}
              aria-expanded={railOpen} title={railOpen ? 'Hide projects' : 'Show projects'}>
        {railOpen ? <PanelLeftClose size={18} /> : <PanelLeftOpen size={18} />}
      </button>
      {!railOpen && (
        <button className="spine-icon" onClick={onNew} aria-label="New project" title="New project"><Plus size={18} /></button>
      )}
      <button className="wordmark" onClick={onHome} aria-label="Ibid, new project">
        <span className="wordmark-ink">ibid.</span>
      </button>
      {result && (
        <div className="spine-q">
          <span className="spine-question" title={result.query}>{result.title || result.query}</span>
          <span className="spine-meta">
            {[domainLabel(result.domain), result.papers?.length ? `${result.papers.length} papers` : null,
              result.metrics ? money(result.metrics.cost_usd) : null, live ? 'running' : null].filter(Boolean).join(' · ')}
          </span>
        </div>
      )}
      <div className="spine-actions"><ThemeSwitch value={theme} onChange={onTheme} /></div>
    </header>
  );
}
