#!/usr/bin/env python3
"""
create_db.py — Database initializer for FoodShare Platform
Run this ONCE after configuring .env to create all tables and the admin account.

Usage:
    python create_db.py           # Creates tables + admin account (reads .env or prompts securely)
    python create_db.py --seed    # Also seeds sample non-admin demo accounts & donations
"""

import getpass
import os
import secrets
import sys
from datetime import datetime, timedelta

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from app import create_app, db
from app.models import DonationTracking, FoodDonation, Notification, User
from app.security import validate_password_strength

_PLACEHOLDER_PASSWORDS = {
    '',
    'CHANGE_ME_STRONG_ADMIN_PASSWORD',
    'Admin@1234',
}


def _resolve_admin_credentials():
    admin_email = os.getenv('ADMIN_EMAIL', '').strip().lower()
    if not admin_email:
        admin_email = input('Enter admin email: ').strip().lower()

    admin_password = os.getenv('ADMIN_PASSWORD', '').strip()
    if admin_password in _PLACEHOLDER_PASSWORDS:
        if not sys.stdin.isatty():
            raise RuntimeError(
                'ADMIN_PASSWORD in .env is unset or uses a placeholder. '
                'Set a strong ADMIN_PASSWORD in .env before running create_db.py.'
            )
        while True:
            admin_password = getpass.getpass('Enter strong admin password (hidden): ')
            confirm = getpass.getpass('Confirm admin password: ')
            if admin_password != confirm:
                print('Passwords do not match. Try again.')
                continue
            errors = validate_password_strength(admin_password)
            if errors:
                for err in errors:
                    print(f'  - {err}')
                continue
            break
    else:
        errors = validate_password_strength(admin_password)
        if errors:
            raise RuntimeError('ADMIN_PASSWORD in .env fails complexity rules: ' + '; '.join(errors))

    return admin_email, admin_password


def create_database():
    env_name = os.getenv('FLASK_ENV', 'development')
    app = create_app(env_name)

    with app.app_context():
        print('Creating database tables...')
        db.create_all()
        print('Tables created successfully.')

        admin_email = os.getenv('ADMIN_EMAIL', '').strip().lower()
        existing_admin = User.query.filter_by(role='admin').first()

        if not existing_admin:
            resolved_email, resolved_password = _resolve_admin_credentials()
            admin = User(
                full_name='Platform Administrator',
                email=resolved_email,
                phone='9999999999',
                role='admin',
                city='Bagalkote',
                address='Basaveshwar Engineering College, Bagalkote, Karnataka',
                is_active=True,
                is_verified=True,
                created_at=datetime.utcnow(),
            )
            admin.set_password(resolved_password)
            db.session.add(admin)
            db.session.commit()
            print(f'Admin account created for {resolved_email} (password hidden).')
        else:
            print(f'Admin account already exists: {existing_admin.email or admin_email}')

        seed = '--seed' in sys.argv or os.getenv('SEED_DATA', 'false').lower() == 'true'
        if seed:
            if env_name == 'production':
                print('Skipping sample seed data in production mode.')
            else:
                _seed_sample_data()

        print('\nDatabase setup complete.')
        print(f'Hidden admin portal configured at prefix: {app.config["ADMIN_URL_PREFIX"]}')


