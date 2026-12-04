import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, MoreHorizontal, Pencil, Plus, Search, Trash2, X } from 'lucide-react';

/** "2h", "3d", "12 Oct" — short, on one line. */
function ago(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const mins = Math.round((Date.now() - d.getTime()) / 60000);
  if (mins < 60) return `${Math.max(1, mins)}m`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h`;
  if (mins < 60 * 24 * 7) return `${Math.round(mins / 1440)}d`;
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

function group(iso) {
  const d = new Date(iso || 0);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  if (d >= today) return 'Today';
  if (d >= new Date(today.getTime() - 6 * 86400000)) return 'Previous 7 days';
  return 'Older';
}

/**
 * The project index, down the left like the tab dividers of a binder.
 * Projects are grouped by when they were last worked on and can be searched,
 * renamed and deleted in place.
 */
export default function Sidebar({ projects, activeId, onOpen, onNew, onRename, onDelete, error, onClose }) {
  const [q, setQ] = useState('');
  const [menu, setMenu] = useState(null);          // job id with its menu open
  const [renaming, setRenaming] = useState(null);
  const [confirming, setConfirming] = useState(null);

  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = projects.filter((p) => !needle || `${p.title} ${p.query}`.toLowerCase().includes(needle));
    const out = [];
    for (const p of list) {
      const g = group(p.updated_at || p.created_at);
      let bucket = out.find((b) => b.label === g);
      if (!bucket) out.push(bucket = { label: g, items: [] });
      bucket.items.push(p);
    }
    return out;
  }, [projects, q]);

  useEffect(() => {
    if (!menu) return undefined;
    const close = (e) => { if (!e.target.closest('.rail-menu, .rail-more')) setMenu(null); };
    const esc = (e) => { if (e.key === 'Escape') setMenu(null); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [menu]);

  return (
    <nav className="rail" aria-label="Projects">
      <div className="rail-top">
        <button className="btn rail-new" onClick={onNew}><Plus size={15} aria-hidden="true" /> New project</button>
        {onClose && <button className="icon-btn rail-close" onClick={onClose} aria-label="Close projects"><X size={16} /></button>}
      </div>
      <label className="rail-search">
        <Search size={14} aria-hidden="true" />
        <span className="sr-only">Search projects</span>
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search projects" />
      </label>

      <div className="rail-list">
        {error && <p className="rail-empty fail">Couldn’t load your projects. {error}</p>}
        {!error && projects.length === 0 && <p className="rail-empty">Your projects will appear here.</p>}
        {!error && projects.length > 0 && groups.length === 0 && <p className="rail-empty">No project matches “{q}”.</p>}
        {groups.map((g) => (
          <section key={g.label} className="rail-group">
            <h2>{g.label}</h2>
            <ul>
              {g.items.map((p) => (
                <li key={p.job_id} className={`rail-item ${p.job_id === activeId ? 'is-active' : ''}`}>
                  {renaming === p.job_id ? (
                    <RenameField initial={p.title} onCancel={() => setRenaming(null)}
                                 onSave={async (t) => { await onRename(p.job_id, t); setRenaming(null); }} />
                  ) : confirming === p.job_id ? (
                    <div className="rail-confirm" role="group" aria-label="Confirm delete">
                      <p>Delete “{p.title.slice(0, 60)}{p.title.length > 60 ? '…' : ''}”? Its papers, extractions and manuscript go too.</p>
                      <span>
                        <button className="btn rail-danger" onClick={async () => { await onDelete(p.job_id); setConfirming(null); }}>Delete</button>
                        <button className="btn btn-quiet" onClick={() => setConfirming(null)}>Cancel</button>
                      </span>
                    </div>
                  ) : (
                    <>
                      <button className="rail-link" onClick={() => onOpen(p.job_id)} aria-current={p.job_id === activeId ? 'page' : undefined}>
                        <span className="rail-title">{p.title}</span>
                        <span className="rail-meta">
                          {p.status === 'failed' && <span className="rail-state fail">Failed · </span>}
                          {!['done', 'failed'].includes(p.status) && <span className="rail-state wait">Running · </span>}
                          {[p.papers ? `${p.papers} papers` : null, ago(p.updated_at || p.created_at)].filter(Boolean).join(' · ')}
                        </span>
                      </button>
                      <button className="icon-btn rail-more" aria-label={`Actions for ${p.title}`} aria-haspopup="menu"
                              aria-expanded={menu === p.job_id} onClick={() => setMenu(menu === p.job_id ? null : p.job_id)}>
                        <MoreHorizontal size={15} />
                      </button>
                      {menu === p.job_id && (
                        <div className="rail-menu" role="menu">
                          <button role="menuitem" onClick={() => { setMenu(null); setRenaming(p.job_id); }}><Pencil size={14} aria-hidden="true" /> Rename</button>
                          <button role="menuitem" className="fail" disabled={!['done', 'failed'].includes(p.status)}
                                  onClick={() => { setMenu(null); setConfirming(p.job_id); }}><Trash2 size={14} aria-hidden="true" /> Delete</button>
                        </div>
                      )}
                    </>
                  )}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </nav>
  );
}

function RenameField({ initial, onSave, onCancel }) {
  const [v, setV] = useState(initial);
  const ref = useRef(null);
  useEffect(() => { ref.current?.select(); }, []);
  const save = () => { if (v.trim() && v.trim() !== initial) onSave(v.trim()); else onCancel(); };
  return (
    <span className="rail-rename">
      <input ref={ref} value={v} maxLength={120} aria-label="Project name" onChange={(e) => setV(e.target.value)}
             onKeyDown={(e) => { if (e.key === 'Enter') save(); if (e.key === 'Escape') onCancel(); }} />
      <button className="icon-btn" onClick={save} aria-label="Save name"><Check size={15} /></button>
    </span>
  );
}

