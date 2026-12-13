import React, { useEffect, useState } from 'react';
import { Save, Settings } from 'lucide-react';
import { api } from '../../services/api';
import type { Airline } from '../../types';

export const OpsSettingsPage: React.FC<{ onMutated: () => void }> = ({ onMutated }) => {
  const [settings, setSettings] = useState<Airline | null>(null);
  const [supportPhone, setSupportPhone] = useState('');
  const [supportEmail, setSupportEmail] = useState('');
  const [defaultTerminal, setDefaultTerminal] = useState('');
  const [mealThreshold, setMealThreshold] = useState(90);
  const [hotelThreshold, setHotelThreshold] = useState(180);
  const [allowInterline, setAllowInterline] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .opsGetSettings()
      .then((s) => {
        setSettings(s);
        setSupportPhone(s.support_phone);
        setSupportEmail(s.support_email);
        setDefaultTerminal(s.default_terminal);
        setMealThreshold(s.meal_delay_threshold_min);
        setHotelThreshold(s.hotel_delay_threshold_min);
        setAllowInterline(s.allow_interline_rebooking);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load airline settings.'));
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);
    setError(null);
    try {
      const updated = await api.opsUpdateSettings({
        support_phone: supportPhone,
        support_email: supportEmail,
        default_terminal: defaultTerminal,
        meal_delay_threshold_min: Number(mealThreshold),
        hotel_delay_threshold_min: Number(hotelThreshold),
        allow_interline_rebooking: allowInterline,
      });
      setSettings(updated);
      setFeedback(`Saved policy & operational configuration for ${updated.name} (${updated.code}).`);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save airline settings.');
    } finally {
      setSaving(false);
    }
  };

  if (!settings) return <div className="card">Loading airline tenant settings...</div>;

  return (
    <div className="card" style={{ maxWidth: '760px' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '16px' }}>
        <Settings size={20} color="var(--navy-900)" />
        <div>
          <h2 style={{ margin: 0, fontSize: '20px' }}>
            {settings.name} ({settings.code}) Configuration
          </h2>
          <div style={{ fontSize: '12px', color: 'var(--slate-500)' }}>
            Alliance: {settings.alliance} • Controls voucher delay thresholds & interline recovery policy
          </div>
        </div>
      </div>

      <form onSubmit={handleSave} className="grid grid-2">
        <div>
          <label className="label">Operations Support Phone</label>
          <input
            className="input"
            value={supportPhone}
            onChange={(e) => setSupportPhone(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="label">Operations Support Email</label>
          <input
            className="input"
            type="email"
            value={supportEmail}
            onChange={(e) => setSupportEmail(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="label">Default Hub Terminal</label>
          <input
            className="input"
            value={defaultTerminal}
            onChange={(e) => setDefaultTerminal(e.target.value)}
            required
          />
        </div>
        <div>
          <label className="label">Interline Rebooking Policy</label>
          <select
            className="select"
            value={allowInterline ? 'yes' : 'no'}
            onChange={(e) => setAllowInterline(e.target.value === 'yes')}
          >
            <option value="yes">Enabled (Allow Partner Carrier Offers)</option>
            <option value="no">Own-Carrier Flights Only</option>
          </select>
        </div>
        <div>
          <label className="label">Meal Voucher Delay Threshold (Minutes)</label>
          <input
            className="input"
            type="number"
            min={30}
            max={600}
            value={mealThreshold}
            onChange={(e) => setMealThreshold(Number(e.target.value))}
          />
        </div>
        <div>
          <label className="label">Hotel Voucher Delay Threshold (Minutes)</label>
          <input
            className="input"
            type="number"
            min={60}
            max={1440}
            value={hotelThreshold}
            onChange={(e) => setHotelThreshold(Number(e.target.value))}
          />
        </div>
        <div style={{ gridColumn: '1 / -1', marginTop: '6px' }}>
          <button className="btn btn-primary" type="submit" disabled={saving}>
            <Save size={15} /> {saving ? 'Saving Policy...' : 'Save Airline Policy & Settings'}
          </button>
        </div>
      </form>

      {feedback && <div className="alert-banner alert-sky" style={{ marginTop: '14px', marginBottom: 0 }}>{feedback}</div>}
      {error && <div className="alert-banner alert-red" style={{ marginTop: '14px', marginBottom: 0 }}>{error}</div>}
    </div>
  );
};
