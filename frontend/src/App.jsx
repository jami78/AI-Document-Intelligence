import { useCallback, useEffect, useMemo, useState } from 'react';

const API_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const API_KEY = import.meta.env.VITE_API_KEY || '';
const FIELDS = [
  ['invoice_number', 'Invoice number', 'text'],
  ['invoice_date', 'Invoice date', 'text'],
  ['supplier_name', 'Supplier', 'text'],
  ['customer_name', 'Customer', 'text'],
  ['subtotal', 'Subtotal', 'number'],
  ['tax', 'Tax', 'number'],
  ['total', 'Total', 'number'],
  ['currency', 'Currency', 'text'],
];

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (API_KEY) headers.set('X-API-Key', API_KEY);
  const response = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch { /* response was not JSON */ }
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function money(value, currency) {
  if (value === null || value === undefined || value === '') return '—';
  return `${currency || ''} ${Number(value).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`.trim();
}

function Status({ status }) {
  const label = (status || 'unknown').replaceAll('_', ' ');
  return <span className={`status status-${status || 'unknown'}`}>{label}</span>;
}

export default function App() {
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState(null);
  const [selectedText, setSelectedText] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [files, setFiles] = useState([]);
  const [query, setQuery] = useState('');
  const [searchMode, setSearchMode] = useState('keyword');
  const [draft, setDraft] = useState({});
  const [reconciliation, setReconciliation] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const loadDocuments = useCallback(async () => {
    try {
      const items = await api('/documents?limit=200');
      setDocuments(items);
      if (selected) {
        const refreshed = items.find((item) => item.id === selected.id);
        if (refreshed) setSelected(refreshed);
      }
    } catch (err) {
      setError(err.message);
    }
  }, [selected]);

  useEffect(() => {
    loadDocuments();
    const timer = window.setInterval(loadDocuments, 2500);
    return () => window.clearInterval(timer);
  }, [loadDocuments]);

  useEffect(() => {
    if (selected?.extracted_data) setDraft({ ...selected.extracted_data });
    else setDraft({});
    if (selected?.id) {
      api(`/documents/${selected.id}/text`).then((result) => setSelectedText(result.text || '')).catch(() => setSelectedText(''));
    } else { setSelectedText(''); }
  }, [selected?.id]);

  const counts = useMemo(() => ({
    total: documents.length,
    processing: documents.filter((d) => ['queued', 'processing'].includes(d.status)).length,
    review: documents.filter((d) => d.status === 'needs_review').length,
    failed: documents.filter((d) => d.status === 'failed').length,
  }), [documents]);

  async function uploadFiles(event) {
    event.preventDefault();
    if (!files.length) return;
    setBusy(true); setError(''); setMessage('');
    try {
      const form = new FormData();
      files.forEach((file) => form.append('files', file));
      const result = await api('/documents', { method: 'POST', body: form });
      setMessage(`${result.length} document(s) accepted and queued.`);
      setFiles([]);
      event.target.reset();
      await loadDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function search(event) {
    event.preventDefault();
    if (!query.trim()) return loadDocuments();
    setBusy(true); setError('');
    try {
      const result = await api(`/search?q=${encodeURIComponent(query)}&mode=${searchMode}&limit=100`);
      setDocuments(result.items);
      setMessage(`${result.total} matching document(s) (${result.mode} search).`);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function openDocument(id) {
    setError(''); setReconciliation(null);
    try { setSelected(await api(`/documents/${id}`)); }
    catch (err) { setError(err.message); }
  }

  function toggleSelected(id) {
    setSelectedIds((current) => current.includes(id) ? current.filter((x) => x !== id) : [...current, id]);
  }

  async function reconcile() {
    if (selectedIds.length < 2) return;
    setBusy(true); setError('');
    try {
      const result = await api('/reconcile', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_ids: selectedIds }),
      });
      setReconciliation(result);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function saveCorrection(event) {
    event.preventDefault();
    if (!selected) return;
    setBusy(true); setError(''); setMessage('');
    const body = { changed_by: 'web-reviewer' };
    FIELDS.forEach(([key, , type]) => {
      const value = draft[key];
      body[key] = value === '' || value === undefined ? null : type === 'number' ? Number(value) : value;
    });
    try {
      const updated = await api(`/documents/${selected.id}`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      setSelected(updated); setMessage('Corrections saved. Validation has been rerun.'); await loadDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function reprocess(id) {
    setBusy(true); setError('');
    try {
      await api(`/documents/${id}/reprocess`, { method: 'POST' });
      setMessage('Document queued for reprocessing.'); await loadDocuments();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return (
    <main className="shell">
      <header className="topbar">
        <div>
          <div className="eyebrow">FINANCE OPERATIONS / DOCUMENT WORKSPACE</div>
          <h1>Document Intelligence</h1>
          <p>Extract, validate, reconcile, and search invoice records.</p>
        </div>
        <div className="api-indicator"><span className="pulse" /> API · {API_URL}</div>
      </header>

      {error && <div className="notice error">{error}<button onClick={() => setError('')}>×</button></div>}
      {message && <div className="notice success">{message}<button onClick={() => setMessage('')}>×</button></div>}

      <section className="metrics">
        <Metric label="Documents" value={counts.total} />
        <Metric label="In progress" value={counts.processing} />
        <Metric label="Needs review" value={counts.review} />
        <Metric label="Failed" value={counts.failed} />
      </section>

      <section className="upload-panel panel">
        <div className="section-heading"><div><h2>Upload documents</h2><p>PDF, JPG, PNG, TIFF, XLSX, XLS, and CSV · multi-file upload</p></div></div>
        <form className="upload-form" onSubmit={uploadFiles}>
          <label className="file-picker">
            <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv" onChange={(e) => setFiles(Array.from(e.target.files || []))} />
            <span className="upload-icon">↑</span>
            <strong>{files.length ? `${files.length} file(s) selected` : 'Choose files'}</strong>
            <small>Files are processed in the background.</small>
          </label>
          <button className="primary" disabled={!files.length || busy}>{busy ? 'Working…' : 'Upload and process'}</button>
        </form>
      </section>

      <div className="workspace-grid">
        <section className="panel document-panel">
          <div className="section-heading">
            <div><h2>Document queue</h2><p>Live status refresh · select rows to cross-verify</p></div>
            <button className="secondary" onClick={reconcile} disabled={selectedIds.length < 2 || busy}>Compare {selectedIds.length || ''}</button>
          </div>
          <form className="search-bar" onSubmit={search}>
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search supplier, invoice number, or document text…" />
            <select value={searchMode} onChange={(e) => setSearchMode(e.target.value)} aria-label="Search mode">
              <option value="keyword">Keyword</option><option value="semantic">Semantic</option>
            </select>
            <button className="secondary" disabled={busy}>Search</button>
          </form>
          <div className="table-wrap">
            <table>
              <thead><tr><th></th><th>Document</th><th>Invoice</th><th>Supplier</th><th>Status</th><th>Progress</th></tr></thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.id} className={selected?.id === doc.id ? 'active-row' : ''}>
                    <td><input type="checkbox" checked={selectedIds.includes(doc.id)} onChange={() => toggleSelected(doc.id)} aria-label={`Select ${doc.original_filename}`} /></td>
                    <td><button className="doc-link" onClick={() => openDocument(doc.id)}>{doc.original_filename}</button><small>{doc.file_type.toUpperCase()} · {Math.ceil(doc.file_size / 1024)} KB</small></td>
                    <td>{doc.extracted_data?.invoice_number || '—'}</td>
                    <td>{doc.extracted_data?.supplier_name || '—'}</td>
                    <td><Status status={doc.status} /></td>
                    <td><div className="progress-track"><span style={{ width: `${doc.progress}%` }} /></div><small>{doc.progress}%</small></td>
                  </tr>
                ))}
                {!documents.length && <tr><td colSpan="6" className="empty">No documents yet. Upload some files to begin.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>

        <aside className="panel detail-panel">
          {!selected ? (
            <div className="empty-detail"><div className="detail-symbol">▤</div><h2>Document details</h2><p>Select a document to inspect extracted fields, validation results, and processing state.</p></div>
          ) : (
            <>
              <div className="section-heading detail-title"><div><div className="eyebrow">DOCUMENT RECORD</div><h2>{selected.original_filename}</h2><p>{selected.id}</p></div><Status status={selected.status} /></div>
              <div className="detail-meta"><span>{selected.file_type.toUpperCase()}</span><span>{selected.page_count || 0} page/sheet</span><span>{selected.progress}%</span></div>
              {selected.processing_error && <div className="notice error compact">{selected.processing_error}</div>}
              <div className="subheading"><h3>Extracted information</h3><span>Editable</span></div>
              {selected.extracted_data ? (
                <form className="edit-grid" onSubmit={saveCorrection}>
                  {FIELDS.map(([key, label, type]) => (
                    <label key={key}>{label}<input type={type} step={type === 'number' ? '0.01' : undefined} value={draft[key] ?? ''} onChange={(e) => setDraft((d) => ({ ...d, [key]: e.target.value }))} /></label>
                  ))}
                  <div className="form-actions"><button className="primary" disabled={busy}>Save corrections</button><button type="button" className="secondary" onClick={() => reprocess(selected.id)} disabled={busy}>Reprocess</button></div>
                </form>
              ) : <p className="muted">Extraction is pending, or this job failed.</p>}

              <div className="subheading"><h3>Line items</h3><span>{selected.extracted_data?.line_items?.length || 0} found</span></div>
              {selected.extracted_data?.line_items?.length ? (
                <div className="line-items">{selected.extracted_data.line_items.map((item, i) => <div className="line-item" key={i}><b>{item.description || `Item ${i + 1}`}</b><span>{item.quantity ?? '—'} × {money(item.unit_price, selected.extracted_data.currency)}</span><strong>{money(item.amount, selected.extracted_data.currency)}</strong></div>)}</div>
              ) : <p className="muted">No line items confidently extracted.</p>}

              <div className="subheading"><h3>Validation</h3><span>{selected.validation_errors?.length || 0} issue(s)</span></div>
              {selected.validation_errors?.length ? <div className="issues">{selected.validation_errors.map((issue, i) => <div className={`issue issue-${issue.severity}`} key={`${issue.code}-${i}`}><b>{issue.code.replaceAll('_', ' ')}</b><p>{issue.message}</p></div>)}</div> : <p className="good">No validation issues recorded.</p>}
              <details className="raw-text"><summary>View extracted text</summary><pre>{selectedText || 'No text available.'}</pre></details>
            </>
          )}
        </aside>
      </div>

      {reconciliation && <section className="panel reconcile-panel">
        <div className="section-heading"><div><h2>Cross-document verification</h2><p>{reconciliation.cross_format_check.replaceAll('_', ' ')} · {reconciliation.document_ids.length} documents</p></div><button className="secondary" onClick={() => setReconciliation(null)}>Close</button></div>
        <p className={reconciliation.all_compared_fields_consistent ? 'good' : 'review-callout'}>{reconciliation.recommendation}</p>
        <div className="table-wrap"><table><thead><tr><th>Field</th><th>Consistent?</th><th>Values by document</th></tr></thead><tbody>
          {reconciliation.comparisons.map((row) => <tr key={row.field}><td><b>{row.field.replaceAll('_', ' ')}</b></td><td>{row.consistent ? <span className="good">Yes</span> : <span className="review-callout">Mismatch</span>}</td><td>{row.values.map((v) => <div key={v.document_id} className="comparison-value"><small>{v.filename}</small><b>{v.value ?? '—'}</b></div>)}</td></tr>)}
        </tbody></table></div>
      </section>}
      <footer>Document Intelligence · Human review remains the authority for uncertain or conflicting records.</footer>
    </main>
  );
}

function Metric({ label, value }) {
  return <div className="metric"><span>{label}</span><strong>{value}</strong></div>;
}
