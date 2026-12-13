import React, { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Luggage, RefreshCw, Search } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BaggageRecord } from '../../types';

const STATUS_OPTIONS: Array<{ value: string; label: string; defaultLoc: (fn: string) => string }> = [
  { value: 'NOT_RECEIVED', label: 'Not Received', defaultLoc: () => 'Awaiting drop-off at airport counter' },
  { value: 'CHECKED_IN', label: 'Checked In / Received', defaultLoc: () => 'Airport Check-In Counter' },
  { value: 'LOADED', label: 'Loaded on Aircraft', defaultLoc: (fn) => `Aircraft Cargo Hold (${fn})` },
  { value: 'IN_TRANSIT', label: 'In Transit', defaultLoc: (fn) => `En Route (${fn})` },
  { value: 'ARRIVED', label: 'Arrived at Destination', defaultLoc: () => 'Arrival Baggage Belt' },
  { value: 'AVAILABLE_FOR_COLLECTION', label: 'Ready for Collection', defaultLoc: () => 'Baggage Claim Carousel 2' },
  { value: 'DELAYED', label: 'Delayed', defaultLoc: () => 'Transfer Sortation Hold' },
  { value: 'MISSING', label: 'Missing / Escalated', defaultLoc: () => 'Baggage Assistance Desk' },
];

