// 127.0.0.1, not localhost: on this machine another service holds [::1]:8000,
// and localhost may resolve to IPv6 first. Override with VITE_API_BASE.
// In a deployed build VITE_API_BASE is "" (same origin: FastAPI serves the app).
export const API_BASE = import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8010';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    // JSON bodies only; FormData (file uploads) sets its own multipart header.
    headers: typeof options.body === 'string' ? { 'Content-Type': 'application/json' } : undefined,
    ...options,
  });
  if (!res.ok) {
    let detail = `Server returned ${res.status}`;
    try {
      const data = await res.json();
      if (data.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail);
    } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  start: (query, opts = {}) => request('/api/research', { method: 'POST', body: JSON.stringify({ query, ...opts }) }),
  importProject: ({ topic, manuscript, references, pdfs, ...opts }) => {
    const form = new FormData();
    form.append('topic', topic || '');
    form.append('references', references || '');
    if (manuscript) form.append('manuscript', manuscript);
    for (const f of pdfs || []) form.append('pdfs', f);
    for (const [k, v] of Object.entries(opts)) form.append(k, String(v));
    return request('/api/research/import', { method: 'POST', body: form });
  },
  result: (jobId) => request(`/api/research/${jobId}/result`),
  history: (limit = 200) => request(`/api/research?limit=${limit}`),
  rename: (jobId, title) => request(`/api/research/${jobId}`, { method: 'PATCH', body: JSON.stringify({ title }) }),
  remove: (jobId) => request(`/api/research/${jobId}`, { method: 'DELETE' }),
  libraryEntry: (jobId, lid) => request(`/api/research/${jobId}/library/${lid}`),
  decide: (jobId, lid, decision, reason = '') =>
    request(`/api/research/${jobId}/library/${lid}/decision`, { method: 'POST', body: JSON.stringify({ decision, reason }) }),
  searchMore: (jobId, queries, sources, maxNew) =>
    request(`/api/research/${jobId}/search`, { method: 'POST', body: JSON.stringify({ queries, sources, max_new: maxNew }) }),
  addPapers: (jobId, text, originDetail) =>
    request(`/api/research/${jobId}/papers/add`, { method: 'POST', body: JSON.stringify({ text, origin_detail: originDetail }) }),
  addPdf: (jobId, file, originDetail) => {
    const form = new FormData();
    form.append('file', file);
    form.append('origin_detail', originDetail);
    return request(`/api/research/${jobId}/papers/add-pdf`, { method: 'POST', body: form });
  },
  readFull: (jobId, paperId) => request(`/api/research/${jobId}/papers/${encodeURIComponent(paperId)}/read`, { method: 'POST' }),
  getManuscript: (jobId) => request(`/api/research/${jobId}/manuscript`),
  saveManuscript: (jobId, doc, version, style) =>
    request(`/api/research/${jobId}/manuscript`, { method: 'PUT', body: JSON.stringify({ doc, version, style }) }),
  checkManuscript: (jobId, sentences) =>
    request(`/api/research/${jobId}/manuscript/check`, { method: 'POST', body: JSON.stringify({ sentences }) }),
  draftSection: (jobId, section, instructions = '', ownResults = '') =>
    request(`/api/research/${jobId}/manuscript/draft`, { method: 'POST', body: JSON.stringify({ section, instructions, own_results: ownResults }) }),
  polish: (jobId, text) => request(`/api/research/${jobId}/manuscript/polish`, { method: 'POST', body: JSON.stringify({ text }) }),
  manuscriptExportUrl: (jobId, format, style) => `${API_BASE}/api/research/${jobId}/manuscript/export?format=${format}&style=${style}`,
  snowball: (jobId, direction = 'both', maxNew = 10) =>
    request(`/api/research/${jobId}/snowball`, { method: 'POST', body: JSON.stringify({ direction, max_new: maxNew }) }),
  refreshSynthesis: (jobId) => request(`/api/research/${jobId}/synthesis`, { method: 'POST' }),
  addColumn: (jobId, name, instruction) =>
    request(`/api/research/${jobId}/columns`, {
      method: 'POST',
      body: JSON.stringify({ name, instruction }),
    }),
  deleteColumn: (jobId, columnId) =>
    request(`/api/research/${jobId}/columns/${columnId}`, { method: 'DELETE' }),
  exportUrl: (jobId) => `${API_BASE}/api/research/${jobId}/export.csv`,
  startDraft: (jobId, style) =>
    request(`/api/research/${jobId}/draft`, { method: 'POST', body: JSON.stringify({ style }) }),
  draftExportUrl: (jobId, format, style) =>
    `${API_BASE}/api/research/${jobId}/draft/export?format=${format}&style=${style}`,
  startFulltext: (jobId) => request(`/api/research/${jobId}/fulltext`, { method: 'POST' }),
  uploadPdf: (jobId, paperId, file) => {
    const form = new FormData();
    form.append('file', file);
    return request(`/api/research/${jobId}/papers/${encodeURIComponent(paperId)}/pdf`, { method: 'POST', body: form });
  },
  chat: (jobId, paperId, question) =>
    request(`/api/research/${jobId}/papers/${encodeURIComponent(paperId)}/chat`, {
      method: 'POST', body: JSON.stringify({ question }),
    }),
  streamUrl: (jobId) => `${API_BASE}/api/research/${jobId}/stream`,
};
