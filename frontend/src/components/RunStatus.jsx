import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, ChevronRight, CircleAlert, Loader2, RotateCcw } from 'lucide-react';

const STEPS = [
  { key: 'retrieval', label: 'Search & screen' },
  { key: 'extraction', label: 'Extract & verify' },
  { key: 'synthesis', label: 'Synthesise' },
];

/**
 * A one-line strip of the three pipeline stages and an activity log that is
 * open while a run is live and folded away once it finishes.
 */
export default function RunStatus({ live, stage, status, events, startedAt }) {
  const [open, setOpen] = useState(live);
  const listRef = useRef(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => { setOpen(live); }, [live]);
  useEffect(() => {
    if (!live) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);
  useEffect(() => {
    if (open && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [events, open]);

  const current = STEPS.findIndex((s) => s.key === stage);
  const finished = status === 'done';
  const failed = status === 'failed';
  const trace = events.filter((e) => e.trace).map((e) => e.trace);
  const last = trace[trace.length - 1];
  const elapsed = startedAt ? Math.max(0, Math.round((now - startedAt) / 1000)) : null;

  return (
    <div className={`run-status ${live ? 'is-live' : ''}`}>
      <div className="run-strip">
        <ol className="steps" aria-label="Pipeline progress">
          {STEPS.map((s, i) => {
            const state = finished || i < current ? 'done' : i === current ? (failed ? 'failed' : 'active') : 'todo';
            return (
              <li key={s.key} className={`step ${state}`} aria-current={state === 'active' ? 'step' : undefined}>
                {state === 'done' && <Check size={14} strokeWidth={2.5} aria-hidden="true" />}
                {state === 'active' && <Loader2 size={14} className="spin" aria-hidden="true" />}
                {state === 'failed' && <CircleAlert size={14} aria-hidden="true" />}
                {s.label}
                {state === 'active' && status === 'critiquing' && <span className="step-sub">critic checking</span>}
              </li>
            );
          })}
        </ol>
        {live && last && <p className="run-now" aria-live="polite">{last.detail || last.event}</p>}
        {live && elapsed != null && <span className="run-clock">{elapsed}s</span>}
        {trace.length > 0 && (
          <button className="link" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            Activity ({trace.length})
          </button>
        )}
      </div>

      {open && trace.length > 0 && (
        <ol className="activity" ref={listRef}>
          {trace.map((t, i) => (
            <li key={i} className={`act act-${t.status}`}>
              <time>{formatTime(t.timestamp)}</time>
              <span className="act-agent">{t.agent}</span>
              <span className="act-text">
                {t.status === 'retrying' && <RotateCcw size={12} aria-hidden="true" />} {t.detail || t.event}
              </span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function formatTime(ts) {
  try {
    return new Date(ts).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return '';
  }
}
