import { useMemo, useState } from 'react';
import { ArrowDownUp, Check, CircleAlert, Download, Loader2, Plus, X } from 'lucide-react';
import { api } from '../lib/api';
import { DIRECTION, STUDY_TYPE, extractionQuotes } from '../lib/format';

const SORTS = {
  paper: (a, b) => a.paper_id.localeCompare(b.paper_id),
  design: (a, b) => (a.study_type || '').localeCompare(b.study_type || ''),
  n: (a, b) => (b.sample_size || 0) - (a.sample_size || 0),
  result: (a, b) => (a.outcome_direction || '').localeCompare(b.outcome_direction || ''),
};

export default function TableTab({ result, onResultChange, selectedKey, onSelect }) {
  const [sort, setSort] = useState(null);
  const [filter, setFilter] = useState('all');
  const [adding, setAdding] = useState(false);
  const [pending, setPending] = useState(null);     // column name being filled
  const [error, setError] = useState(null);

  const papers = useMemo(() => Object.fromEntries(result.papers.map((p) => [p.id, p])), [result.papers]);
  const columns = result.columns || [];
  const done = result.status === 'done' || result.status === 'failed';

  const rows = useMemo(() => {
    let r = result.extractions.filter((e) => filter === 'all' || e.outcome_direction === filter);
    if (sort) r = [...r].sort(SORTS[sort]);
    return r;
  }, [result.extractions, filter, sort]);

  const counts = useMemo(() => {
    const c = {};
    for (const e of result.extractions) c[e.outcome_direction] = (c[e.outcome_direction] || 0) + 1;
    return c;
  }, [result.extractions]);

  async function addColumn(name, instruction) {
    setPending(name);
    setError(null);
    try {
      const { column, cells, metrics } = await api.addColumn(result.job_id, name, instruction);
      onResultChange({
        ...result,
        metrics,
        columns: [...columns, column],
        extractions: result.extractions.map((e) => ({
          ...e,
          custom: { ...(e.custom || {}), [column.id]: cells[e.paper_id] },
        })),
      });
      setAdding(false);
    } catch (e) {
      setError(e.message);
    } finally {
      setPending(null);
    }
  }

  async function removeColumn(col) {
    try {
      await api.deleteColumn(result.job_id, col.id);
      onResultChange({ ...result, columns: columns.filter((c) => c.id !== col.id) });
    } catch (e) {
      setError(e.message);
    }
  }

  const selectRow = (ext) =>
    onSelect(`row:${ext.paper_id}`, {
      label: 'Key finding',
      value: ext.key_finding,
      items: [{ paper: papers[ext.paper_id], quotes: extractionQuotes(ext) }],
    });

  const selectCell = (ext, col) => {
    const cell = ext.custom?.[col.id];
    onSelect(`cell:${ext.paper_id}:${col.id}`, {
      label: col.name,
      value: cell?.value || 'Not stated in the abstract',
      items: [{ paper: papers[ext.paper_id], quotes: cell?.quote ? [{ text: cell.quote, kind: 'support' }] : [] }],
    });
  };

  if (result.extractions.length === 0) {
    return <p className="tab-empty">{done ? 'No papers were extracted in this run.' : 'Extraction hasn’t started yet. The table fills in as each paper is read.'}</p>;
  }

  return (
    <section className="table-tab">
      <div className="toolbar">
        <h2>Extraction table <span className="count">{result.extractions.length} papers</span></h2>
        <label className="filter">
          <span>Result</span>
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">All ({result.extractions.length})</option>
            {Object.entries(DIRECTION).filter(([k]) => counts[k]).map(([k, d]) => (
              <option key={k} value={k}>{d.label} ({counts[k]})</option>
            ))}
          </select>
        </label>
        <div className="toolbar-actions">
          <button className="btn" onClick={() => setAdding(!adding)} disabled={!done || !!pending} aria-expanded={adding}>
            <Plus size={15} aria-hidden="true" /> Column
          </button>
          <a className={`btn ${done ? '' : 'is-disabled'}`} href={done ? api.exportUrl(result.job_id) : undefined} aria-disabled={!done}>
            <Download size={15} aria-hidden="true" /> Export CSV
          </a>
        </div>
      </div>

      {adding && <AddColumnForm onAdd={addColumn} onCancel={() => setAdding(false)} pending={pending} />}
      {pending && !adding && <p className="inline-status"><Loader2 size={14} className="spin" aria-hidden="true" /> Filling “{pending}” for {result.extractions.length} papers…</p>}
      {error && <p className="inline-error" role="alert"><CircleAlert size={14} aria-hidden="true" /> {error}</p>}

      <div className="table-scroll">
        <table className="grid">
          <thead>
            <tr>
              <SortTh id="paper" sort={sort} setSort={setSort} className="col-key">Paper</SortTh>
              <SortTh id="result" sort={sort} setSort={setSort}>Result</SortTh>
              <th className="col-ev" title="Supporting quote found verbatim in the abstract">Quote</th>
              <th className="col-finding hide-sm">Key finding</th>
              <SortTh id="design" sort={sort} setSort={setSort} className="hide-sm">Design</SortTh>
              <SortTh id="n" sort={sort} setSort={setSort} className="num hide-sm">N</SortTh>
              <th className="col-pop hide-sm">Population / setting</th>
              {columns.map((c) => (
                <th key={c.id} className="col-custom" title={c.instruction || c.name}>
                  <span className="th-custom">{c.name}
                    <button className="icon-btn" onClick={() => removeColumn(c)} aria-label={`Remove column ${c.name}`} disabled={!!pending}>
                      <X size={13} aria-hidden="true" />
                    </button>
                  </span>
                </th>
              ))}
              {pending && <th className="col-custom pending">{pending}</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => {
              const p = papers[e.paper_id];
              const rowSel = selectedKey === `row:${e.paper_id}`;
              return (
                <tr key={e.paper_id} className={rowSel ? 'is-selected' : ''}>
                  <td className="col-key">
                    <button className="cell-btn" onClick={() => selectRow(e)} aria-pressed={rowSel}>
                      <span className="key">{e.paper_id}</span>
                      <span className="row-title">{p?.title}</span>
                      <span className="row-finding show-sm">{e.key_finding}</span>
                    </button>
                  </td>
                  <td><Direction value={e.outcome_direction} /></td>
                  <td className="col-ev">
                    {e.quote_verified
                      ? <Check size={16} strokeWidth={2.5} className="ok" aria-label="Quote verified" />
                      : <CircleAlert size={16} className="fail" aria-label="Quote not found in the source" />}
                    {e.evidence_scope === 'full_text' && <span className="ft-mark" title="Extracted from the full text">full</span>}
                  </td>
                  <td className="col-finding hide-sm"><span className="lines-3" title={e.key_finding}>{e.key_finding}</span></td>
                  <td className="hide-sm">{STUDY_TYPE[e.study_type] || e.study_type}</td>
                  <td className="num hide-sm">{e.sample_size ?? '—'}</td>
                  <td className="col-pop hide-sm"><span className="lines-3" title={e.population || ''}>{e.population || '—'}</span></td>
                  {columns.map((c) => {
                    const cell = e.custom?.[c.id];
                    const key = `cell:${e.paper_id}:${c.id}`;
                    return (
                      <td key={c.id} className={`col-custom ${selectedKey === key ? 'is-selected' : ''}`}>
                        <button className="cell-btn" onClick={() => selectCell(e, c)} aria-pressed={selectedKey === key}>
                          {cell?.value
                            ? <span className={cell.quote_verified ? '' : 'unverified'}>{cell.value}</span>
                            : <span className="muted">Not stated</span>}
                        </button>
                      </td>
                    );
                  })}
                  {pending && <td className="col-custom pending"><span className="skeleton" /></td>}
                </tr>
              );
            })}
          </tbody>
        </table>
        {rows.length === 0 && <p className="tab-empty">No papers match this filter.</p>}
      </div>
    </section>
  );
}

