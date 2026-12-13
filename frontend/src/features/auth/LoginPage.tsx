import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertCircle, Building2, Plane, ShieldCheck, UserPlus } from 'lucide-react';
import { api, saveAuth } from '../../services/api';
import type { Airline, UserSummary } from '../../types';

interface LoginPageProps {
  onAuthenticated: (user: UserSummary) => void;
}

export const LoginPage: React.FC<LoginPageProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [role, setRole] = useState<'passenger' | 'staff'>('passenger');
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
        if (rows.length > 0) {
          setAirlineId(rows[0].id);
        }
      })
      .catch(() => {
        // handled during submit if backend is unreachable
      });
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (mode === 'register' && role === 'staff' && !airlineId) {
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
              role,
              airline_id: role === 'staff' ? airlineId : undefined,
            });
      saveAuth(res.access_token, res.user);
      onAuthenticated(res.user);
      navigate(res.user.role === 'staff' ? '/ops' : '/passenger');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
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
      <div
        className="grid grid-2"
        style={{ maxWidth: '980px', width: '100%', alignItems: 'stretch' }}
      >
        <div
          style={{
            color: '#fff',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            padding: '28px',
            borderRadius: '18px',
            background: 'rgba(255,255,255,0.05)',
            border: '1px solid rgba(255,255,255,0.12)',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '22px' }}>
              <div className="brand-icon">
                <Plane size={22} />
              </div>
              <div>
                <div style={{ fontSize: '20px', fontWeight: 700, letterSpacing: '0.04em' }}>
                  Air sync AI
                </div>
                <div style={{ fontSize: '12px', opacity: 0.78 }}>
                  Intelligent Airline Disruption Recovery Platform
                </div>
              </div>
            </div>

            <h1 style={{ fontSize: '28px', lineHeight: 1.22, margin: '0 0 14px' }}>
              Zero-queue flight recovery, baggage visibility & AI rebooking.
            </h1>
            <p style={{ fontSize: '14px', lineHeight: 1.65, opacity: 0.85 }}>
              Built for real-time disruption recovery across Passenger Self-Service, Airline
              Operations Control, LangGraph Agentic AI, OAG Live Schedules, Supabase PostgreSQL,
              MongoDB Atlas Baggage Events, and Legacy SOAP Reservation Sync.
            </p>
          </div>

          <div
            style={{
              marginTop: '24px',
              padding: '14px',
              borderRadius: '12px',
              background: 'rgba(255,255,255,0.07)',
              border: '1px solid rgba(255,255,255,0.12)',
              fontSize: '13px',
              lineHeight: 1.55,
            }}
          >
            <div style={{ fontWeight: 600, marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px' }}>
              <ShieldCheck size={16} /> Create Account for Live Testing
            </div>
            <div style={{ opacity: 0.85 }}>
              Switch to the <strong>Register</strong> tab to create a new <strong>Passenger</strong>{' '}
              or <strong>Airline Operations Staff</strong> account stored in Supabase PostgreSQL.
              Instant login enabled (no email verification required).
            </div>
            <div style={{ marginTop: '10px' }}>
              <button
                type="button"
                className="btn btn-sky"
                onClick={() => {
                  setMode('register');
                  setError(null);
                }}
              >
                <UserPlus size={15} />
                Create Passenger or Staff Account
              </button>
            </div>
          </div>
        </div>

        <div className="card" style={{ padding: '30px', borderRadius: '18px' }}>
          <div style={{ display: 'flex', gap: '8px', marginBottom: '20px' }}>
            <button
              type="button"
              className={`btn ${mode === 'login' ? 'btn-primary' : 'btn-outline'}`}
              style={{ flex: 1 }}
              onClick={() => {
                setMode('login');
                setError(null);
              }}
            >
              Sign In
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
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            {mode === 'register' && (
              <>
                <div>
                  <label className="label">Full Name</label>
                  <input
                    className="input"
                    required
                    value={fullName}
                    onChange={(e) => {
                      setFullName(e.target.value);
                      if (error) setError(null);
                    }}
                    placeholder="e.g. Meera Krishnan"
                  />
                </div>
                <div>
                  <label className="label">Account Role</label>
                  <select
                    className="select"
                    value={role}
                    onChange={(e) => setRole(e.target.value as 'passenger' | 'staff')}
                  >
                    <option value="passenger">Passenger (Multi-Airline Account)</option>
                    <option value="staff">Airline Operations Staff</option>
                  </select>
                </div>
                {role === 'staff' && (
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
                      {airlines.length === 0 ? (
                        <option value="">Loading airlines...</option>
                      ) : (
                        airlines.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} ({a.code})
                          </option>
                        ))
                      )}
                    </select>
                  </div>
                )}
              </>
            )}

            <div>
              <label className="label">Email Address</label>
              <input
                className="input"
                type="email"
                required
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (error) setError(null);
                }}
                placeholder="you@example.com"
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
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (error) setError(null);
                }}
                placeholder="Minimum 8 characters"
              />
            </div>

            {error && (
              <div
                className="alert-banner alert-red"
                style={{ marginBottom: 0, justifyContent: 'flex-start', gap: '10px', fontSize: '13px' }}
              >
                <AlertCircle size={18} style={{ flexShrink: 0 }} />
                <span>{error}</span>
              </div>
            )}

            <button className="btn btn-primary" type="submit" disabled={loading}>
              {loading
                ? 'Authenticating...'
                : mode === 'login'
                  ? 'Sign In to Air sync AI'
                  : `Register ${role === 'staff' ? 'Staff' : 'Passenger'} Account`}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
