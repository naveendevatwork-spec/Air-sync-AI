import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { LogOut, Save, User } from 'lucide-react';
import { api, getStoredToken, saveAuth } from '../../services/api';
import type { UserSummary } from '../../types';

export const ProfilePage: React.FC<{
  user: UserSummary;
  onUserUpdated: (u: UserSummary) => void;
  onLogout?: () => void;
}> = ({ user, onUserUpdated, onLogout }) => {
  const [fullName, setFullName] = useState(user.full_name);
  const [phone, setPhone] = useState(user.phone || '+91-9876543210');
  const [seatPref, setSeatPref] = useState<'Window' | 'Aisle' | 'Middle'>(
    (user.preferred_seat_type as 'Window' | 'Aisle' | 'Middle') || 'Window'
  );
  const [mealPref, setMealPref] = useState(user.meal_preference || 'Vegetarian');
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const navigate = useNavigate();

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    setErr(null);
    try {
      const updated = await api.updateProfile({
        full_name: fullName,
        phone,
        preferred_seat_type: seatPref,
        meal_preference: mealPref,
      });
      const tok = getStoredToken();
      if (tok) saveAuth(tok, updated);
      onUserUpdated(updated);
      setMsg('Passenger profile & travel preferences updated in Supabase PostgreSQL.');
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Unable to save profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px', maxWidth: '720px' }}>
      <div className="pax-card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
          <User size={20} color="var(--pax-royal-600)" />
          <div>
            <h1 style={{ margin: 0, fontSize: '20px', fontWeight: 800 }}>Passenger Profile &amp; Preferences</h1>
            <div style={{ fontSize: '12px', color: 'var(--pax-muted)' }}>
              Manage your contact details and seating preferences
            </div>
          </div>
        </div>

        <form onSubmit={handleSave} className="grid grid-2">
          <div>
            <label className="label">Full Name</label>
            <input
              className="input"
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </div>
          <div>
            <label className="label">Email Address</label>
            <input className="input" value={user.email} disabled />
          </div>
          <div>
            <label className="label">Contact Phone</label>
            <input className="input" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </div>
          <div>
            <label className="label">Preferred Seat Position</label>
            <select
              className="select"
              value={seatPref}
              onChange={(e) => setSeatPref(e.target.value as 'Window' | 'Aisle' | 'Middle')}
            >
              <option value="Window">Window</option>
              <option value="Aisle">Aisle</option>
              <option value="Middle">Middle</option>
            </select>
          </div>
          <div style={{ gridColumn: '1 / -1' }}>
            <label className="label">Meal Preference</label>
            <select
              className="select"
              value={mealPref}
              onChange={(e) => setMealPref(e.target.value)}
            >
              <option value="Vegetarian">Vegetarian (VGML)</option>
              <option value="Standard">Standard Meal</option>
              <option value="Vegan">Vegan (VLML)</option>
              <option value="Gluten-Free">Gluten-Free (GFML)</option>
            </select>
          </div>
          <div style={{ gridColumn: '1 / -1', display: 'flex', gap: '10px', justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <button className="btn pax-btn-royal" type="submit" disabled={saving}>
              <Save size={15} /> {saving ? 'Saving Profile...' : 'Save Preferences'}
            </button>
            {onLogout && (
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => {
                  onLogout();
                  navigate('/login');
                }}
              >
                <LogOut size={15} /> Sign Out
              </button>
            )}
          </div>
        </form>

        {msg && <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>{msg}</div>}
        {err && <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>{err}</div>}
      </div>
    </div>
  );
};
