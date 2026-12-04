import { useRef, useState } from 'react';
import { ArrowRight, Check, FileText, Loader2, Upload, X } from 'lucide-react';
import { segments } from '../lib/highlight';

const EXAMPLES = [
  'Does retrieval-augmented generation reduce hallucinations in LLMs?',
  'Is intermittent fasting more effective than continuous calorie restriction for weight loss in adults?',
  'Do minimum wage increases reduce employment among low-wage workers?',
];

export const SIZES = [
  { key: 'quick', label: 'Quick scan', detail: 'up to 20 papers · ~2 min' },
  { key: 'standard', label: 'Standard review', detail: 'up to 35 papers · ~4 min' },
  { key: 'comprehensive', label: 'Comprehensive', detail: 'up to 80 papers · ~8 min' },
];

/**
 * The start screen: a blank page waiting for a question. Past projects live
 * in the sidebar, so this page only starts new work, by a question or from
 * the researcher's own manuscript, references and PDFs. The worked example
 * is shown to people who have not run anything yet.
 */
export default function Home({ onAsk, onImport, starting, error, firstVisit }) {
  const [mode, setMode] = useState('question');

  return (
    <main className="home">
      <section className="ask">
        <h1>What are you researching?</h1>
        <p className="ask-sub">Ibid finds the papers, extracts each finding with the sentence it came from, and checks it.</p>

        <div className="start-modes" role="tablist" aria-label="How to start">
          <button role="tab" aria-selected={mode === 'question'} onClick={() => setMode('question')}>Start from a question</button>
          <button role="tab" aria-selected={mode === 'work'} onClick={() => setMode('work')}>Start from my own paper</button>
        </div>

        {mode === 'question'
          ? <QuestionForm onAsk={onAsk} starting={starting} firstVisit={firstVisit} />
          : <WorkForm onImport={onImport} starting={starting} />}
        {error && <p className="inline-error" role="alert">{error}</p>}
      </section>

      {firstVisit && <Example />}
    </main>
  );
}

function SizePicker({ size, setSize, disabled }) {
  const keys = SIZES.map((z) => z.key);
  const onKey = (e) => {
    const i = keys.indexOf(size);
    if (['ArrowRight', 'ArrowDown'].includes(e.key)) { e.preventDefault(); setSize(keys[(i + 1) % keys.length]); }
    if (['ArrowLeft', 'ArrowUp'].includes(e.key)) { e.preventDefault(); setSize(keys[(i + keys.length - 1) % keys.length]); }
  };
  return (
    <div className="size-pick" role="radiogroup" aria-label="Review size" onKeyDown={onKey}>
      {SIZES.map((z) => (
        <button key={z.key} type="button" role="radio" aria-checked={size === z.key} tabIndex={size === z.key ? 0 : -1}
                onClick={() => setSize(z.key)} disabled={disabled}>
          <b>{z.label}</b><span>{z.detail}</span>
        </button>
      ))}
    </div>
  );
}

function Criteria({ value, onChange }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value });
  return (
    <details className="criteria">
      <summary>Eligibility criteria <span className="muted">optional</span></summary>
      <div className="criteria-fields">
        <label>Published from <input type="number" min={1800} max={2100} value={value.yearFrom} onChange={set('yearFrom')} placeholder="e.g. 2015" /></label>
        <label>to <input type="number" min={1800} max={2100} value={value.yearTo} onChange={set('yearTo')} placeholder="now" /></label>
        <label className="grow">Include only <input value={value.notes} onChange={set('notes')} maxLength={600} placeholder="e.g. randomised trials in adults; no animal studies" /></label>
      </div>
      <p className="criteria-note">Screening uses these to decide what to include. Papers outside the date range are excluded before screening and counted in the PRISMA diagram.</p>
    </details>
  );
}

function criteriaPayload(c) {
  return {
    ...(c.yearFrom ? { year_from: Number(c.yearFrom) } : {}),
    ...(c.yearTo ? { year_to: Number(c.yearTo) } : {}),
    ...(c.notes.trim() ? { notes: c.notes.trim() } : {}),
  };
}