function SortTh({ id, sort, setSort, children, className = '' }) {
  const active = sort === id;
  return (
    <th className={className} aria-sort={active ? 'descending' : 'none'}>
      <button className={`th-sort ${active ? 'active' : ''}`} onClick={() => setSort(active ? null : id)}>
        {children} <ArrowDownUp size={12} aria-hidden="true" />
      </button>
    </th>
  );
}

function Direction({ value }) {
  const d = DIRECTION[value] || { label: value };
  return <span className={`dir dir-${value}`} title={d.hint}>{d.label}</span>;
}

const SUGGESTIONS = ['Dataset used', 'Country or region', 'Main limitation', 'Comparison group'];

function AddColumnForm({ onAdd, onCancel, pending }) {
  const [name, setName] = useState('');
  const [instruction, setInstruction] = useState('');
  const submit = (e) => {
    e.preventDefault();
    if (name.trim() && !pending) onAdd(name.trim(), instruction.trim());
  };
  return (
    <form className="add-column" onSubmit={submit}>
      <label>
        <span>Column name</span>
        <input autoFocus value={name} onChange={(e) => setName(e.target.value)} maxLength={60}
               placeholder="e.g. Dataset used" disabled={!!pending} />
      </label>
      <label className="grow">
        <span>What to extract <em>(optional)</em></span>
        <input value={instruction} onChange={(e) => setInstruction(e.target.value)} maxLength={400}
               placeholder="e.g. Which dataset or benchmark did the study evaluate on?" disabled={!!pending} />
      </label>
      <div className="add-column-actions">
        <button className="btn btn-primary" type="submit" disabled={!name.trim() || !!pending}>
          {pending ? <><Loader2 size={15} className="spin" aria-hidden="true" /> Filling {pending}…</> : 'Add column'}
        </button>
        <button className="btn btn-quiet" type="button" onClick={onCancel} disabled={!!pending}>Cancel</button>
      </div>
      <p className="suggest">
        Try: {SUGGESTIONS.map((s) => (
          <button key={s} type="button" className="link" onClick={() => setName(s)} disabled={!!pending}>{s}</button>
        ))}
      </p>
    </form>
  );
}
