import React, { useEffect, useState } from 'react';
import { Plane } from 'lucide-react';
import { api } from '../../services/api';
import { StatusBadge } from '../../components/StatusBadge';
import { formatDateTime, formatTime } from '../../utils/format';
import type { Flight } from '../../types';

export const FlightStatusPage: React.FC<{ refreshKey: number }> = ({ refreshKey }) => {
  const [flights, setFlights] = useState<Flight[]>([]);
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [airlineCode, setAirlineCode] = useState('');
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const data = await api.getFlights(
        origin || undefined,
        destination || undefined,
        airlineCode || undefined
      );
      setFlights(data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
  }, [refreshKey, origin, destination, airlineCode]);

  return (
    <div className="card">
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
          marginBottom: '18px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <Plane size={20} color="var(--navy-900)" />
          <div>
            <h2 style={{ margin: 0, fontSize: '20px' }}>Live Flight Status Board</h2>
            <div style={{ fontSize: '13px', color: 'var(--slate-500)' }}>
              Redis-cached schedule snapshots synchronized with Operations Control
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <select
            className="select"
            style={{ width: '150px' }}
            value={airlineCode}
            onChange={(e) => setAirlineCode(e.target.value)}
          >
            <option value="">All Airlines</option>
            <option value="AI">Air India (AI)</option>
            <option value="6E">IndiGo (6E)</option>
            <option value="QP">Akasa Air (QP)</option>
            <option value="SG">SpiceJet (SG)</option>
            <option value="EK">Emirates (EK)</option>
          </select>
          <select
            className="select"
            style={{ width: '130px' }}
            value={origin}
            onChange={(e) => setOrigin(e.target.value)}
          >
            <option value="">All Origins</option>
            <option value="TRV">TRV</option>
            <option value="BOM">BOM</option>
            <option value="BLR">BLR</option>
            <option value="DEL">DEL</option>
          </select>
          <select
            className="select"
            style={{ width: '150px' }}
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
          >
            <option value="">All Destinations</option>
            <option value="DEL">DEL</option>
            <option value="DXB">DXB</option>
            <option value="BOM">BOM</option>
          </select>
        </div>
      </div>

      {loading ? (
        <p>Loading flights...</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Flight</th>
                <th>Route</th>
                <th>Scheduled</th>
                <th>Updated</th>
                <th>Delay</th>
                <th>Terminal / Gate</th>
                <th>Seats</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {flights.map((fl) => (
                <tr key={fl.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>{fl.flight_number}</div>
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                      {fl.airline_name || fl.airline_code}
                    </div>
                  </td>
                  <td>
                    <strong>
                      {fl.origin_code} → {fl.destination_code}
                    </strong>
                    <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
                      {fl.stops === 0 ? 'Nonstop' : `${fl.stops} stop`}
                    </div>
                  </td>
                  <td>
                    <div>
                      {formatTime(fl.scheduled_departure)} → {formatTime(fl.scheduled_arrival)}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--slate-500)' }}>
                      {formatDateTime(fl.scheduled_departure)}
                    </div>
                  </td>
                  <td>
                    <strong>
                      {formatTime(fl.estimated_departure)} → {formatTime(fl.estimated_arrival)}
                    </strong>
                  </td>
                  <td>
                    {fl.delay_minutes > 0 ? (
                      <span style={{ color: 'var(--amber-600)', fontWeight: 600 }}>
                        +{fl.delay_minutes} min
                      </span>
                    ) : (
                      '0 min'
                    )}
                  </td>
                  <td>
                    {fl.terminal} / Gate <strong>{fl.gate}</strong>
                  </td>
                  <td>
                    {fl.available_seats} / {fl.total_seats}
                  </td>
                  <td>
                    <StatusBadge status={fl.status} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
