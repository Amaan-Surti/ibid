import { useMemo, useState } from 'react';
import { Check, CircleAlert, CircleDashed, X } from 'lucide-react';
import { extractionQuotes, money } from '../lib/format';

const STAGES = ['retrieval', 'extraction', 'synthesis'];
const STAGE_LABEL = { retrieval: 'Search & screen', extraction: 'Extraction', synthesis: 'Synthesis' };

export default function CriticTab({ result, selectedKey, onSelect }) {
  const [problemsOnly, setProblemsOnly] = useState(true);
  const m = result.metrics || {};
  const papers = useMemo(() => Object.fromEntries(result.papers.map((p) => [p.id, p])), [result.papers]);
  const exts = useMemo(() => Object.fromEntries(result.extractions.map((e) => [e.paper_id, e])), [result.extractions]);

  const log = result.critic_log || [];
  const problems = log.filter((c) => !c.passed || c.issue_type === 'critic_unavailable');
  const shown = problemsOnly ? problems : log;

  return (
    <section className="critic-tab">
      <div className="toolbar">
        <h2>Verification <span className="count">{log.length} checks · {problems.length} raised</span></h2>
      </div>

      <table className="grid compact stage-table">
        <thead>
          <tr><th>Stage</th><th className="num">Attempts</th><th className="num">Issues, first try</th><th className="num">Issues, final</th><th>Outcome</th></tr>
        </thead>
        <tbody>
          {STAGES.filter((s) => m.stages?.[s]).map((s) => {
            const st = m.stages[s];
            return (
              <tr key={s}>
                <td>{STAGE_LABEL[s]}</td>
                <td className="num">{st.attempts}</td>
                <td className="num">{st.issues_first_attempt}</td>
                <td className="num">{st.issues_final_attempt}</td>
                <td>{st.resolved
                  ? <span className="ok"><Check size={14} strokeWidth={2.5} aria-hidden="true" /> Passed{st.attempts > 1 ? ' after correction' : ''}</span>
                  : <span className="fail"><CircleAlert size={14} aria-hidden="true" /> Unresolved — shown below</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <p className="run-totals">
        <span><b>{m.llm_calls ?? 0}</b> model calls</span>
        <span><b>{((m.tokens_in || 0) / 1000).toFixed(1)}k</b> in / <b>{((m.tokens_out || 0) / 1000).toFixed(1)}k</b> out tokens</span>
        <span><b>{money(m.cost_usd || 0)}</b> cost</span>
        <span><b>{m.quote_checks_failed ?? 0}</b> unverified quotes</span>
        <span><b>{m.invalid_citations ?? 0}</b> fabricated citations caught</span>
      </p>

      <div className="segmented" role="group" aria-label="Show">
        <button aria-pressed={problemsOnly} onClick={() => setProblemsOnly(true)}>Issues raised ({problems.length})</button>
        <button aria-pressed={!problemsOnly} onClick={() => setProblemsOnly(false)}>All checks ({log.length})</button>
      </div>

      {shown.length === 0 && <p className="tab-empty">No issues were raised. Every stage passed on its first check.</p>}

      <ol className="critiques">
        {shown.map((c, i) => {
          const paper = papers[c.target_record_id];
          const key = `crit:${c.id || i}`;
          const unavailable = c.issue_type === 'critic_unavailable';
          const Icon = unavailable ? CircleDashed : c.passed ? Check : X;
          const open = () =>
            paper && onSelect(key, {
              label: `Critic · ${c.issue_type.replace(/_/g, ' ')}`,
              value: c.detail,
              items: [{ paper, quotes: exts[paper.id] ? extractionQuotes(exts[paper.id]) : [] }],
            });
          return (
            <li key={key} className={`critique ${unavailable ? 'unverified' : c.passed ? 'passed' : 'failed'} ${selectedKey === key ? 'is-selected' : ''}`}>
              <Icon size={16} strokeWidth={2.25} aria-label={unavailable ? 'Unverified' : c.passed ? 'Passed' : 'Issue'} />
              <div>
                <p className="critique-meta">
                  <span>{STAGE_LABEL[c.target_agent] || c.target_agent}</span>
                  {c.issue_type !== 'none' && <span className="issue">{c.issue_type.replace(/_/g, ' ')}</span>}
                  <span>{c.checker === 'deterministic' ? 'code check' : 'critic model'}</span>
                  {c.attempt > 1 && <span>attempt {c.attempt}</span>}
                  {c.target_record_id && c.target_record_id !== 'overall' && (
                    paper
                      ? <button className="key link-key" onClick={open}>{c.target_record_id}</button>
                      : <span className="key">{c.target_record_id}</span>
                  )}
                </p>
                <p className="critique-detail">{c.detail}</p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
