import React, { useEffect, useState } from 'react';
import { Luggage, Search } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime } from '../../utils/format';
import type { BaggageRecord } from '../../types';

export const OpsBaggagePage: React.FC<{ refreshKey: number; onMutated: () => void }> = ({
  refreshKey,
  onMutated,
}) => {
  const [records, setRecords] = useState<BaggageRecord[]>([]);
  const [query, setQuery] = useState('');
  const [selectedTag, setSelectedTag] = useState('');
  const [stage, setStage] = useState('TRANSFER');
  const [location, setLocation] = useState('Baggage Transfer Pier — Belt 4');
  const [transferFlight, setTransferFlight] = useState('');
  const [notes, setNotes] = useState('Rerouted baggage container via operations simulator');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async (q?: string) => {
    try {
      setError(null);
      const list = await api.opsBaggageList(q);
      setRecords(list);
      if (list.length > 0 && !selectedTag) {
        setSelectedTag(list[0].baggage_tag);
      }
    } catch (err) {
      setRecords([]);
      setError(err instanceof Error ? err.message : 'Unable to load baggage records');
    }
  };

  useEffect(() => {
    void load(query || undefined);
  }, [refreshKey]);

  const handleScan = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTag) return;
    setFeedback(null);
    setError(null);
    try {
      await api.opsBaggageScan({
        baggage_tag: selectedTag,
        stage,
        location,
        transfer_flight_number: transferFlight || undefined,
        notes,
      });
      setFeedback(
        `Recorded ${stage} simulated scan for ${selectedTag} into MongoDB Atlas & Kafka baggage-events.`
      );
      await load(query || undefined);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to record baggage scan');
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      <div className="card">
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '8px',
            marginBottom: '14px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <Luggage size={20} color="var(--navy-900)" />
            <h2 style={{ margin: 0, fontSize: '20px' }}>Baggage Operations & Scan Simulator</h2>
          </div>
          <span className="badge badge-amber">SIMULATED AIRPORT SCANNER (MONGODB ATLAS)</span>
        </div>

        <form onSubmit={handleScan} className="grid grid-4">
          <div>
            <label className="label">Baggage Tag (Airline-Scoped)</label>
            <select
              className="select"
              value={selectedTag}
              onChange={(e) => setSelectedTag(e.target.value)}
            >
              {records.map((r) => (
                <option key={r.baggage_tag} value={r.baggage_tag}>
                  {r.baggage_tag} ({r.pnr} • {r.associated_flight})
                </option>
              ))}
              {records.length === 0 && <option value="">No baggage records for your airline</option>}
            </select>
          </div>
          <div>
            <label className="label">Scan Stage</label>
            <select className="select" value={stage} onChange={(e) => setStage(e.target.value)}>
              <option value="CHECKED_IN">CHECKED_IN</option>
              <option value="SECURITY_SCREENING">SECURITY_SCREENING</option>
              <option value="LOADED">LOADED</option>
              <option value="IN_TRANSIT">IN_TRANSIT</option>
              <option value="TRANSFER">TRANSFER</option>
              <option value="ARRIVED">ARRIVED</option>
              <option value="CAROUSEL">CAROUSEL</option>
              <option value="EXCEPTION">EXCEPTION (Missing / Misrouted)</option>
            </select>
          </div>
          <div>
            <label className="label">Scan Location</label>
            <input
              className="input"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="label">Transfer Flight (optional)</label>
            <input
              className="input"
              value={transferFlight}
              placeholder="e.g. AI509 or 6E809"
              onChange={(e) => setTransferFlight(e.target.value)}
            />
          </div>
          <div style={{ gridColumn: '1 / -1', display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
            <input
              className="input"
              style={{ flex: 1 }}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Operational scan notes"
            />
            <button className="btn btn-primary" type="submit" disabled={!selectedTag}>
              Record Simulated Baggage Scan
            </button>
          </div>
        </form>

        {feedback && (
          <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>
            {feedback}
          </div>
        )}
        {error && (
          <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>
            {error}
          </div>
        )}
      </div>

      <div className="card">
        <div style={{ display: 'flex', gap: '10px', marginBottom: '14px' }}>
          <input
            className="input"
            placeholder="Search by baggage tag, PNR, passenger, or flight..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="btn btn-outline" onClick={() => void load(query || undefined)}>
            <Search size={15} /> Search
          </button>
        </div>

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Tag</th>
                <th>PNR / Passenger</th>
                <th>Flight</th>
                <th>Current Stage</th>
                <th>Location</th>
                <th>Transfer Status</th>
                <th>Last Scan</th>
              </tr>
            </thead>
            <tbody>
              {records.map((r) => (
                <tr key={r.baggage_tag}>
                  <td className="mono">
                    <strong>{r.baggage_tag}</strong>
                  </td>
                  <td>
                    <span className="mono">{r.pnr}</span> • {r.passenger_name}
                  </td>
                  <td>{r.associated_flight}</td>
                  <td>
                    <StatusBadge status={r.current_stage} />
                  </td>
                  <td>{r.current_location}</td>
                  <td>
                    <StatusBadge status={r.transfer_status} />
                  </td>
                  <td>{formatDateTime(r.last_scan)}</td>
                </tr>
              ))}
              {records.length === 0 && (
                <tr>
                  <td colSpan={7} style={{ textAlign: 'center', color: 'var(--slate-500)', padding: '20px' }}>
                    No checked baggage records found for this airline.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