def _seed_sample_data():
    """Create sample donor, NGO, volunteer accounts and demo donations in non-prod."""
    print('\nSeeding sample data (non-admin demo accounts)...')
    now = datetime.utcnow()
    demo_pwd = os.getenv('SEED_DEMO_PASSWORD') or f'Demo#{secrets.token_urlsafe(10)}A1'

    donors = []
    donor_data = [
        ('Ramesh Kumar',  'donor@example.com',  '9876543210', 'Bagalkote', 'MG Road, Bagalkote'),
        ('Hotel Sangam',  'sangam@example.com', '9823456781', 'Bagalkote', 'Station Road, Bagalkote'),
        ('Golden Bakery', 'bakery@example.com', '9823456782', 'Bagalkote', 'Old Town, Bagalkote'),
        ('Priya Events',  'events@example.com', '9823456783', 'Bijapur',   'Civil Lines, Bijapur'),
        ('Punjabi Dhaba', 'dhaba@example.com',  '9823456784', 'Bagalkote', 'NH-50, Bagalkote'),
        ('Udupi Kitchen', 'udupi@example.com',  '9823456785', 'Bagalkote', 'Near Bus Stand, Bagalkote'),
    ]
    for full_name, email, phone, city, address in donor_data:
        if not User.query.filter_by(email=email).first():
            u = User(
                full_name=full_name, email=email, phone=phone,
                role='donor', city=city, address=address,
                is_active=True, created_at=now - timedelta(days=30),
            )
            u.set_password(demo_pwd)
            db.session.add(u)
            donors.append(u)
    db.session.flush()
    if not donors:
        donors = User.query.filter_by(role='donor').all()

    ngo_data = [
        ('Priya Sharma', 'ngo@example.com',          '9123456789', 'Akshaya Foundation',  'Bagalkote', 'Civil Lines, Bagalkote'),
        ('Mahesh Desai', 'helpinghands@example.com', '9123456780', 'Helping Hands Trust', 'Bagalkote', 'Hudco Colony, Bagalkote'),
        ('Ananya Singh', 'annaseva@example.com',     '9123456781', 'Anna Seva Samiti',    'Bijapur',   'Station Road, Bijapur'),
    ]
    for full_name, email, phone, org, city, address in ngo_data:
        if not User.query.filter_by(email=email).first():
            u = User(
                full_name=full_name, email=email, phone=phone,
                role='ngo', organisation_name=org, city=city, address=address,
                is_active=True, created_at=now - timedelta(days=25),
            )
            u.set_password(demo_pwd)
            db.session.add(u)
    db.session.flush()

    vol_data = [
        ('Suresh Patil',   'volunteer@example.com', '9988776655', 'Bagalkote', 'Near Railway Station, Bagalkote'),
        ('Kavya Reddy',    'kavya@example.com',     '9988776656', 'Bagalkote', 'Hudco Colony, Bagalkote'),
        ('Vinod Kulkarni', 'vinod@example.com',     '9988776657', 'Bijapur',   'Old Town, Bijapur'),
    ]
    for full_name, email, phone, city, address in vol_data:
        if not User.query.filter_by(email=email).first():
            u = User(
                full_name=full_name, email=email, phone=phone,
                role='volunteer', city=city, address=address,
                is_active=True, created_at=now - timedelta(days=20),
            )
            u.set_password(demo_pwd)
            db.session.add(u)
    db.session.flush()

    def get_user(email):
        return User.query.filter_by(email=email).first()

    if FoodDonation.query.count() == 0:
        posted_donations = [
            dict(
                food_name='Vegetable Biryani',
                category='cooked_meal',
                description='Fresh vegetable biryani prepared for a small event. 30 portions available.',
                quantity='15 kg / 30 portions',
                serves_people=30,
                food_type='vegetarian',
                storage_info='Keep covered. Consume within 4 hours of preparation.',
                pickup_address='Hotel Sangam, MG Road, Bagalkote',
                pickup_city='Bagalkote',
                pickup_latitude=16.1848,
                pickup_longitude=75.6967,
                preparation_datetime=now - timedelta(hours=1),
                collection_deadline=now + timedelta(hours=6),
                donor_email='sangam@example.com',
            ),
            dict(
                food_name='Assorted Sweets & Snacks',
                category='snacks',
                description='Sealed boxed sweets and savory snacks.',
                quantity='5 kg (sealed boxes)',
                serves_people=50,
                food_type='vegetarian',
                storage_info='Room temperature, sealed.',
                pickup_address='Station Road, Near Bank of India, Bagalkote',
                pickup_city='Bagalkote',
                pickup_latitude=16.1900,
                pickup_longitude=75.7020,
                preparation_datetime=now - timedelta(hours=2),
                collection_deadline=now + timedelta(hours=8),
                donor_email='donor@example.com',
            ),
            dict(
                food_name='Fresh Bread (40 Loaves)',
                category='bakery',
                description='Unsold fresh whole wheat and plain white loaves.',
                quantity='40 loaves',
                serves_people=80,
                food_type='vegetarian',
                storage_info='Store in cool dry place.',
                pickup_address='Golden Bakery, Old Town, Bagalkote',
                pickup_city='Bagalkote',
                pickup_latitude=16.1780,
                pickup_longitude=75.6900,
                preparation_datetime=now - timedelta(hours=3),
                collection_deadline=now + timedelta(hours=14),
                donor_email='bakery@example.com',
            ),
        ]
        for d in posted_donations:
            donor = get_user(d.pop('donor_email'))
            if donor:
                donation = FoodDonation(
                    donor_id=donor.id, status='posted',
                    created_at=now - timedelta(hours=2),
                    updated_at=now - timedelta(hours=2),
                    **d
                )
                db.session.add(donation)
                db.session.flush()
                db.session.add(DonationTracking(
                    donation_id=donation.id, updated_by=donor.id,
                    status='posted', notes='Donation listed on FoodShare platform.',
                    timestamp=donation.created_at,
                ))

    db.session.commit()
    print('Sample demo data seeded (passwords set from SEED_DEMO_PASSWORD env var or randomized).')


if __name__ == '__main__':
    create_database()
