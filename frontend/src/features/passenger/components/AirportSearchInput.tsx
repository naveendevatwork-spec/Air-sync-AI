import React, { useMemo, useState } from 'react';
import { MapPin } from 'lucide-react';
import type { Airport } from '../../../types';

interface Props {
  label: string;
  value: string;
  airports: Airport[];
  placeholder?: string;
  onChange: (code: string) => void;
}

export const AirportSearchInput: React.FC<Props> = ({
  label,
  value,
  airports,
  placeholder = 'City or airport code',
  onChange,
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');

  const selected = airports.find((a) => a.code === value);
  const displayValue = open
    ? query
    : selected
      ? `${selected.city} (${selected.code})`
      : value;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return airports;
    return airports.filter(
      (a) =>
        a.code.toLowerCase().includes(q) ||
        a.city.toLowerCase().includes(q) ||
        a.name.toLowerCase().includes(q)
    );
  }, [airports, query]);

  return (
    <div className="pax-autocomplete-wrap">
      <label className="label">{label}</label>
      <div style={{ position: 'relative' }}>
        <input
          className="input"
          style={{ minHeight: '44px', paddingRight: '34px', fontWeight: 600 }}
          value={displayValue}
          placeholder={placeholder}
          onFocus={() => {
            setQuery('');
            setOpen(true);
          }}
          onBlur={() => {
            window.setTimeout(() => setOpen(false), 160);
          }}
          onChange={(e) => {
            const next = e.target.value;
            setQuery(next);
            const upper = next.trim().toUpperCase();
            if (airports.some((a) => a.code === upper)) {
              onChange(upper);
            }
          }}
        />
        <MapPin
          size={15}
          color="#94a3b8"
          style={{ position: 'absolute', right: '11px', top: '50%', transform: 'translateY(-50%)', pointerEvents: 'none' }}
        />
      </div>

      {open && (
        <div className="pax-autocomplete-list">
          {filtered.length === 0 ? (
            <div style={{ padding: '10px 12px', fontSize: '12px', color: 'var(--pax-muted)' }}>
              No matching airports
            </div>
          ) : (
            filtered.map((a) => (
              <button
                key={a.code}
                type="button"
                className="pax-autocomplete-item"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onChange(a.code);
                  setQuery('');
                  setOpen(false);
                }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: '13px', color: 'var(--pax-navy-900)' }}>
                    {a.city}, {a.country}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--pax-muted)' }}>{a.name}</div>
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
