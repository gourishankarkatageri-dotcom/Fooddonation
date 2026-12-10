from datetime import datetime
from app import db, login_manager
from flask_login import UserMixin
from app.security import hash_password, verify_password


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(150), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.Enum('donor', 'ngo', 'volunteer', 'admin'), nullable=False)
    address = db.Column(db.Text, nullable=True)
    city = db.Column(db.String(100), nullable=True)
    organisation_name = db.Column(db.String(200), nullable=True)  # For NGOs
    is_active = db.Column(db.Boolean, default=True)
    is_verified = db.Column(db.Boolean, default=False)
    profile_image = db.Column(db.String(255), nullable=True)

    # Brute-force protection / account lockout state
    failed_login_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime, nullable=True)
    last_failed_login_at = db.Column(db.DateTime, nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    donations = db.relationship('FoodDonation', foreign_keys='FoodDonation.donor_id',
                                backref='donor', lazy='dynamic')
    accepted_donations = db.relationship('FoodDonation', foreign_keys='FoodDonation.accepted_by_id',
                                         backref='acceptor', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic',
                                    cascade='all, delete-orphan')
    tracking_updates = db.relationship('DonationTracking', backref='updated_by_user', lazy='dynamic')

    @property
    def name(self):
        return self.full_name

    def set_password(self, password):
        """Hash and store password using Argon2id."""
        self.password_hash = hash_password(password)

    def check_password(self, password):
        """Verify password and transparently upgrade legacy hashes to Argon2id."""
        is_valid, needs_rehash = verify_password(self.password_hash, password)
        if is_valid and needs_rehash:
            self.password_hash = hash_password(password)
        return is_valid

    def get_unread_notification_count(self):
        return self.notifications.filter_by(is_read=False).count()

    def __repr__(self):
        return f'<User {self.email} ({self.role})>'


class FoodDonation(db.Model):
    __tablename__ = 'food_donations'

    id = db.Column(db.Integer, primary_key=True)
    donor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    accepted_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    # Food details
    food_name = db.Column(db.String(200), nullable=False)
    category = db.Column(db.Enum(
        'cooked_meal', 'raw_ingredients', 'bakery', 'fruits_vegetables',
        'dairy', 'packaged_food', 'beverages', 'snacks', 'other'
    ), nullable=False)
    description = db.Column(db.Text, nullable=True)
    quantity = db.Column(db.String(100), nullable=False)
    serves_people = db.Column(db.Integer, nullable=False)
    food_type = db.Column(db.Enum('vegetarian', 'non_vegetarian', 'vegan'), nullable=False)
    preparation_datetime = db.Column(db.DateTime, nullable=False)
    storage_info = db.Column(db.Text, nullable=True)
    collection_deadline = db.Column(db.DateTime, nullable=False)

    # Location
    pickup_address = db.Column(db.Text, nullable=False)
    pickup_city = db.Column(db.String(100), nullable=False)
    pickup_latitude = db.Column(db.Float, nullable=True)
    pickup_longitude = db.Column(db.Float, nullable=True)

    # Status & tracking
    status = db.Column(db.Enum('posted', 'accepted', 'picked_up', 'delivered', 'completed', 'expired', 'cancelled'),
                       nullable=False, default='posted', index=True)
    food_image = db.Column(db.String(255), nullable=True)

    # Timestamps
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    accepted_at = db.Column(db.DateTime, nullable=True)
    picked_up_at = db.Column(db.DateTime, nullable=True)
    delivered_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    tracking_history = db.relationship('DonationTracking', backref='donation',
                                       lazy='dynamic', cascade='all, delete-orphan')

    @property
    def category_display(self):
        display_map = {
            'cooked_meal': 'Cooked Meal',
            'raw_ingredients': 'Raw Ingredients',
            'bakery': 'Bakery Items',
            'fruits_vegetables': 'Fruits & Vegetables',
            'dairy': 'Dairy Products',
            'packaged_food': 'Packaged Food',
            'beverages': 'Beverages',
            'snacks': 'Snacks',
            'other': 'Other'
        }
        return display_map.get(self.category, self.category)

    @property
    def status_display(self):
        display_map = {
            'posted': 'Posted',
            'accepted': 'Accepted',
            'picked_up': 'Picked Up',
            'delivered': 'Delivered',
            'completed': 'Completed',
            'expired': 'Expired',
            'cancelled': 'Cancelled'
        }
        return display_map.get(self.status, self.status)

    @property
    def is_available(self):
        return self.status == 'posted' and self.collection_deadline > datetime.utcnow()

    @property
    def expiry_date(self):
        return self.collection_deadline

    @property
    def city(self):
        return self.pickup_city

    @property
    def status_step(self):
        steps = ['posted', 'accepted', 'picked_up', 'delivered', 'completed']
        try:
            return steps.index(self.status) + 1
        except ValueError:
            return 0

    def __repr__(self):
        return f'<FoodDonation {self.food_name} by user {self.donor_id}>'


class DonationTracking(db.Model):
    __tablename__ = 'donation_tracking'

    id = db.Column(db.Integer, primary_key=True)
    donation_id = db.Column(db.Integer, db.ForeignKey('food_donations.id'), nullable=False)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    status = db.Column(db.String(50), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<DonationTracking donation={self.donation_id} status={self.status}>'


class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.Enum('donation', 'acceptance', 'pickup', 'delivery',
                                          'completion', 'system', 'alert'), default='system')
    is_read = db.Column(db.Boolean, default=False)
    related_donation_id = db.Column(db.Integer, db.ForeignKey('food_donations.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Notification to user={self.user_id} type={self.notification_type}>'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
