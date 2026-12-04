import { useState } from 'react';
import { ArrowUp, Check, CircleAlert, Loader2 } from 'lucide-react';
import { api } from '../lib/api';

/**
 * Ask one paper a question. Answers come only from that paper's text and
 * show the verbatim quotes they rest on; an answer without a verified quote
 * is marked as such.
 */
export default function PaperChat({ jobId, paper, onPaperChange }) {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const history = paper.chat || [];
  const scope = paper.fulltext?.status === 'available' ? 'its full text' : 'its abstract';

  const ask = async (e) => {
    e.preventDefault();
    const question = q.trim();
    if (question.length < 3 || busy) return;
    setBusy(true);
    setError(null);
    try {
      const { chat } = await api.chat(jobId, paper.id, question);
      onPaperChange({ ...paper, chat });
      setQ('');
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="chat" aria-label={`Ask ${paper.id}`} id={`chat-${paper.id}`}>
      <h4>Ask this paper</h4>
      <p className="chat-scope">Answers come only from {scope}, with the sentences they rest on.</p>

      {history.length > 0 && (
        <ol className="chat-log">
          {history.map((m, i) => (
            <li key={i}>
              <p className="chat-q">{m.question}</p>
              <p className={`chat-a ${m.answerable ? '' : 'chat-na'}`}>{m.answer}</p>
              {m.quotes.length > 0 && (
                <ul className="chat-quotes">
                  {m.quotes.map((qt, j) => (
                    <li key={j}>
                      {qt.verified
                        ? <Check size={13} strokeWidth={2.5} className="ok" aria-label="Found verbatim" />
                        : <CircleAlert size={13} className="fail" aria-label="Not found in the paper" />}
                      <span>
                        <mark className={`hl ${qt.verified ? 'hl-support' : ''}`}>{qt.text}</mark>
                        <span className="chat-where"> {qt.verified ? qt.label : 'not found in the paper'}</span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {!m.grounded && m.answerable && (
                <p className="fail chat-warn">No quote could be verified: treat this answer with caution.</p>
              )}
            </li>
          ))}
        </ol>
      )}

      <form className="chat-form" onSubmit={ask}>
        <label htmlFor={`ask-${paper.id}`} className="sr-only">Question about this paper</label>
        <input id={`ask-${paper.id}`} value={q} onChange={(e) => setQ(e.target.value)} maxLength={500}
               placeholder="e.g. How many participants? What was the control?" disabled={busy} />
        <button className="btn btn-primary" type="submit" disabled={busy || q.trim().length < 3} aria-label="Ask">
          {busy ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <ArrowUp size={15} aria-hidden="true" />}
        </button>
      </form>
      {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}
    </section>
  );
}