function QuestionForm({ onAsk, starting, firstVisit }) {
  const [q, setQ] = useState('');
  const [size, setSize] = useState('quick');
  const [crit, setCrit] = useState({ yearFrom: '', yearTo: '', notes: '' });
  const submit = (e) => {
    e.preventDefault();
    if (q.trim() && !starting) onAsk(q.trim(), { review_size: size, ...criteriaPayload(crit) });
  };

  return (
    <form className="start-form" onSubmit={submit}>
      <div className="ask-form">
        <label htmlFor="question" className="sr-only">Research question</label>
        <textarea id="question" value={q} onChange={(e) => setQ(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e); }}
                  placeholder="Ask a research question from any field…" rows={3} maxLength={500} disabled={starting} />
      </div>
      <SizePicker size={size} setSize={setSize} disabled={starting} />
      <Criteria value={crit} onChange={setCrit} />
      <div className="start-go">
        <button className="btn btn-primary btn-lg" type="submit" disabled={!q.trim() || starting}>
          {starting ? <><Loader2 size={16} className="spin" aria-hidden="true" /> Starting…</> : <>Research <ArrowRight size={16} aria-hidden="true" /></>}
        </button>
        <span className="hint">You can watch each step while it runs.</span>
      </div>
      {firstVisit && (
        <div className="examples">
          <span>Try</span>
          {EXAMPLES.map((ex) => (
            <button key={ex} type="button" className="link" onClick={() => setQ(ex)} disabled={starting}>{ex}</button>
          ))}
        </div>
      )}
    </form>
  );
}

