-- ============================================================================
-- Air sync AI — Supabase PostgreSQL Row Level Security (RLS) Policies
-- Applied for tenant isolation when queried via Supabase PostgREST / JWT.
-- FastAPI connects via the privileged PostgreSQL role and enforces identical
-- airline_id and passenger_id checks in backend/app/core/security.py.
-- ============================================================================

ALTER TABLE airlines ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE passenger_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE flights ENABLE ROW LEVEL SECURITY;
ALTER TABLE flight_seats ENABLE ROW LEVEL SECURITY;
ALTER TABLE pnr_bookings ENABLE ROW LEVEL SECURITY;
ALTER TABLE boarding_passes ENABLE ROW LEVEL SECURITY;
ALTER TABLE rebooking_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE vouchers ENABLE ROW LEVEL SECURITY;
ALTER TABLE voucher_redemptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE disruption_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE recovery_offers ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

-- Public read of active airlines, airports, and flight schedules
DROP POLICY IF EXISTS "public_read_airlines" ON airlines;
CREATE POLICY "public_read_airlines" ON airlines FOR SELECT USING (is_active = true);

DROP POLICY IF EXISTS "public_read_flights" ON flights;
CREATE POLICY "public_read_flights" ON flights FOR SELECT USING (true);

DROP POLICY IF EXISTS "public_read_seats" ON flight_seats;
CREATE POLICY "public_read_seats" ON flight_seats FOR SELECT USING (true);

-- Tenant-scoped airline staff policies (JWT claims: app_role='staff', airline_id='<uuid>')
DROP POLICY IF EXISTS "airline_staff_flights" ON flights;
CREATE POLICY "airline_staff_flights" ON flights
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );

DROP POLICY IF EXISTS "airline_staff_bookings" ON pnr_bookings;
CREATE POLICY "airline_staff_bookings" ON pnr_bookings
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );

DROP POLICY IF EXISTS "airline_staff_disruptions" ON disruption_events;
CREATE POLICY "airline_staff_disruptions" ON disruption_events
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );

DROP POLICY IF EXISTS "airline_staff_recovery_offers" ON recovery_offers;
CREATE POLICY "airline_staff_recovery_offers" ON recovery_offers
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );

DROP POLICY IF EXISTS "airline_staff_vouchers" ON vouchers;
CREATE POLICY "airline_staff_vouchers" ON vouchers
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );

-- Passenger isolation policies (passenger can read/update only own records)
DROP POLICY IF EXISTS "passenger_own_bookings" ON pnr_bookings;
CREATE POLICY "passenger_own_bookings" ON pnr_bookings
  FOR SELECT USING (
    EXISTS (
      SELECT 1 FROM passenger_profiles pp
      WHERE pp.id = pnr_bookings.passenger_id
        AND pp.user_id = auth.uid()::text
    )
  );

DROP POLICY IF EXISTS "passenger_own_notifications" ON notifications;
CREATE POLICY "passenger_own_notifications" ON notifications
  FOR SELECT USING (user_id = auth.uid()::text);

-- Airline Policy Knowledge Base RLS
ALTER TABLE airline_policy_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE airline_policy_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE policy_processing_jobs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "airline_staff_policy_docs" ON airline_policy_documents;
CREATE POLICY "airline_staff_policy_docs" ON airline_policy_documents
  FOR ALL USING (
    scope = 'REGULATORY'
    OR (
      (auth.jwt() ->> 'app_role') = 'staff'
      AND airline_id = (auth.jwt() ->> 'airline_id')
    )
  );

DROP POLICY IF EXISTS "airline_staff_policy_chunks" ON airline_policy_chunks;
CREATE POLICY "airline_staff_policy_chunks" ON airline_policy_chunks
  FOR ALL USING (
    scope = 'REGULATORY'
    OR (
      (auth.jwt() ->> 'app_role') = 'staff'
      AND airline_id = (auth.jwt() ->> 'airline_id')
    )
  );

DROP POLICY IF EXISTS "airline_staff_policy_jobs" ON policy_processing_jobs;
CREATE POLICY "airline_staff_policy_jobs" ON policy_processing_jobs
  FOR ALL USING (
    (auth.jwt() ->> 'app_role') = 'staff'
    AND airline_id = (auth.jwt() ->> 'airline_id')
  );