export const OpsBaggagePage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [records, setRecords] = useState<BaggageRecord[]>([]);
  const [selectedTag, setSelectedTag] = useState('');
  const [query, setQuery] = useState('');
  const [flightFilter, setFlightFilter] = useState('');
  const [loading, setLoading] = useState(true);

  const [stage, setStage] = useState('CHECKED_IN');
  const [location, setLocation] = useState('Airport Check-In Counter');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async (q?: string, fn?: string) => {
    setLoading(true);
    try {
      setError(null);
      const list = await api.opsBaggageList(q, fn);
      setRecords(list);
      if (list.length > 0 && (!selectedTag || !list.some((r) => r.baggage_tag === selectedTag))) {
        setSelectedTag(list[0].baggage_tag);
      }
    } catch (err) {
      setRecords([]);
      setError(err instanceof Error ? err.message : 'Unable to load baggage records.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(query || undefined, flightFilter || undefined);
  }, [refreshKey]);

  const activeRecord = useMemo(
    () => records.find((r) => r.baggage_tag === selectedTag) ?? records[0] ?? null,
    [records, selectedTag]
  );

  const uniqueFlights = useMemo(
    () => Array.from(new Set(records.map((r) => r.associated_flight))).sort(),
    [records]
  );

  const handleStageSelect = (nextStage: string) => {
    setStage(nextStage);
    const opt = STATUS_OPTIONS.find((s) => s.value === nextStage);
    if (opt) {
      setLocation(opt.defaultLoc(activeRecord?.associated_flight || 'Flight'));
    }
  };

  const handleUpdateStatus = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeRecord) return;
    setSubmitting(true);
    setFeedback(null);
    setError(null);
    try {
      await api.opsBaggageScan({
        baggage_tag: activeRecord.baggage_tag,
        stage,
        location: location.trim() || 'Airport Baggage Handling',
        notes: notes.trim() || undefined,
      });
      setFeedback(
        `Updated ${activeRecord.baggage_tag} (${activeRecord.passenger_name}) to ${stage.replaceAll('_', ' ')}. Passenger dashboard updated.`
      );
      setNotes('');
      await load(query || undefined, flightFilter || undefined);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update baggage status.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div className="ops-header">
        <div>
          <h1 style={{ margin: '0 0 4px', fontSize: '22px', color: 'var(--navy-900)' }}>
            Baggage Operations
          </h1>
          <div className="ops-muted">
            Select a passenger bag and update its live status — changes reflect immediately in the passenger dashboard.
          </div>
        </div>
        <span className="badge badge-sky">LIVE BAGGAGE SYNC</span>
      </div>

      {feedback && (
        <div className="alert-banner alert-sky" style={{ marginBottom: 0 }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <CheckCircle2 size={16} /> {feedback}
          </span>
        </div>
      )}
      {error && <div className="alert-banner alert-red" style={{ marginBottom: 0 }}>{error}</div>}

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        {/* Left: Baggage List */}
        <div className="card">
          <div className="ops-header" style={{ marginBottom: '12px' }}>
            <h2 className="ops-section-title" style={{ fontSize: '17px' }}>
              Passenger Bags ({records.length})
            </h2>
            <button
              type="button"
              className="btn btn-sm btn-outline"
              onClick={() => void load(query || undefined, flightFilter || undefined)}
            >
              <RefreshCw size={13} /> Refresh
            </button>
          </div>

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '12px' }}>
            <input
              className="input"
              style={{ flex: 1, minWidth: '160px' }}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void load(query || undefined, flightFilter || undefined);
              }}
              placeholder="Search name, PNR, bag tag..."
            />
            <select
              className="select"
              style={{ width: '130px' }}
              value={flightFilter}
              onChange={(e) => {
                const fn = e.target.value;
                setFlightFilter(fn);
                void load(query || undefined, fn || undefined);
              }}
            >
              <option value="">All Flights</option>
              {uniqueFlights.map((fn) => (
                <option key={fn} value={fn}>
                  {fn}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-outline"
              onClick={() => void load(query || undefined, flightFilter || undefined)}
            >
              <Search size={14} />
            </button>
          </div>

          {loading ? (
            <div className="ops-muted" style={{ padding: '24px', textAlign: 'center' }}>
              Loading baggage records...
            </div>
          ) : records.length === 0 ? (
            <div className="ops-muted" style={{ padding: '24px', textAlign: 'center' }}>
              No baggage records matched your filter.
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Bag Tag &amp; PNR</th>
                    <th>Passenger &amp; Flight</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((r) => {
                    const isSelected = activeRecord?.baggage_tag === r.baggage_tag;
                    return (
                      <tr
                        key={r.baggage_tag}
                        onClick={() => setSelectedTag(r.baggage_tag)}
                        style={{
                          cursor: 'pointer',
                          background: isSelected ? 'var(--sky-100)' : undefined,
                        }}
                      >
                        <td>
                          <div className="mono" style={{ fontWeight: 700 }}>{r.baggage_tag}</div>
                          <div className="mono" style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                            PNR {r.pnr}
                          </div>
                        </td>
                        <td>
                          <div style={{ fontWeight: 600 }}>{r.passenger_name}</div>
                          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                            {r.associated_flight} • {r.current_location}
                          </div>
                        </td>
                        <td>
                          <StatusBadge status={r.current_stage} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Right: Simple Quick Status Update + History */}
        <div className="card">
          {!activeRecord ? (
            <div className="ops-muted" style={{ padding: '28px', textAlign: 'center' }}>
              Select a passenger bag on the left to update its status.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              <div className="ops-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Luggage size={18} color="var(--navy-900)" />
                  <div>
                    <div style={{ fontWeight: 700, fontSize: '16px' }}>
                      {activeRecord.passenger_name} • <span className="mono">{activeRecord.baggage_tag}</span>
                    </div>
                    <div className="ops-muted">
                      PNR <span className="mono">{activeRecord.pnr}</span> • Flight {activeRecord.associated_flight}
                    </div>
                  </div>
                </div>
                <StatusBadge status={activeRecord.current_stage} />
              </div>

              <form onSubmit={handleUpdateStatus} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                <div>
                  <label className="label">Update Baggage Status</label>
                  <select
                    className="select"
                    value={stage}
                    onChange={(e) => handleStageSelect(e.target.value)}
                  >
                    {STATUS_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="label">Location</label>
                  <input
                    className="input"
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    placeholder="e.g. TRV Check-In Desk / DEL Belt 2"
                    required
                  />
                </div>

                <div>
                  <label className="label">Note (optional)</label>
                  <input
                    className="input"
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Optional short note for passenger"
                  />
                </div>

                <button className="btn btn-primary" type="submit" disabled={submitting}>
                  {submitting ? 'Updating...' : 'Update Baggage Status'}
                </button>
              </form>

              <div style={{ borderTop: '1px solid var(--slate-200)', paddingTop: '12px' }}>
                <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--slate-500)', marginBottom: '8px' }}>
                  RECENT UPDATES ({activeRecord.events.length})
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {[...activeRecord.events]
                    .reverse()
                    .slice(0, 5)
                    .map((ev) => (
                      <div
                        key={ev.id}
                        style={{
                          padding: '9px 12px',
                          borderRadius: '8px',
                          background: 'var(--slate-50)',
                          border: '1px solid var(--slate-200)',
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          gap: '8px',
                        }}
                      >
                        <div>
                          <div style={{ fontSize: '13px', fontWeight: 600 }}>{ev.location}</div>
                          <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                            {formatDateTime(ev.timestamp)}
                          </div>
                        </div>
                        <StatusBadge status={ev.stage} />
                      </div>
                    ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
