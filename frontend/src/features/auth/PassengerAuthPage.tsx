import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Plane,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { api, saveAuth } from '../../services/api';
import { getPortalUrl } from '../../portals/portalConfig';
import type { UserSummary } from '../../types';
import '../../styles/passenger.css';

interface Props {
  onAuthenticated: (user: UserSummary) => void;
}

export const PassengerAuthPage: React.FC<Props> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('+91-9876543210');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await api.login(email, password)
          : await api.register({
              email,
              full_name: fullName,
              password,
              role: 'passenger',
              phone,
            });
      if (res.user.role !== 'passenger') {
        setError(
          'This portal is for Passenger accounts only. Please sign in on the Airline Operations Staff Portal.'
        );
        setLoading(false);
        return;
      }
      saveAuth(res.access_token, res.user);
      onAuthenticated(res.user);
      navigate('/passenger');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to sign in. Please check your details.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        background: '#0b1e3d',
        display: 'grid',
        placeItems: 'center',
        padding: '20px 16px',
      }}
    >
      <div
        className="grid grid-2"
        style={{ maxWidth: '960px', width: '100%', alignItems: 'stretch', gap: '20px' }}
      >
        <div
          style={{
            color: '#fff',
            display: 'flex',
            flexDirection: 'column',
            justifyContent: 'space-between',
            padding: '30px',
            borderRadius: '20px',
            background: 'rgba(255,255,255,0.05)',
            border: '1px solid rgba(255,255,255,0.12)',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '26px' }}>
              <div className="pax-brand-mark">
                <Plane size={20} />
              </div>
              <div>
                <div style={{ fontSize: '20px', fontWeight: 800, letterSpacing: '0.02em' }}>
                  Air sync AI
                </div>
                <div style={{ fontSize: '12px', opacity: 0.78 }}>
                  Smart Travel & AI Disruption Recovery
                </div>
              </div>
            </div>

            <h1 style={{ fontSize: '30px', lineHeight: 1.2, margin: '0 0 14px', fontWeight: 800 }}>
              Fly smarter. Recover faster when plans change.
            </h1>
            <p style={{ fontSize: '14px', lineHeight: 1.65, opacity: 0.86, margin: 0 }}>
              Search multi-airline flights, manage all your trips in one place, receive instant
              disruption alerts, track checked baggage in real time, and get policy-verified
              rebooking help from AI Travel Assist.
            </p>
          </div>

          <div style={{ display: 'grid', gap: '10px', marginTop: '24px' }}>
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '12px',
                background: 'rgba(124, 58, 237, 0.2)',
                border: '1px solid rgba(167, 139, 250, 0.35)',
                fontSize: '13px',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
              }}
            >
              <Sparkles size={17} />
              <span>AI Travel Assist grounded in official airline policies & live bookings</span>
            </div>
            <div
              style={{
                padding: '12px 14px',
                borderRadius: '12px',
                background: 'rgba(255,255,255,0.06)',
                border: '1px solid rgba(255,255,255,0.12)',
                fontSize: '13px',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
              }}
            >
              <ShieldCheck size={17} />
              <span>Instant passenger account access — no email verification required</span>
            </div>
          </div>
        </div>

        <div className="pax-card" style={{ padding: '28px', borderRadius: '20px' }}>
          <div style={{ marginBottom: '18px' }}>
            <div style={{ fontSize: '12px', fontWeight: 700, color: 'var(--pax-royal-600)', letterSpacing: '0.06em' }}>
              PASSENGER TRAVEL APP
            </div>
            <h2 style={{ margin: '4px 0 0', fontSize: '22px', fontWeight: 800 }}>
              {mode === 'login' ? 'Welcome back, Traveler' : 'Create Passenger Account'}
            </h2>
          </div>

          <div className="pax-seg-tabs" style={{ width: '100%', display: 'grid', gridTemplateColumns: '1fr 1fr', marginBottom: '18px' }}>
            <button
              type="button"
              className={`pax-seg-btn ${mode === 'login' ? 'active' : ''}`}
              onClick={() => {
                setMode('login');
                setError(null);
              }}
            >
              Sign In
            </button>
            <button
              type="button"
              className={`pax-seg-btn ${mode === 'register' ? 'active' : ''}`}
              onClick={() => {
                setMode('register');
                setError(null);
              }}
            >
              Create Account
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
                    minLength={2}
                    value={fullName}
                    onChange={(e) => {
                      setFullName(e.target.value);
                      if (error) setError(null);
                    }}
                    placeholder="e.g. Ananya Sharma"
                  />
                </div>
                <div>
                  <label className="label">Mobile Number</label>
                  <input
                    className="input"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+91-9876543210"
                  />
                </div>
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

            <button className="btn pax-btn-royal" type="submit" disabled={loading}>
              {loading
                ? 'Signing in...'
                : mode === 'login'
                  ? 'Continue to Passenger Portal'
                  : 'Create Passenger Account'}
              <ArrowRight size={16} />
            </button>
          </form>

          <div
            style={{
              marginTop: '20px',
              paddingTop: '14px',
              borderTop: '1px solid var(--pax-border)',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              fontSize: '13px',
              color: 'var(--pax-muted)',
              flexWrap: 'wrap',
              gap: '8px',
            }}
          >
            <span>Airline Operations Staff?</span>
            <a
              href={getPortalUrl('staff')}
              style={{ color: 'var(--pax-royal-600)', fontWeight: 700, textDecoration: 'none' }}
            >
              Open Staff Operations Portal →
            </a>
          </div>
        </div>
      </div>
    </div>
  );
};
