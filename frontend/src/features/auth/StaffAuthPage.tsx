import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertCircle, Building2, Shield } from 'lucide-react';
import { api, saveAuth } from '../../services/api';
import { getPortalUrl } from '../../portals/portalConfig';
import type { Airline, UserSummary } from '../../types';

interface Props {
  onAuthenticated: (user: UserSummary) => void;
}

export const StaffAuthPage: React.FC<Props> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [airlines, setAirlines] = useState<Airline[]>([]);
  const [airlineId, setAirlineId] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    api
      .getAirlines()
      .then((rows) => {
        setAirlines(rows);
        if (rows.length > 0) setAirlineId(rows[0].id);
      })
      .catch(() => {});
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === 'register' && !airlineId) {
      setError('Please select the airline you represent.');
      return;
    }
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await api.login(email, password)
          : await api.register({
              email,
              full_name: fullName,
              password,
              role: 'staff',
              airline_id: airlineId,
            });
      if (res.user.role !== 'staff') {
        setError('This portal is restricted to Airline Operations Staff accounts.');
        setLoading(false);
        return;
      }
      saveAuth(res.access_token, res.user);
      onAuthenticated(res.user);
      navigate('/ops');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Staff authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        background: 'linear-gradient(135deg, #061329 0%, #0b1e3d 55%, #132c57 100%)',
        display: 'grid',
        placeItems: 'center',
        padding: '24px',
      }}
    >
      <div className="card" style={{ maxWidth: '480px', width: '100%', padding: '30px', borderRadius: '18px' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '18px' }}>
          <div className="brand-icon">
            <Shield size={20} />
          </div>
          <div>
            <div style={{ fontSize: '18px', fontWeight: 700, color: 'var(--navy-900)' }}>
              Airline Operations Portal
            </div>
            <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
              Tenant-Isolated Airline Staff Control Center
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', gap: '8px', marginBottom: '18px' }}>
          <button
            type="button"
            className={`btn ${mode === 'login' ? 'btn-primary' : 'btn-outline'}`}
            style={{ flex: 1 }}
            onClick={() => {
              setMode('login');
              setError(null);
            }}
          >
            Staff Sign In
          </button>
          <button
            type="button"
            className={`btn ${mode === 'register' ? 'btn-primary' : 'btn-outline'}`}
            style={{ flex: 1 }}
            onClick={() => {
              setMode('register');
              setError(null);
            }}
          >
            Register Airline Staff
          </button>
        </div>

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          {mode === 'register' && (
            <>
              <div>
                <label className="label">Staff Full Name</label>
                <input
                  className="input"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="e.g. Rajesh Nair"
                />
              </div>
              <div>
                <label className="label" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                  <Building2 size={14} /> Participating Airline
                </label>
                <select
                  className="select"
                  required
                  value={airlineId}
                  onChange={(e) => setAirlineId(e.target.value)}
                >
                  {airlines.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.code})
                    </option>
                  ))}
                </select>
              </div>
            </>
          )}

          <div>
            <label className="label">Staff Email</label>
            <input
              className="input"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="ops@airline.com"
            />
          </div>

          <div>
            <label className="label">Password</label>
            <input
              className="input"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
            />
          </div>

          {error && (
            <div className="alert-banner alert-red" style={{ marginBottom: 0, fontSize: '13px' }}>
              <AlertCircle size={17} />
              <span>{error}</span>
            </div>
          )}

          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading
              ? 'Authenticating...'
              : mode === 'login'
                ? 'Sign In to Operations Center'
                : 'Register Staff Account'}
          </button>
        </form>

        <div style={{ marginTop: '18px', fontSize: '13px', textAlign: 'center', color: 'var(--slate-500)' }}>
          Passenger?{' '}
          <a
            href={getPortalUrl('passenger')}
            style={{ color: 'var(--sky-600)', fontWeight: 600, textDecoration: 'none' }}
          >
            Go to Passenger Travel Portal →
          </a>
        </div>
      </div>
    </div>
  );
};
