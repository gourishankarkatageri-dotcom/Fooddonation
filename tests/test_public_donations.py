import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app, db
from app.models import FoodDonation, User


class PublicDonationTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app('testing')
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()
            self.admin = User(
                full_name='Admin User',
                email='admin@donations.test',
                phone='9999999999',
                role='admin',
                is_active=True,
            )
            self.admin.set_password('StrongAdmin#2026!')
            self.donor = User(
                full_name='Donor User',
                email='donor@donations.test',
                phone='9876543210',
                role='donor',
                is_active=True,
            )
            self.donor.set_password('StrongDonor#2026!')
            db.session.add_all([self.admin, self.donor])
            db.session.commit()
            self.donor_id = self.donor.id

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def csrf_token(self):
        response = self.client.get('/api/auth/csrf-token')
        self.assertEqual(response.status_code, 200)
        return response.get_json()['data']['csrf_token']

    def login_admin(self):
        response = self.client.post('/auth/login', data={
            'csrf_token': self.csrf_token(),
            'email': 'admin@donations.test',
            'password': 'StrongAdmin#2026!',
        })
        self.assertEqual(response.status_code, 302)

    def create_donation(self, deadline=None):
        with self.app.app_context():
            donation = FoodDonation(
                donor_id=self.donor_id,
                food_name='Fresh vegetable meals',
                category='cooked_meal',
                description='Freshly prepared portions',
                quantity='20 meals',
                serves_people=20,
                food_type='vegetarian',
                preparation_datetime=datetime.utcnow(),
                collection_deadline=deadline or datetime.utcnow() + timedelta(days=1),
                pickup_address='12 Main Road',
                pickup_city='Bagalkote',
                pickup_latitude=16.18,
                pickup_longitude=75.69,
                status='posted',
            )
            db.session.add(donation)
            db.session.commit()
            return donation.id

    def test_public_detail_and_listing_link_include_image_fallback(self):
        donation_id = self.create_donation()
        listing = self.client.get('/listings')
        detail = self.client.get(f'/donations/{donation_id}')

        self.assertEqual(listing.status_code, 200)
        self.assertIn(f'/donations/{donation_id}'.encode(), listing.data)
        self.assertIn(b'food-placeholder.svg', listing.data)
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b'Fresh vegetable meals', detail.data)
        self.assertIn(b'Get directions', detail.data)
        self.assertIn(b'Browse available food', detail.data)
        self.assertIn(b'openstreetmap.org/directions', detail.data)
        self.assertIn(b'tile.openstreetmap.org', detail.data)
        self.assertIn(
            b'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=',
            detail.data,
        )

    def test_expired_donation_is_not_publicly_viewable(self):
        donation_id = self.create_donation(datetime.utcnow() - timedelta(minutes=1))
        response = self.client.get(f'/donations/{donation_id}')
        self.assertEqual(response.status_code, 404)

    def test_map_page_uses_openstreetmap_without_api_key(self):
        response = self.client.get('/map')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'tile.openstreetmap.org', response.data)
        self.assertIn(b'leaflet.js', response.data)
        self.assertNotIn(b'maps.googleapis.com', response.data)

    def test_admin_can_create_and_edit_donations(self):
        self.login_admin()
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        now = datetime.utcnow()
        form_data = {
            'csrf_token': self.csrf_token(),
            'food_name': 'Community lunch',
            'category': 'cooked_meal',
            'description': 'Lunch portions',
            'quantity': '12 portions',
            'serves_people': '12',
            'food_type': 'vegetarian',
            'preparation_datetime': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
            'collection_deadline': (now + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
            'storage_info': 'Keep chilled',
            'pickup_address': '5 Market Street',
            'pickup_city': 'Bagalkote',
            'pickup_latitude': '16.18',
            'pickup_longitude': '75.69',
            'status': 'posted',
            'donor_id': str(self.donor_id),
        }
        created = self.client.post(f'{admin_prefix}/donations/new', data=form_data)
        self.assertEqual(created.status_code, 302)
        donation_id = int(created.location.rstrip('/').split('/')[-1])

        edit_response = self.client.post(
            f'{admin_prefix}/donation/{donation_id}/edit',
            data={**form_data, 'food_name': 'Updated community lunch'},
        )
        self.assertEqual(edit_response.status_code, 302)
        with self.app.app_context():
            saved = db.session.get(FoodDonation, donation_id)
            self.assertEqual(saved.food_name, 'Updated community lunch')
            self.assertEqual(saved.pickup_latitude, 16.18)
            self.assertEqual(saved.donor_id, self.donor_id)

    def test_admin_rejects_out_of_range_coordinates(self):
        self.login_admin()
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        now = datetime.utcnow()
        response = self.client.post(f'{admin_prefix}/donations/new', data={
            'csrf_token': self.csrf_token(),
            'food_name': 'Invalid location meal',
            'category': 'cooked_meal',
            'quantity': '4 portions',
            'serves_people': '4',
            'food_type': 'vegetarian',
            'preparation_datetime': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M'),
            'collection_deadline': (now + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
            'pickup_address': '5 Market Street',
            'pickup_city': 'Bagalkote',
            'pickup_latitude': '91',
            'pickup_longitude': '75',
            'status': 'posted',
            'donor_id': str(self.donor_id),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Latitude must be between -90 and 90.', response.data)
        with self.app.app_context():
            self.assertIsNone(FoodDonation.query.filter_by(food_name='Invalid location meal').first())

    def test_admin_create_is_hidden_from_unauthenticated_users(self):
        admin_prefix = self.app.config['ADMIN_URL_PREFIX']
        self.assertEqual(self.client.get(f'{admin_prefix}/donations/new').status_code, 404)


if __name__ == '__main__':
    unittest.main()
