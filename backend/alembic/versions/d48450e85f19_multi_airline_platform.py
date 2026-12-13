"""multi_airline_platform

Revision ID: d48450e85f19
Revises: 2908a7fec154
Create Date: 2026-12-12 16:02:15.973816
"""

from alembic import op
import sqlalchemy as sa


revision = 'd48450e85f19'
down_revision = '2908a7fec154'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Extend airlines table safely and backfill existing rows before unique index / FKs
    op.add_column('airlines', sa.Column('id', sa.String(length=36), nullable=True))
    op.add_column('airlines', sa.Column('support_email', sa.String(length=120), nullable=False, server_default='ops@airsync-ai.demo'))
    op.add_column('airlines', sa.Column('default_terminal', sa.String(length=16), nullable=False, server_default='T1'))
    op.add_column('airlines', sa.Column('meal_delay_threshold_min', sa.Integer(), nullable=False, server_default='90'))
    op.add_column('airlines', sa.Column('hotel_delay_threshold_min', sa.Integer(), nullable=False, server_default='180'))
    op.add_column('airlines', sa.Column('allow_interline_rebooking', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('airlines', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))

    # Backfill known airline UUIDs cleanly, and any extra airlines with unique md5 UUID strings
    op.execute("UPDATE airlines SET id = '11111111-1111-4111-8111-111111111101' WHERE code = 'AI' AND id IS NULL")
    op.execute("UPDATE airlines SET id = '11111111-1111-4111-8111-111111111102' WHERE code = '6E' AND id IS NULL")
    op.execute("UPDATE airlines SET id = '11111111-1111-4111-8111-111111111103' WHERE code = 'EK' AND id IS NULL")
    op.execute("UPDATE airlines SET id = substr(md5(code), 1, 8) || '-' || substr(md5(code), 9, 4) || '-4' || substr(md5(code), 14, 3) || '-8' || substr(md5(code), 18, 3) || '-' || substr(md5(code), 21, 12) WHERE id IS NULL")

    op.alter_column('airlines', 'id', nullable=False)
    op.create_index(op.f('ix_airlines_id'), 'airlines', ['id'], unique=True)

    # 2. Extend existing operational tables with airline_id & status columns
    op.add_column('audit_logs', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_audit_logs_airline_id'), 'audit_logs', ['airline_id'], unique=False)

    op.add_column('users', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_users_airline_id'), 'users', ['airline_id'], unique=False)
    op.create_foreign_key('fk_users_airline_id', 'users', 'airlines', ['airline_id'], ['id'])

    op.add_column('flights', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.add_column('flights', sa.Column('boarding_status', sa.String(length=24), nullable=False, server_default='NOT_STARTED'))
    op.execute("UPDATE flights SET airline_id = (SELECT airlines.id FROM airlines WHERE airlines.code = flights.airline_code) WHERE airline_id IS NULL")
    op.execute("UPDATE flights SET airline_id = (SELECT airlines.id FROM airlines LIMIT 1) WHERE airline_id IS NULL")
    op.alter_column('flights', 'airline_id', nullable=False)
    op.create_index(op.f('ix_flights_airline_id'), 'flights', ['airline_id'], unique=False)
    op.create_index('ix_flights_airline_status', 'flights', ['airline_id', 'status'], unique=False)
    op.create_foreign_key('fk_flights_airline_id', 'flights', 'airlines', ['airline_id'], ['id'])

    op.add_column('pnr_bookings', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.add_column('pnr_bookings', sa.Column('checkin_status', sa.String(length=24), nullable=False, server_default='NOT_CHECKED_IN'))
    op.add_column('pnr_bookings', sa.Column('boarding_status', sa.String(length=24), nullable=False, server_default='NOT_BOARDED'))
    op.add_column('pnr_bookings', sa.Column('recovery_status', sa.String(length=24), nullable=False, server_default='NONE'))
    op.execute("UPDATE pnr_bookings SET airline_id = (SELECT flights.airline_id FROM flights WHERE flights.id = pnr_bookings.active_flight_id) WHERE airline_id IS NULL")
    op.execute("UPDATE pnr_bookings SET airline_id = (SELECT airlines.id FROM airlines LIMIT 1) WHERE airline_id IS NULL")
    op.alter_column('pnr_bookings', 'airline_id', nullable=False)
    op.create_index(op.f('ix_pnr_bookings_airline_id'), 'pnr_bookings', ['airline_id'], unique=False)
    op.create_foreign_key('fk_pnr_bookings_airline_id', 'pnr_bookings', 'airlines', ['airline_id'], ['id'])

    op.add_column('rebooking_history', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.execute("UPDATE rebooking_history SET airline_id = (SELECT pnr_bookings.airline_id FROM pnr_bookings WHERE pnr_bookings.id = rebooking_history.booking_id) WHERE airline_id IS NULL")
    op.execute("UPDATE rebooking_history SET airline_id = (SELECT airlines.id FROM airlines LIMIT 1) WHERE airline_id IS NULL")
    op.alter_column('rebooking_history', 'airline_id', nullable=False)
    op.create_index(op.f('ix_rebooking_history_airline_id'), 'rebooking_history', ['airline_id'], unique=False)
    op.create_foreign_key('fk_rebooking_history_airline_id', 'rebooking_history', 'airlines', ['airline_id'], ['id'])

    op.add_column('vouchers', sa.Column('airline_id', sa.String(length=36), nullable=True))
    op.execute("UPDATE vouchers SET airline_id = (SELECT pnr_bookings.airline_id FROM pnr_bookings WHERE pnr_bookings.id = vouchers.booking_id) WHERE airline_id IS NULL")
    op.execute("UPDATE vouchers SET airline_id = (SELECT airlines.id FROM airlines LIMIT 1) WHERE airline_id IS NULL")
    op.alter_column('vouchers', 'airline_id', nullable=False)
    op.create_index(op.f('ix_vouchers_airline_id'), 'vouchers', ['airline_id'], unique=False)
    op.create_foreign_key('fk_vouchers_airline_id', 'vouchers', 'airlines', ['airline_id'], ['id'])

    # 3. Create new disruption, recovery_offers, and notifications tables
    op.create_table(
        'disruption_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('airline_id', sa.String(length=36), nullable=False),
        sa.Column('flight_id', sa.String(length=36), nullable=False),
        sa.Column('event_type', sa.String(length=32), nullable=False),
        sa.Column('delay_minutes', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=255), nullable=False),
        sa.Column('affected_bookings_count', sa.Integer(), nullable=False),
        sa.Column('recovery_triggered', sa.Boolean(), nullable=False),
        sa.Column('created_by_staff_id', sa.String(length=36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['airline_id'], ['airlines.id']),
        sa.ForeignKeyConstraint(['flight_id'], ['flights.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_disruption_events_airline_id'), 'disruption_events', ['airline_id'], unique=False)
    op.create_index(op.f('ix_disruption_events_flight_id'), 'disruption_events', ['flight_id'], unique=False)

    op.create_table(
        'notifications',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=True),
        sa.Column('airline_id', sa.String(length=36), nullable=True),
        sa.Column('booking_id', sa.String(length=36), nullable=True),
        sa.Column('flight_id', sa.String(length=36), nullable=True),
        sa.Column('audience', sa.String(length=24), nullable=False),
        sa.Column('notification_type', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=140), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('is_read', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['airline_id'], ['airlines.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_notifications_airline_id'), 'notifications', ['airline_id'], unique=False)
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False)

    op.create_table(
        'recovery_offers',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('airline_id', sa.String(length=36), nullable=False),
        sa.Column('disruption_event_id', sa.String(length=36), nullable=True),
        sa.Column('booking_id', sa.String(length=36), nullable=False),
        sa.Column('target_flight_ref', sa.String(length=120), nullable=False),
        sa.Column('target_flight_number', sa.String(length=16), nullable=False),
        sa.Column('target_airline_code', sa.String(length=8), nullable=False),
        sa.Column('target_airline_name', sa.String(length=120), nullable=False),
        sa.Column('strategy', sa.String(length=24), nullable=False),
        sa.Column('departure_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('arrival_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('delay_relative_minutes', sa.Integer(), nullable=False),
        sa.Column('duration_minutes', sa.Integer(), nullable=False),
        sa.Column('connection_details', sa.String(length=255), nullable=False),
        sa.Column('seats_available', sa.Integer(), nullable=False),
        sa.Column('recovery_cost', sa.Float(), nullable=False),
        sa.Column('included_vouchers', sa.String(length=120), nullable=False),
        sa.Column('suitability_score', sa.Integer(), nullable=False),
        sa.Column('recommendation_reason', sa.String(length=255), nullable=False),
        sa.Column('data_source', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('responded_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['airline_id'], ['airlines.id']),
        sa.ForeignKeyConstraint(['booking_id'], ['pnr_bookings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['disruption_event_id'], ['disruption_events.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_recovery_offers_airline_id'), 'recovery_offers', ['airline_id'], unique=False)
    op.create_index(op.f('ix_recovery_offers_booking_id'), 'recovery_offers', ['booking_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_recovery_offers_booking_id'), table_name='recovery_offers')
    op.drop_index(op.f('ix_recovery_offers_airline_id'), table_name='recovery_offers')
    op.drop_table('recovery_offers')
    op.drop_index(op.f('ix_notifications_user_id'), table_name='notifications')
    op.drop_index(op.f('ix_notifications_airline_id'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_index(op.f('ix_disruption_events_flight_id'), table_name='disruption_events')
    op.drop_index(op.f('ix_disruption_events_airline_id'), table_name='disruption_events')
    op.drop_table('disruption_events')
    op.drop_constraint('fk_vouchers_airline_id', 'vouchers', type_='foreignkey')
    op.drop_index(op.f('ix_vouchers_airline_id'), table_name='vouchers')
    op.drop_column('vouchers', 'airline_id')
    op.drop_constraint('fk_rebooking_history_airline_id', 'rebooking_history', type_='foreignkey')
    op.drop_index(op.f('ix_rebooking_history_airline_id'), table_name='rebooking_history')
    op.drop_column('rebooking_history', 'airline_id')
    op.drop_constraint('fk_pnr_bookings_airline_id', 'pnr_bookings', type_='foreignkey')
    op.drop_index(op.f('ix_pnr_bookings_airline_id'), table_name='pnr_bookings')
    op.drop_column('pnr_bookings', 'recovery_status')
    op.drop_column('pnr_bookings', 'boarding_status')
    op.drop_column('pnr_bookings', 'checkin_status')
    op.drop_column('pnr_bookings', 'airline_id')
    op.drop_constraint('fk_flights_airline_id', 'flights', type_='foreignkey')
    op.drop_index('ix_flights_airline_status', table_name='flights')
    op.drop_index(op.f('ix_flights_airline_id'), table_name='flights')
    op.drop_column('flights', 'boarding_status')
    op.drop_column('flights', 'airline_id')
    op.drop_index(op.f('ix_users_airline_id'), table_name='users')
    op.drop_constraint('fk_users_airline_id', 'users', type_='foreignkey')
    op.drop_column('users', 'airline_id')
    op.drop_index(op.f('ix_audit_logs_airline_id'), table_name='audit_logs')
    op.drop_column('audit_logs', 'airline_id')
    op.drop_index(op.f('ix_airlines_id'), table_name='airlines')
    op.drop_column('airlines', 'is_active')
    op.drop_column('airlines', 'allow_interline_rebooking')
    op.drop_column('airlines', 'hotel_delay_threshold_min')
    op.drop_column('airlines', 'meal_delay_threshold_min')
    op.drop_column('airlines', 'default_terminal')
    op.drop_column('airlines', 'support_email')
    op.drop_column('airlines', 'id')