function WorkForm({ onImport, starting }) {
  const [topic, setTopic] = useState('');
  const [manuscript, setManuscript] = useState(null);
  const [refs, setRefs] = useState('');
  const [pdfs, setPdfs] = useState([]);
  const [size, setSize] = useState('quick');
  const [crit, setCrit] = useState({ yearFrom: '', yearTo: '', notes: '' });
  const pdfInput = useRef(null);
  const ready = (topic.trim() || manuscript) && !starting;

  const submit = (e) => {
    e.preventDefault();
    if (!ready) return;
    onImport({ topic: topic.trim(), manuscript, references: refs, pdfs, review_size: size, ...criteriaPayload(crit) });
  };

  return (
    <form className="start-form work-form" onSubmit={submit}>
      <p className="work-intro">Bring the paper you are writing and the sources you already have. Ibid opens your draft in the editor, adds your references to the library, and searches for related work you may have missed.</p>

      <div className="work-grid">
        <label className="drop">
          <span className="drop-label">Your manuscript <em>Word or PDF</em></span>
          {manuscript ? (
            <span className="file-chip"><FileText size={14} aria-hidden="true" /> {manuscript.name}
              <button type="button" className="icon-btn" onClick={(e) => { e.preventDefault(); setManuscript(null); }} aria-label="Remove manuscript"><X size={13} /></button>
            </span>
          ) : (
            <span className="drop-cta"><Upload size={15} aria-hidden="true" /> Choose a .docx or .pdf</span>
          )}
          <input type="file" accept=".docx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                 className="sr-only" onChange={(e) => { setManuscript(e.target.files[0] || null); e.target.value = ''; }} />
        </label>

        <div className="drop">
          <span className="drop-label">Papers you are reviewing <em>PDFs, optional</em></span>
          <button type="button" className="drop-cta link" onClick={() => pdfInput.current?.click()}><Upload size={15} aria-hidden="true" /> Add PDFs</button>
          <input ref={pdfInput} type="file" accept="application/pdf" multiple className="sr-only"
                 onChange={(e) => { setPdfs((cur) => [...cur, ...Array.from(e.target.files)].slice(0, 20)); e.target.value = ''; }} />
          {pdfs.length > 0 && (
            <ul className="file-list">
              {pdfs.map((f, i) => (
                <li key={`${f.name}-${i}`} className="file-chip"><FileText size={13} aria-hidden="true" /> {f.name}
                  <button type="button" className="icon-btn" onClick={() => setPdfs(pdfs.filter((_, j) => j !== i))} aria-label={`Remove ${f.name}`}><X size={13} /></button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <label className="field">
        <span>What is the paper about? <em>{manuscript ? 'optional: Ibid reads it from your manuscript' : 'a question or a one-line topic'}</em></span>
        <input value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={500} placeholder="e.g. Effect of sleep deprivation on working memory in adults" />
      </label>
      <label className="field">
        <span>Reference list <em>optional: paste it if it isn’t in the manuscript, or as BibTeX / RIS</em></span>
        <textarea rows={3} value={refs} onChange={(e) => setRefs(e.target.value)} placeholder={'[1] Smith J, et al. Title. Journal. 2020.\n10.1038/s41586-021-03819-2'} />
      </label>

      <SizePicker size={size} setSize={setSize} disabled={starting} />
      <Criteria value={crit} onChange={setCrit} />
      <div className="start-go">
        <button className="btn btn-primary btn-lg" type="submit" disabled={!ready}>
          {starting ? <><Loader2 size={16} className="spin" aria-hidden="true" /> Reading your files…</> : <>Import and find related work <ArrowRight size={16} aria-hidden="true" /></>}
        </button>
        <span className="hint">Your references are counted as “other methods” in the PRISMA diagram.</span>
      </div>
    </form>
  );
}


// A real extraction from an Ibid run (sleep deprivation and working memory),
// shown to first-time visitors: the finding beside the sentences it came from.
const EXAMPLE = {
  key: 'Gerhardsson2018',
  paper: 'Effect of sleep deprivation on emotional working memory · Journal of Sleep Research, 2018',
  question: 'Does sleep deprivation impair working memory in healthy adults?',
  finding: 'Sleep deprivation impaired emotional working memory accuracy, but did not impair working memory speed.',
  excerpt: 'They performed an N-back task with two levels of working memory load (1-back and 3-back) using positive, neutral and negative picture scenes. Sleep deprivation, compared with full night sleep, impaired emotional working memory accuracy, but not reaction times. The sleep-deprived participants, but not the controls, responded faster to positive than to negative and neutral pictures. The effect of sleep deprivation was similar for both high and low working memory loads. The results showed that although detrimental in terms of accuracy, sleep deprivation did not impair working memory speed.',
  quotes: [
    { text: 'Sleep deprivation, compared with full night sleep, impaired emotional working memory accuracy, but not reaction times.', kind: 'support' },
    { text: 'The results showed that although detrimental in terms of accuracy, sleep deprivation did not impair working memory speed.', kind: 'limit' },
  ],
};

function Example() {
  const parts = segments(EXAMPLE.excerpt, EXAMPLE.quotes);
  return (
    <section className="example" aria-labelledby="example-title">
      <h2 id="example-title">Every finding comes with its sentence</h2>
      <div className="example-grid">
        <div className="example-claim">
          <p className="example-q">{EXAMPLE.question}</p>
          <p className="example-finding">
            <span className="key">{EXAMPLE.key}</span>
            <span className="dir dir-mixed">Mixed</span>
          </p>
          <p className="example-text">{EXAMPLE.finding}</p>
        </div>
        <div className="example-source">
          <p className="verify ok"><Check size={14} strokeWidth={2.5} aria-hidden="true" /> <mark className="hl hl-verified">Found verbatim</mark> in the abstract</p>
          <p className="source-text">
            {parts.map((part, i) => (part.kind
              ? <mark key={i} className={`hl hl-${part.kind} sweep`} style={{ animationDelay: `${300 + i * 200}ms` }}>{part.text}</mark>
              : <span key={i}>{part.text}</span>))}
          </p>
          <p className="example-cite">{EXAMPLE.paper}. From a real Ibid run.</p>
        </div>
      </div>
    </section>
  );
}
