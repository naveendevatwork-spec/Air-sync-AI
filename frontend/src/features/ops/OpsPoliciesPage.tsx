import React, { useEffect, useState } from 'react';
import {
  Archive,
  Building2,
  CheckCircle,
  Download,
  Eye,
  FileText,
  History,
  Menu,
  RotateCcw,
  UploadCloud,
  X,
} from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { AirlinePolicyDocument, PolicyChunkPreview } from '../../types';

export const OpsPoliciesPage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [airlineName, setAirlineName] = useState('');
  const [airlineCode, setAirlineCode] = useState('');
  const [docs, setDocs] = useState<AirlinePolicyDocument[]>([]);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [actionMenuOpen, setActionMenuOpen] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [previewDoc, setPreviewDoc] = useState<{
    document: AirlinePolicyDocument;
    chunks: PolicyChunkPreview[];
  } | null>(null);

  const load = async () => {
    try {
      const res = await api.opsPolicies(false);
      setAirlineName(res.airline_name);
      setAirlineCode(res.airline_code);
      setDocs(res.documents);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load company policies.');
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError('Please choose your Company Policy PDF file.');
      return;
    }
    setUploading(true);
    setFeedback(null);
    setError(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('policy_category', 'GENERAL');
      fd.append(
        'document_name',
        airlineName ? `${airlineName} Company Policy Manual` : file.name.replace(/\.pdf$/i, '')
      );
      fd.append('scope', 'AIRLINE');
      fd.append('activate_on_success', 'true');

      const created = await api.opsUploadPolicy(fd);
      if (created.processing_status === 'COMPLETED') {
        setFeedback(
          `Uploaded & activated ${airlineName} Policy Manual v${created.version} (${created.page_count} pages, ${created.chunk_count} searchable sections).`
        );
      } else {
        setError(
          `Version v${created.version} failed to process; your previous active policy remains intact. (${created.error_message || 'Indexing error'})`
        );
      }
      setFile(null);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Policy upload failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleActivate = async (docId: string) => {
    setFeedback(null);
    setError(null);
    setActionMenuOpen(null);
    try {
      const res = await api.opsActivatePolicy(docId);
      setFeedback(`Restored ${res.document_name} v${res.version} as the active company policy.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Activation failed.');
    }
  };

  const handleArchive = async (docId: string) => {
    setFeedback(null);
    setError(null);
    setActionMenuOpen(null);
    try {
      const res = await api.opsArchivePolicy(docId);
      setFeedback(`Archived ${res.document_name} v${res.version}.`);
      await load();
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Archive failed.');
    }
  };

  const handleDownload = async (doc: AirlinePolicyDocument) => {
    setActionMenuOpen(null);
    try {
      const blob = await api.opsDownloadPolicyBlob(doc.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${doc.airline_code}_Company_Policy_v${doc.version}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Download failed.');
    }
  };

  const openPreview = async (docId: string) => {
    setActionMenuOpen(null);
    try {
      setPreviewDoc(await api.opsPolicyDetail(docId));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load indexed policy sections.');
    }
  };

  const activeDoc = docs.find((d) => d.is_active) ?? null;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card-navy">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '12px',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
              <Building2 size={16} />
              <span style={{ fontSize: '12px', fontWeight: 700, letterSpacing: '0.06em', opacity: 0.9 }}>
                COMPANY: {airlineName ? `${airlineName.toUpperCase()} (${airlineCode})` : 'LOADING...'}
              </span>
            </div>
            <h2 style={{ margin: '0 0 4px', fontSize: '22px' }}>
              {airlineName ? `${airlineName} Company Policies` : 'Company Policies'}
            </h2>
            <div style={{ fontSize: '13px', opacity: 0.84 }}>
              Upload your airline&apos;s official Passenger Disruption Policy PDF manual. The AI Assistant
              uses this document automatically when assisting {airlineName || 'your'} passengers.
            </div>
          </div>

          <button
            type="button"
            className="btn btn-outline"
            style={{ background: 'rgba(255,255,255,0.1)', color: '#fff', borderColor: 'rgba(255,255,255,0.25)' }}
            onClick={() => setShowHistory((v) => !v)}
          >
            <History size={15} />
            {showHistory ? 'Hide Version History' : `Policy Versions (${docs.length})`}
          </button>
        </div>
      </div>

      <div className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '12px' }}>
          <UploadCloud size={20} color="var(--navy-900)" />
          <div>
            <h3 style={{ margin: 0, fontSize: '17px' }}>
              {activeDoc ? 'Replace Company Policy Manual (Creates New Version)' : 'Upload Company Policy Manual (PDF)'}
            </h3>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Single unified PDF containing delay, cancellation, voucher, rebooking, and regulatory rules for {airlineName || 'your airline'}.
            </div>
          </div>
        </div>

        <form
          onSubmit={handleUpload}
          style={{ display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' }}
        >
          <input
            className="input"
            style={{ flex: '1 1 320px' }}
            type="file"
            accept=".pdf,application/pdf"
            onChange={(e) => {
              setFile(e.target.files?.[0] || null);
              if (error) setError(null);
            }}
            required
          />
          <button className="btn btn-primary" type="submit" disabled={uploading || !file}>
            <UploadCloud size={16} />
            {uploading ? 'Processing & Indexing PDF...' : `Upload ${airlineCode || ''} Policy PDF`}
          </button>
        </form>

        {feedback && <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>{feedback}</div>}
        {error && <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>{error}</div>}
      </div>

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <FileText size={20} color="var(--navy-900)" />
            <h3 style={{ margin: 0, fontSize: '17px' }}>Active {airlineName || ''} Policy Manual</h3>
          </div>

          {activeDoc && (
            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() =>
                  setActionMenuOpen((cur) => (cur === activeDoc.id ? null : activeDoc.id))
                }
                aria-label="Policy Actions Menu"
              >
                <Menu size={16} /> Actions
              </button>
              {actionMenuOpen === activeDoc.id && (
                <div
                  style={{
                    position: 'absolute',
                    right: 0,
                    top: '110%',
                    minWidth: '190px',
                    background: '#fff',
                    border: '1px solid var(--slate-200)',
                    borderRadius: '10px',
                    boxShadow: 'var(--shadow-md)',
                    padding: '6px',
                    zIndex: 20,
                    display: 'grid',
                    gap: '4px',
                  }}
                >
                  <button
                    type="button"
                    className="btn btn-outline"
                    style={{ justifyContent: 'flex-start', border: 'none' }}
                    onClick={() => void openPreview(activeDoc.id)}
                  >
                    <Eye size={14} /> Inspect Indexed Sections
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline"
                    style={{ justifyContent: 'flex-start', border: 'none' }}
                    onClick={() => void handleDownload(activeDoc)}
                  >
                    <Download size={14} /> Download Original PDF
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline"
                    style={{ justifyContent: 'flex-start', border: 'none', color: 'var(--red-600)' }}
                    onClick={() => void handleArchive(activeDoc.id)}
                  >
                    <Archive size={14} /> Archive This Version
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        {activeDoc ? (
          <div
            style={{
              marginTop: '14px',
              padding: '16px',
              borderRadius: '12px',
              background: 'var(--slate-50)',
              border: '1px solid var(--slate-200)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
            }}
          >
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                <strong style={{ fontSize: '16px' }}>{activeDoc.document_name}</strong>
                <span className="badge badge-green">ACTIVE • v{activeDoc.version}</span>
                <StatusBadge status={activeDoc.processing_status} />
              </div>
              <div style={{ fontSize: '13px', color: 'var(--slate-500)', marginTop: '6px' }}>
                {activeDoc.page_count} pages • {activeDoc.chunk_count} indexed policy chunks • Uploaded{' '}
                {formatDateTime(activeDoc.uploaded_at)}
              </div>
            </div>

            <div style={{ display: 'flex', gap: '8px' }}>
              <button className="btn btn-outline" onClick={() => void openPreview(activeDoc.id)}>
                <Eye size={14} /> View Sections
              </button>
              <button className="btn btn-outline" onClick={() => void handleDownload(activeDoc)}>
                <Download size={14} /> Download PDF
              </button>
            </div>
          </div>
        ) : (
          <div style={{ fontSize: '14px', color: 'var(--slate-500)', marginTop: '12px' }}>
            No active policy manual uploaded for {airlineName || 'this airline'} yet. Upload a PDF above to enable company-specific AI policy answers.
          </div>
        )}
      </div>

      {(showHistory || (!activeDoc && docs.length > 0)) && (
        <div className="card">
          <h3 style={{ margin: '0 0 12px', fontSize: '17px' }}>
            {airlineName || ''} Policy Version History ({docs.length})
          </h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Document</th>
                  <th>Status</th>
                  <th>Pages / Chunks</th>
                  <th>Uploaded</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}>
                    <td className="mono">
                      <strong>v{d.version}</strong>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{d.document_name}</div>
                      {d.error_message && (
                        <div style={{ fontSize: '11px', color: 'var(--red-600)' }}>
                          {d.error_message}
                        </div>
                      )}
                    </td>
                    <td>
                      <StatusBadge status={d.lifecycle_status} />
                    </td>
                    <td>
                      {d.page_count}p / {d.chunk_count} ch
                    </td>
                    <td style={{ fontSize: '12px' }}>{formatDateTime(d.uploaded_at)}</td>
                    <td>
                      <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                        <button
                          className="btn btn-outline"
                          style={{ padding: '5px 8px', fontSize: '12px' }}
                          onClick={() => void openPreview(d.id)}
                        >
                          <Eye size={13} /> Sections
                        </button>
                        <button
                          className="btn btn-outline"
                          style={{ padding: '5px 8px', fontSize: '12px' }}
                          onClick={() => void handleDownload(d)}
                        >
                          <Download size={13} /> PDF
                        </button>
                        {!d.is_active && d.processing_status === 'COMPLETED' && (
                          <button
                            className="btn btn-success"
                            style={{ padding: '5px 8px', fontSize: '12px' }}
                            onClick={() => void handleActivate(d.id)}
                          >
                            {d.lifecycle_status === 'ARCHIVED' ? (
                              <RotateCcw size={13} />
                            ) : (
                              <CheckCircle size={13} />
                            )}
                            Restore Active
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {previewDoc && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
            <h3 style={{ margin: 0 }}>
              Indexed Policy Sections: {previewDoc.document.document_name} (v{previewDoc.document.version})
            </h3>
            <button className="btn btn-outline" onClick={() => setPreviewDoc(null)}>
              <X size={15} /> Close
            </button>
          </div>
          <div style={{ display: 'grid', gap: '10px', maxHeight: '420px', overflowY: 'auto' }}>
            {previewDoc.chunks.map((c) => (
              <div
                key={c.id}
                style={{
                  padding: '10px 12px',
                  borderRadius: '10px',
                  border: '1px solid var(--slate-200)',
                  background: 'var(--slate-50)',
                }}
              >
                <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--navy-900)' }}>
                  Section #{c.chunk_index + 1} • Page {c.page_range} • {c.section_heading}
                </div>
                <pre
                  style={{
                    whiteSpace: 'pre-wrap',
                    fontFamily: 'inherit',
                    fontSize: '13px',
                    margin: '6px 0 0',
                  }}
                >
                  {c.chunk_text}
                </pre>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
