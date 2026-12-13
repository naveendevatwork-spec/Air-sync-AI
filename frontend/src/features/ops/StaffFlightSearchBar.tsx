import { useMemo, useState } from 'react';
import { ArrowLeftRight, Calendar, RotateCcw, Search, X } from 'lucide-react';
import type { Airport } from '../../types';

export interface StaffFlightSearchOverrides {
  origin?: string;
  destination?: string;
  date?: string;
}

interface StaffFlightSearchBarProps {
  airports: Airport[];
  origin: string;
  destination: string;
  date: string;
  status?: string;
  query?: string;
  showAdvanced?: boolean;
  loading?: boolean;
  onOriginChange: (value: string) => void;
  onDestinationChange: (value: string) => void;
  onDateChange: (value: string) => void;
  onStatusChange?: (value: string) => void;
  onQueryChange?: (value: string) => void;
  onSearch: (overrides?: StaffFlightSearchOverrides) => void;
  onReset: () => void;
}

const normalizeAirportCode = (raw: string): string =>
  raw.trim().toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 3);

const localTodayIso = (): string => {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
};

interface AirportComboboxProps {
  label: string;
  value: string;
  airports: Airport[];
  placeholder: string;
  onChange: (code: string) => void;
}

const AirportCombobox = ({
  label,
  value,
  airports,
  placeholder,
  onChange,
}: AirportComboboxProps) => {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState('');

  const selected = airports.find((a) => a.code === value);
  const displayValue = open
    ? typed
    : selected
      ? `${selected.city} (${selected.code})`
      : value;

  const filtered = useMemo(() => {
    const q = typed.trim().toLowerCase();
    if (!q) return airports;
    return airports.filter(
      (a) =>
        a.code.toLowerCase().includes(q) ||
        a.city.toLowerCase().includes(q) ||
        a.name.toLowerCase().includes(q)
    );
  }, [airports, typed]);

  return (
    <div style={{ position: 'relative' }}>
      <label className="label" style={{ marginBottom: '4px' }}>
        {label}
      </label>
      <div style={{ position: 'relative' }}>
        <input
          className="input"
          value={displayValue}
          placeholder={placeholder}
          style={{ fontWeight: 600, paddingRight: value ? '28px' : undefined }}
          onFocus={() => {
            setTyped(value);
            setOpen(true);
          }}
          onBlur={() => {
            window.setTimeout(() => setOpen(false), 160);
          }}
          onChange={(e) => {
            const raw = e.target.value;
            setTyped(raw);
            setOpen(true);
            const trimmed = raw.trim();
            if (!trimmed) {
              onChange('');
              return;
            }
            const upper = normalizeAirportCode(trimmed);
            const exact = airports.find(
              (a) => a.code === upper || a.city.toLowerCase() === trimmed.toLowerCase()
            );
            if (exact) {
              onChange(exact.code);
            } else if (/^[A-Za-z0-9]{3}$/.test(trimmed)) {
              onChange(upper);
            }
          }}
        />
        {value && (
          <button
            type="button"
            title={`Clear ${label}`}
            onMouseDown={(e) => {
              e.preventDefault();
              setTyped('');
              onChange('');
            }}
            style={{
              position: 'absolute',
              right: '8px',
              top: '50%',
              transform: 'translateY(-50%)',
              border: 'none',
              background: 'transparent',
              color: '#64748b',
              cursor: 'pointer',
              padding: 0,
              display: 'grid',
              placeItems: 'center',
            }}
          >
            <X size={14} />
          </button>
        )}
      </div>

      {open && (
        <div
          style={{
            position: 'absolute',
            top: 'calc(100% + 4px)',
            left: 0,
            right: 0,
            minWidth: '240px',
            maxHeight: '230px',
            overflowY: 'auto',
            background: '#ffffff',
            border: '1px solid #cbd5e1',
            borderRadius: '10px',
            boxShadow: '0 10px 25px rgba(15, 23, 42, 0.12)',
            zIndex: 40,
          }}
        >
          {filtered.length === 0 ? (
            <div style={{ padding: '10px 12px', fontSize: '12px', color: '#64748b' }}>
              {normalizeAirportCode(typed).length === 3
                ? `Use custom airport code ${normalizeAirportCode(typed)}`
                : 'Type city name or 3-letter IATA code'}
            </div>
          ) : (
            filtered.map((a) => (
              <button
                key={a.code}
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onChange(a.code);
                  setTyped('');
                  setOpen(false);
                }}
                style={{
                  width: '100%',
                  textAlign: 'left',
                  padding: '8px 12px',
                  border: 'none',
                  borderBottom: '1px solid #f1f5f9',
                  background: a.code === value ? '#eff6ff' : '#ffffff',
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '8px',
                }}
              >
                <div>
                  <div style={{ fontSize: '13px', fontWeight: 700, color: '#0f172a' }}>
                    {a.city}
                  </div>
                  <div style={{ fontSize: '11px', color: '#64748b' }}>{a.name}</div>
                </div>
                <span className="badge badge-sky mono">{a.code}</span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
};

export const StaffFlightSearchBar = ({
  airports,
  origin,
  destination,
  date,
  status = '',
  query = '',
  showAdvanced = false,
  loading = false,
  onOriginChange,
  onDestinationChange,
  onDateChange,
  onStatusChange,
  onQueryChange,
  onSearch,
  onReset,
}: StaffFlightSearchBarProps) => {
  const todayIso = localTodayIso();
  const hasFilters = Boolean(origin || destination || date || status || query);

  const handleSwap = () => {
    const nextOrigin = destination;
    const nextDestination = origin;
    onOriginChange(nextOrigin);
    onDestinationChange(nextDestination);
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSearch();
      }}
      style={{
        background: '#f8fafc',
        border: '1px solid var(--slate-200, #e2e8f0)',
        borderRadius: '12px',
        padding: '14px',
        marginBottom: '16px',
      }}
    >
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: showAdvanced
            ? 'minmax(150px, 1.15fr) auto minmax(150px, 1.15fr) minmax(155px, 1.1fr) minmax(130px, 1fr) minmax(145px, 1.1fr) auto'
            : 'minmax(160px, 1.2fr) auto minmax(160px, 1.2fr) minmax(165px, 1.15fr) auto',
          gap: '10px',
          alignItems: 'end',
        }}
      >
        <AirportCombobox
          label="From (Origin)"
          value={origin}
          airports={airports}
          placeholder="City or code (e.g. TRV)"
          onChange={onOriginChange}
        />

        <button
          type="button"
          className="btn btn-outline"
          onClick={handleSwap}
          title="Swap origin and destination"
          style={{ height: '38px', padding: '0 10px' }}
        >
          <ArrowLeftRight size={15} />
        </button>

        <AirportCombobox
          label="To (Destination)"
          value={destination}
          airports={airports}
          placeholder="City or code (e.g. DEL)"
          onChange={onDestinationChange}
        />

        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
            <label className="label" style={{ marginBottom: 0 }}>
              Departure Date
            </label>
            <button
              type="button"
              onClick={() => {
                onDateChange(todayIso);
                onSearch({ date: todayIso });
              }}
              style={{
                border: 'none',
                background: 'transparent',
                color: '#2563eb',
                fontSize: '0.72rem',
                fontWeight: 600,
                cursor: 'pointer',
                padding: 0,
              }}
            >
              Today
            </button>
          </div>
          <input
            type="date"
            className="input"
            value={date}
            onChange={(e) => {
              const nextDate = e.target.value;
              onDateChange(nextDate);
              if (!nextDate || /^\d{4}-\d{2}-\d{2}$/.test(nextDate)) {
                onSearch({ date: nextDate });
              }
            }}
          />
        </div>

        {showAdvanced && onStatusChange && (
          <div>
            <label className="label" style={{ marginBottom: '4px' }}>
              Status
            </label>
            <select
              className="select"
              value={status}
              onChange={(e) => onStatusChange(e.target.value)}
            >
              <option value="">All Statuses</option>
              <option value="ON_TIME">ON TIME</option>
              <option value="BOARDING">BOARDING</option>
              <option value="DELAYED">DELAYED</option>
              <option value="CANCELLED">CANCELLED</option>
              <option value="DEPARTED">DEPARTED</option>
              <option value="LANDED">LANDED</option>
            </select>
          </div>
        )}

        {showAdvanced && onQueryChange && (
          <div>
            <label className="label" style={{ marginBottom: '4px' }}>
              Flight / Gate
            </label>
            <input
              className="input"
              value={query}
              onChange={(e) => onQueryChange(e.target.value)}
              placeholder="e.g. AI830, Gate B2"
            />
          </div>
        )}

        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
          <button
            type="submit"
            className="btn btn-primary"
            disabled={loading}
            style={{ height: '38px', whiteSpace: 'nowrap' }}
          >
            <Search size={14} /> {loading ? 'Fetching...' : 'Fetch Flights'}
          </button>
          {hasFilters && (
            <button
              type="button"
              className="btn btn-outline"
              onClick={onReset}
              disabled={loading}
              title="Clear filters"
              style={{ height: '38px', whiteSpace: 'nowrap' }}
            >
              <RotateCcw size={14} /> Clear
            </button>
          )}
        </div>
      </div>

      <div className="ops-muted" style={{ marginTop: '8px', display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.76rem' }}>
        <Calendar size={12} />
        <span>
          Select <strong>From</strong>, <strong>To</strong>, and/or <strong>Departure Date</strong> to fetch live OAG schedules &amp; airline bookings (e.g. <strong>Thiruvananthapuram (TRV) → New Delhi (DEL)</strong>).
        </span>
      </div>
    </form>
  );
};
