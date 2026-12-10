"""
Automated security verification suite for FoodShare Platform.
Uses TestingConfig (in-memory SQLite) so no external MySQL server is required.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app, db
from app.models import User
from config import ProductionConfig


class SecurityTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

            admin = User(
                full_name='Admin User',
                email='admin@test.local',
                phone='9999999999',
                role='admin',
                city='Bagalkote',
                is_active=True,
            )
            admin.set_password('StrongAdmin#2026!')

            donor = User(
                full_name='Donor User',
                email='donor@test.local',
                phone='9876543210',
                role='donor',
                city='Bagalkote',
                is_active=True,
            )
            donor.set_password('StrongDonor#2026!')

            db.session.add_all([admin, donor])
            db.session.commit()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def _get_csrf_token(self):
        resp = self.client.get('/api/auth/csrf-token')
        self.assertEqual(resp.status_code, 200)
        return resp.get_json()['data']['csrf_token']

    def test_strong_memory_hard_password_hashing(self):
        with self.app.app_context():
            donor = User.query.filter_by(email='donor@test.local').first()
            self.assertTrue(
                donor.password_hash.startswith(('$argon2id$', 'scrypt:')),
                f'Unexpected weak hash prefix: {donor.password_hash[:20]}'
            )
            self.assertNotEqual(donor.password_hash, 'StrongDonor#2026!')
            self.assertTrue(donor.check_password('StrongDonor#2026!'))
            self.assertFalse(donor.check_password('WrongPassword!1'))

    def test_legacy_pbkdf2_hash_upgrades_on_login(self):
        from werkzeug.security import generate_password_hash
        with self.app.app_context():
            donor = User.query.filter_by(email='donor@test.local').first()
            donor.password_hash = generate_password_hash('LegacyPass#2026!', method='pbkdf2:sha256')
            db.session.commit()
            self.assertTrue(donor.password_hash.startswith('pbkdf2:'))
            self.assertTrue(donor.check_password('LegacyPass#2026!'))
            self.assertTrue(donor.password_hash.startswith(('$argon2id$', 'scrypt:')))

    def test_csrf_enforced_on_post(self):
        resp = self.client.post('/auth/login', data={
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        })
        self.assertEqual(resp.status_code, 400)

    def test_secure_session_cookie_flags(self):
        token = self._get_csrf_token()
        resp = self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        })
        self.assertEqual(resp.status_code, 302)
        cookies = resp.headers.getlist('Set-Cookie')
        session_cookie = [c for c in cookies if c.startswith('session=')]
        self.assertTrue(session_cookie, 'Expected session cookie to be set')
        self.assertIn('HttpOnly', session_cookie[0])
        self.assertIn('SameSite=Lax', session_cookie[0])

    def test_open_redirect_blocked(self):
        token = self._get_csrf_token()
        resp = self.client.post('/auth/login?next=https://evil.example.com/phish', data={
            'csrf_token': token,
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn('evil.example.com', resp.location)

        self.client.get('/auth/logout')
        token2 = self._get_csrf_token()
        resp2 = self.client.post('/auth/login?next=//evil.example.com', data={
            'csrf_token': token2,
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        })
        self.assertEqual(resp2.status_code, 302)
        self.assertNotIn('evil.example.com', resp2.location)

    def test_hidden_admin_panel_not_discoverable(self):
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        admin_api = self.app.config['ADMIN_API_PREFIX']

        # Default /admin and old /admin/setup-admin must return 404
        self.assertEqual(self.client.get('/admin/dashboard').status_code, 404)
        self.assertEqual(self.client.get('/admin/setup-admin').status_code, 404)
        self.assertEqual(self.client.get(f'{admin_prefix}/setup-admin').status_code, 404)

        # Unauthenticated caller gets 404 (not 302 or 403)
        self.assertEqual(self.client.get(f'{admin_prefix}/dashboard').status_code, 404)
        self.assertEqual(self.client.get(f'{admin_api}/users').status_code, 404)

        # Non-admin (donor) also gets 404
        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        })
        self.assertEqual(self.client.get(f'{admin_prefix}/dashboard').status_code, 404)
        self.assertEqual(self.client.get(f'{admin_api}/users').status_code, 404)

        # Authenticated admin gets 200
        self.client.get('/auth/logout')
        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'admin@test.local',
            'password': 'StrongAdmin#2026!',
        })
        self.assertEqual(self.client.get(f'{admin_prefix}/dashboard').status_code, 200)
        self.assertEqual(self.client.get(f'{admin_api}/users').status_code, 200)

    def test_registration_blocks_admin_role(self):
        token = self._get_csrf_token()
        resp = self.client.post('/api/auth/register', json={
            'full_name': 'Attacker User',
            'email': 'attacker@test.local',
            'phone': '9876543211',
            'password': 'StrongPassword#1',
            'role': 'admin',
            'city': 'Bagalkote',
        }, headers={'X-CSRFToken': token})
        self.assertEqual(resp.status_code, 422)
        with self.app.app_context():
            self.assertIsNone(User.query.filter_by(email='attacker@test.local').first())

    def test_admin_can_view_registered_profile_and_successful_login_time(self):
        registration_password = 'StrongUser#2026!'
        token = self._get_csrf_token()
        response = self.client.post(
            '/api/auth/register',
            json={
                'full_name': 'Real Registered User',
                'email': 'real.user@test.local',
                'phone': '9876543212',
                'password': registration_password,
                'role': 'donor',
                'city': 'Bagalkote',
                'address': '12 Oak Street',
            },
            headers={'X-CSRFToken': token},
        )
        self.assertEqual(response.status_code, 201)

        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'admin@test.local',
            'password': 'StrongAdmin#2026!',
        })
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        users_html = self.client.get(f'{admin_prefix}/users?search=Oak').get_data(as_text=True)
        self.assertIn('Real Registered User', users_html)
        self.assertIn('real.user@test.local', users_html)
        self.assertIn('9876543212', users_html)
        self.assertIn('12 Oak Street', users_html)
        self.assertIn('Not logged in yet', users_html)
        self.assertNotIn(registration_password, users_html)

        self.client.get('/auth/logout')
        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'real.user@test.local',
            'password': registration_password,
        })
        with self.app.app_context():
            user = User.query.filter_by(email='real.user@test.local').first()
            self.assertIsNotNone(user.last_login_at)

    def test_account_lockout_and_rate_limiting(self):
        token = self._get_csrf_token()
        # Trigger failed attempts up to MAX_LOGIN_ATTEMPTS (5) using distinct client IPs
        for i in range(5):
            resp = self.client.post(
                '/api/auth/login',
                json={'email': 'donor@test.local', 'password': 'WrongPassword!1'},
                headers={'X-CSRFToken': token},
                environ_base={'REMOTE_ADDR': f'10.0.0.{i + 1}'},
            )
            self.assertIn(resp.status_code, (401, 429))

        # Subsequent attempt with even the CORRECT password must be locked (429)
        resp_locked = self.client.post(
            '/api/auth/login',
            json={'email': 'donor@test.local', 'password': 'StrongDonor#2026!'},
            headers={'X-CSRFToken': token},
            environ_base={'REMOTE_ADDR': '10.0.0.99'},
        )
        self.assertEqual(resp_locked.status_code, 429)

        # Rate limiting check: >5 rapid requests from same IP
        for _ in range(5):
            self.client.post(
                '/api/auth/login',
                json={'email': 'nobody@test.local', 'password': 'WrongPassword!1'},
                headers={'X-CSRFToken': token},
                environ_base={'REMOTE_ADDR': '10.0.1.1'},
            )
        resp_rate = self.client.post(
            '/api/auth/login',
            json={'email': 'nobody@test.local', 'password': 'WrongPassword!1'},
            headers={'X-CSRFToken': token},
            environ_base={'REMOTE_ADDR': '10.0.1.1'},
        )
        self.assertEqual(resp_rate.status_code, 429)

    def test_production_config_fails_closed_without_secrets(self):
        orig_secret = os.environ.get('SECRET_KEY')
        try:
            os.environ['SECRET_KEY'] = 'dev-secret-key-change-in-prod'
            with self.assertRaises(RuntimeError):
                ProductionConfig.validate()
        finally:
            if orig_secret is not None:
                os.environ['SECRET_KEY'] = orig_secret
            else:
                os.environ.pop('SECRET_KEY', None)

    def test_public_pages_and_admin_charts_render_cleanly(self):
        # Public pages render 200 without dead placeholder links
        for path in ('/', '/listings', '/map', '/about', '/contact', '/auth/login', '/auth/register'):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f'Expected 200 for {path}')

        login_html = self.client.get('/auth/login').get_data(as_text=True)
        self.assertNotIn('Forgot password?', login_html)
        self.assertNotIn('Guest visitor', login_html)

        # Admin dashboard renders Chart.js scripts (block scripts) without dead Quick Actions
        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'admin@test.local',
            'password': 'StrongAdmin#2026!',
        })
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        admin_html = self.client.get(f'{admin_prefix}/dashboard').get_data(as_text=True)
        self.assertIn('monthlyChart', admin_html)
        self.assertIn('new Chart(', admin_html)
        self.assertNotIn('Download Reports', admin_html)
        self.assertNotIn('Platform Settings', admin_html)

    def test_map_uses_google_maps_and_reports_missing_key(self):
        self.app.config['GOOGLE_MAPS_API_KEY'] = 'test-browser-key'
        map_html = self.client.get('/map').get_data(as_text=True)
        self.assertIn('maps.googleapis.com/maps/api/js', map_html)
        self.assertIn('callback=initGoogleMap', map_html)
        self.assertIn('language=en', map_html)
        self.assertNotIn('leaflet.js', map_html)

        self.app.config['GOOGLE_MAPS_API_KEY'] = ''
        missing_key_html = self.client.get('/map').get_data(as_text=True)
        self.assertIn('Google Maps is not configured', missing_key_html)

    def test_role_navigation_flows_and_preview_clean(self):
        from datetime import datetime, timedelta
        from app.models import FoodDonation

        # Create an NGO, a Volunteer, and an active donation
        with self.app.app_context():
            donor = User.query.filter_by(email='donor@test.local').first()
            ngo = User(
                full_name='Priya Sharma',
                email='ngo@test.local',
                phone='9123456789',
                role='ngo',
                organisation_name='Akshaya Foundation',
                city='Bagalkote',
                is_active=True,
            )
            ngo.set_password('StrongNgo#2026!')
            vol = User(
                full_name='Suresh Patil',
                email='vol@test.local',
                phone='9988776655',
                role='volunteer',
                city='Bagalkote',
                is_active=True,
            )
            vol.set_password('StrongVol#2026!')
            db.session.add_all([ngo, vol])
            db.session.flush()

            d = FoodDonation(
                donor_id=donor.id,
                food_name='Vegetable Biryani',
                category='cooked_meal',
                description='Fresh biryani',
                quantity='10 kg',
                serves_people=30,
                food_type='vegetarian',
                preparation_datetime=datetime.utcnow(),
                collection_deadline=datetime.utcnow() + timedelta(hours=5),
                pickup_address='MG Road, Bagalkote',
                pickup_city='Bagalkote',
                status='posted',
            )
            db.session.add(d)
            db.session.commit()
            donation_id = d.id

        # All roles use the same public detail page; account-specific actions remain on that page.
        guest_listings = self.client.get('/listings').get_data(as_text=True)
        self.assertIn('Log in to coordinate pickup', self.client.get(f'/donations/{donation_id}').get_data(as_text=True))
        self.assertIn(f'/donations/{donation_id}', guest_listings)

        # Volunteer login -> dashboard renders and the public detail offers the pickup action.
        token = self._get_csrf_token()
        r_vol = self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'vol@test.local',
            'password': 'StrongVol#2026!',
        }, follow_redirects=True)
        self.assertEqual(r_vol.status_code, 200)
        vol_dash = r_vol.get_data(as_text=True)
        self.assertIn('My Pickups', vol_dash)
        vol_listings = self.client.get('/listings').get_data(as_text=True)
        self.assertIn(f'/donations/{donation_id}', vol_listings)
        self.assertIn('Accept for pickup', self.client.get(f'/donations/{donation_id}').get_data(as_text=True))

        # NGO login -> dashboard renders and the public detail offers the NGO pickup action.
        self.client.get('/auth/logout')
        token = self._get_csrf_token()
        r_ngo = self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'ngo@test.local',
            'password': 'StrongNgo#2026!',
        }, follow_redirects=True)
        self.assertEqual(r_ngo.status_code, 200)
        self.assertIn('My Collections', r_ngo.get_data(as_text=True))
        ngo_listings = self.client.get('/listings').get_data(as_text=True)
        self.assertIn(f'/donations/{donation_id}', ngo_listings)
        self.assertIn('Accept donation', self.client.get(f'/donations/{donation_id}').get_data(as_text=True))

        # Donor login -> dashboard renders and their detail page retains a management link.
        self.client.get('/auth/logout')
        token = self._get_csrf_token()
        r_donor = self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'donor@test.local',
            'password': 'StrongDonor#2026!',
        }, follow_redirects=True)
        self.assertEqual(r_donor.status_code, 200)
        donor_listings = self.client.get('/listings').get_data(as_text=True)
        self.assertIn(f'/donations/{donation_id}', donor_listings)
        self.assertIn('Manage your donation', self.client.get(f'/donations/{donation_id}').get_data(as_text=True))

        # Public & non-admin pages must leak ZERO clues about hidden admin URL or Admin Panel
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        for path in ('/', '/auth/login', '/listings'):
            body = self.client.get(path).get_data(as_text=True)
            self.assertNotIn(admin_prefix, body)
            self.assertNotIn('Admin Panel', body)

        # Authenticated admin logging in via normal /auth/login lands directly on Admin Dashboard
        self.client.get('/auth/logout')
        token = self._get_csrf_token()
        r_admin = self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'admin@test.local',
            'password': 'StrongAdmin#2026!',
        }, follow_redirects=True)
        self.assertEqual(r_admin.status_code, 200)
        admin_body = r_admin.get_data(as_text=True)
        self.assertIn('Analytics Dashboard', admin_body)
        self.assertIn('Admin Panel', admin_body)

        # Verify preview.html has zero dev controls on screen
        preview_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'preview.html'))
        with open(preview_path, 'r', encoding='utf-8') as f:
            preview_html = f.read()
        self.assertNotIn('class="page-tabs"', preview_html)
        self.assertNotIn('Preview NGO View', preview_html)
        self.assertNotIn('Preview Donor View', preview_html)
        self.assertNotIn('live application connected to the database', preview_html)

    def test_optional_database_falls_back_to_sqlite(self):
        from config import _resolve_dev_database_uri
        orig_db = os.environ.get('DATABASE_URL')
        try:
            os.environ.pop('DATABASE_URL', None)
            self.assertTrue(_resolve_dev_database_uri().startswith('sqlite:///'))
            os.environ['DATABASE_URL'] = 'mysql+pymysql://root:CHANGE_ME_DB_PASSWORD@localhost/food_donation_db'
            self.assertTrue(_resolve_dev_database_uri().startswith('sqlite:///'))
            os.environ['DATABASE_URL'] = 'mysql+pymysql://realuser:RealPass@db.host/food_donation_db'
            self.assertEqual(_resolve_dev_database_uri(), 'mysql+pymysql://realuser:RealPass@db.host/food_donation_db')
        finally:
            if orig_db is not None:
                os.environ['DATABASE_URL'] = orig_db
            else:
                os.environ.pop('DATABASE_URL', None)

    def test_website_manager_who_got_who_and_assignments(self):
        from datetime import datetime, timedelta
        from app.models import FoodDonation

        with self.app.app_context():
            donor = User.query.filter_by(email='donor@test.local').first()
            ngo = User(
                full_name='Priya Sharma',
                email='ngo@test.local',
                phone='9123456789',
                role='ngo',
                organisation_name='Akshaya Foundation',
                city='Bagalkote',
                is_active=True,
            )
            ngo.set_password('StrongNgo#2026!')
            vol = User(
                full_name='Suresh Patil',
                email='vol@test.local',
                phone='9988776655',
                role='volunteer',
                city='Bagalkote',
                is_active=True,
            )
            vol.set_password('StrongVol#2026!')
            db.session.add_all([ngo, vol])
            db.session.flush()
            ngo_id = ngo.id
            vol_id = vol.id

            d = FoodDonation(
                donor_id=donor.id,
                food_name='Vegetable Biryani',
                category='cooked_meal',
                description='Fresh biryani',
                quantity='10 kg',
                serves_people=30,
                food_type='vegetarian',
                preparation_datetime=datetime.utcnow(),
                collection_deadline=datetime.utcnow() + timedelta(hours=5),
                pickup_address='MG Road, Bagalkote',
                pickup_city='Bagalkote',
                status='posted',
            )
            db.session.add(d)
            db.session.commit()
            donation_id = d.id

        admin_prefix = self.app.config['ADMIN_URL_PREFIX']

        # Unauthenticated callers get 404 on admin manager routes
        self.assertEqual(self.client.get(f'{admin_prefix}/donation/{donation_id}').status_code, 404)

        # Login as Admin
        token = self._get_csrf_token()
        self.client.post('/auth/login', data={
            'csrf_token': token,
            'email': 'admin@test.local',
            'password': 'StrongAdmin#2026!',
        })

        # Verify NGO account
        token = self._get_csrf_token()
        r_ver = self.client.post(f'{admin_prefix}/verify-user/{ngo_id}', data={'csrf_token': token}, follow_redirects=True)
        self.assertEqual(r_ver.status_code, 200)
        self.assertIn('Akshaya Foundation', r_ver.get_data(as_text=True))

        # Assign donation to NGO -> check Who Got Who detail page & donations list filter
        token = self._get_csrf_token()
        r_assign = self.client.post(
            f'{admin_prefix}/donation/{donation_id}/assign',
            data={'csrf_token': token, 'collector_id': str(ngo_id)},
            follow_redirects=True,
        )
        self.assertEqual(r_assign.status_code, 200)
        detail_html = r_assign.get_data(as_text=True)
        self.assertIn('Donor User', detail_html)
        self.assertIn('Akshaya Foundation', detail_html)

        # Reassign to Volunteer and verify collector_role=volunteer filter
        token = self._get_csrf_token()
        self.client.post(
            f'{admin_prefix}/donation/{donation_id}/assign',
            data={'csrf_token': token, 'collector_id': str(vol_id)},
            follow_redirects=True,
        )
        vol_filtered = self.client.get(f'{admin_prefix}/donations?collector_role=volunteer').get_data(as_text=True)
        self.assertIn('Suresh Patil', vol_filtered)
        self.assertIn('Donor User', vol_filtered)

        # Update lifecycle status cleanly
        token = self._get_csrf_token()
        r_stat = self.client.post(
            f'{admin_prefix}/donation/{donation_id}/status',
            data={'csrf_token': token, 'status': 'picked_up', 'notes': 'Verified pickup with volunteer'},
            follow_redirects=True,
        )
        self.assertEqual(r_stat.status_code, 200)
        self.assertIn('Verified pickup with volunteer', r_stat.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main(verbosity=2)
