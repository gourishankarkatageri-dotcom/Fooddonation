"""
REST API — FoodShare Platform
Complete API with authentication, donations, users, notifications, admin.

Base URL: /api/v1/
All JSON responses follow the format:
  { "success": true/false, "data": {...}, "message": "...", "errors": [] }
"""

from flask import Blueprint, jsonify, request, current_app, session, render_template
from flask_login import current_user, login_user, logout_user
from flask_wtf.csrf import generate_csrf
from app.models import FoodDonation, Notification, User, DonationTracking
from app import db, limiter
from app.security import (
    api_admin_required,
    api_login_required,
    api_roles_required,
    is_account_locked,
    record_failed_login,
    reset_failed_logins,
    validate_password_strength,
)
from datetime import datetime
import re

api_bp = Blueprint('api', __name__)
admin_api_bp = Blueprint('admin_api', __name__)


@admin_api_bp.before_request
def enforce_hidden_admin_api():
    """Fail closed with 404 JSON for all hidden admin API routes if not active admin."""
    if (
        not current_user.is_authenticated
        or not current_user.is_active
        or current_user.role != 'admin'
    ):
        return error('Endpoint not found.', code=404)


# ============================================================
#  RESPONSE HELPERS
# ============================================================

def success(data=None, message='Success', code=200):
    return jsonify({
        'success': True,
        'message': message,
        'data': data or {}
    }), code


def error(message='An error occurred', errors=None, code=400):
    return jsonify({
        'success': False,
        'message': message,
        'errors': errors or []
    }), code


# Auth decorators imported from app.security (api_login_required, api_roles_required, api_admin_required)
roles_required = api_roles_required


# ============================================================
#  VALIDATORS
# ============================================================

def valid_email(email):
    return re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email)


def valid_phone(phone):
    return re.match(r'^[6-9]\d{9}$', phone)


def donation_to_dict(d, detail=False):
    """Serialize a FoodDonation object to dict."""
    base = {
        'id': d.id,
        'food_name': d.food_name,
        'food_category': d.category,            # model field: category
        'food_category_display': d.category_display,  # human-readable label
        'food_description': d.description,      # model field: description
        'quantity': d.quantity,
        'serves_people': d.serves_people,
        'food_type': d.food_type,
        'status': d.status,
        'status_display': d.status_display,
        'city': d.pickup_city,
        'collection_deadline': d.collection_deadline.isoformat() if d.collection_deadline else None,
        'preparation_datetime': d.preparation_datetime.isoformat() if d.preparation_datetime else None,
        'lat': d.pickup_latitude,
        'lng': d.pickup_longitude,
        'pickup_address': d.pickup_address,
        'pickup_latitude': d.pickup_latitude,
        'pickup_longitude': d.pickup_longitude,
        'storage_info': d.storage_info,
        'food_image': d.food_image,
        'food_image_url': f'/static/uploads/{d.food_image}' if d.food_image else '/static/images/food-placeholder.svg',
        'donor': {
            'id': d.donor.id,
            'name': d.donor.full_name,
            'email': d.donor.email,
            'phone': d.donor.phone,
            'address': d.donor.address,
            'city': d.donor.city,
        },
        'accepted_by': {
            'id': d.acceptor.id,
            'name': d.acceptor.full_name,
            'role': d.acceptor.role,
            'organisation_name': d.acceptor.organisation_name,
            'email': d.acceptor.email,
            'phone': d.acceptor.phone,
            'address': d.acceptor.address,
            'city': d.acceptor.city,
        } if d.acceptor else None,
        'created_at': d.created_at.isoformat() if d.created_at else None,
        'updated_at': d.updated_at.isoformat() if d.updated_at else None,
    }
    if detail:
        base['pickup_address'] = d.pickup_address
        base['storage_info'] = d.storage_info
        base['tracking'] = [
            {
                'status': t.status,
                'notes': t.notes,
                'timestamp': t.timestamp.isoformat(),
                'updated_by': t.updated_by_user.full_name if t.updated_by_user else None,
            }
            for t in d.tracking_history.order_by(DonationTracking.timestamp.desc()).all()
        ]
    return base


def user_to_dict(u, include_private=False):
    """Serialize a User object to dict."""
    base = {
        'id': u.id,
        'full_name': u.full_name,
        'role': u.role,
        'city': u.city,
        'is_active': u.is_active,
        'organisation_name': u.organisation_name,
        'created_at': u.created_at.isoformat() if u.created_at else None,
        'last_login_at': u.last_login_at.isoformat() if u.last_login_at else None,
    }
    if include_private:
        base['email'] = u.email
        base['phone'] = u.phone
        base['address'] = u.address
    return base


# ============================================================
#  AUTH API  /api/auth/*
# ============================================================

@api_bp.route('/auth/csrf-token', methods=['GET'])
def api_csrf_token():
    """GET /api/auth/csrf-token — Issue CSRF token for same-origin API clients."""
    return success(data={'csrf_token': generate_csrf()})


@api_bp.route('/auth/login', methods=['POST'])
@limiter.limit('5 per minute; 20 per hour')
def api_login():
    """
    POST /api/auth/login
    Body: { "email": "...", "password": "..." }
    Returns user info on success.
    """
    data = request.get_json(silent=True) or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return error('Email and password are required.', code=400)

    user = User.query.filter_by(email=email).first()
    if user and is_account_locked(user):
        db.session.commit()
        return error('Account temporarily locked due to too many failed attempts. Please try again later.', code=429)

    if not user or not user.check_password(password):
        if user:
            locked = record_failed_login(user, db.session)
            if locked:
                return error('Too many failed login attempts. Account temporarily locked.', code=429)
        return error('Invalid email or password.', code=401)

    if not user.is_active:
        return error('Your account has been suspended. Contact support.', code=403)

    reset_failed_logins(user, db.session)
    user.last_login_at = datetime.utcnow()
    db.session.commit()  # persist login timestamp and any transparent hash upgrade

    session.clear()
    session.permanent = True
    login_user(user)
    return success(
        data={'user': user_to_dict(user, include_private=True)},
        message=f'Welcome back, {user.full_name}!'
    )


@api_bp.route('/auth/register', methods=['POST'])
@limiter.limit('5 per hour')
def api_register():
    """
    POST /api/auth/register
    Body: { "full_name", "email", "phone", "password", "role", "city", "address", "organisation_name" }
    """
    data = request.get_json(silent=True) or {}

    full_name = data.get('full_name', '').strip()
    email = data.get('email', '').strip().lower()
    phone = data.get('phone', '').strip()
    password = data.get('password', '')
    role = data.get('role', '').strip().lower()
    city = data.get('city', '').strip()
    address = data.get('address', '').strip()
    organisation_name = data.get('organisation_name', '').strip()

    errors = []
    if not full_name or len(full_name) < 3:
        errors.append('Full name must be at least 3 characters.')
    if not valid_email(email):
        errors.append('Please provide a valid email address.')
    if not valid_phone(phone):
        errors.append('Please provide a valid 10-digit Indian mobile number.')
    errors.extend(validate_password_strength(password))
    if role not in ('donor', 'ngo', 'volunteer'):
        errors.append('Role must be one of: donor, ngo, volunteer.')
    if not city:
        errors.append('City is required.')
    if role == 'ngo' and not organisation_name:
        errors.append('Organisation name is required for NGO accounts.')
    if User.query.filter_by(email=email).first():
        errors.append('An account with this email already exists.')

    if errors:
        return error('Validation failed.', errors=errors, code=422)

    user = User(
        full_name=full_name, email=email, phone=phone,
        role=role, city=city, address=address,
        organisation_name=organisation_name if role == 'ngo' else None
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()

    welcome = Notification(
        user_id=user.id,
        title='Welcome to FoodShare!',
        message=f'Hello {full_name}! Your {role} account is ready. Start making a difference!',
        notification_type='system'
    )
    db.session.add(welcome)
    db.session.commit()

    return success(
        data={'user': user_to_dict(user, include_private=True)},
        message='Account created successfully!',
        code=201
    )


@api_bp.route('/auth/logout', methods=['POST'])
@api_login_required
def api_logout():
    """POST /api/auth/logout"""
    logout_user()
    session.clear()
    return success(message='Logged out successfully.')


@api_bp.route('/auth/me', methods=['GET'])
@api_login_required
def api_me():
    """GET /api/auth/me — Returns current user's profile."""
    return success(data={'user': user_to_dict(current_user, include_private=True)})


@api_bp.route('/auth/me', methods=['PUT'])
@api_login_required
def api_update_me():
    """PUT /api/auth/me — Update current user's profile."""
    data = request.get_json(silent=True) or {}
    errors = []

    if 'full_name' in data:
        if len(data['full_name'].strip()) < 3:
            errors.append('Full name must be at least 3 characters.')
        else:
            current_user.full_name = data['full_name'].strip()
    if 'phone' in data:
        if not valid_phone(data['phone'].strip()):
            errors.append('Invalid phone number.')
        else:
            current_user.phone = data['phone'].strip()
    if 'city' in data:
        current_user.city = data['city'].strip()
    if 'address' in data:
        current_user.address = data['address'].strip()
    if current_user.role == 'ngo' and 'organisation_name' in data:
        current_user.organisation_name = data['organisation_name'].strip()
    if 'new_password' in data:
        pwd_errors = validate_password_strength(data['new_password'])
        if pwd_errors:
            errors.extend(pwd_errors)
        else:
            current_user.set_password(data['new_password'])

    if errors:
        return error('Validation failed.', errors=errors, code=422)

    db.session.commit()
    return success(
        data={'user': user_to_dict(current_user, include_private=True)},
        message='Profile updated successfully.'
    )


# ============================================================
#  DONATIONS API  /api/donations/*
# ============================================================

@api_bp.route('/donations', methods=['GET'])
def api_list_donations():
    """
    GET /api/donations
    Query params: status, city, category, food_type, q, page, per_page
    Returns paginated list of donations.
    """
    status = request.args.get('status', 'posted')
    city = request.args.get('city', '').strip()
    category = request.args.get('category', '').strip()
    food_type = request.args.get('food_type', '').strip()
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = min(request.args.get('per_page', 12, type=int), 50)

    query = FoodDonation.query

    if status and status != 'all':
        query = query.filter(FoodDonation.status == status)
    else:
        query = query.filter(
            FoodDonation.status.in_(['posted', 'accepted', 'picked_up', 'delivered', 'completed'])
        )

    if q:
        query = query.filter(FoodDonation.food_name.ilike(f'%{q}%'))
    if city:
        query = query.filter(FoodDonation.pickup_city.ilike(f'%{city}%'))
    if category:
        query = query.filter(FoodDonation.category.ilike(f'%{category}%'))
    if food_type:
        query = query.filter(FoodDonation.food_type == food_type)

    # Only show non-expired donations for public listing
    if status == 'posted':
        query = query.filter(FoodDonation.collection_deadline > datetime.utcnow())

    paginated = query.order_by(FoodDonation.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    return success(data={
        'donations': [donation_to_dict(d) for d in paginated.items],
        'pagination': {
            'page': paginated.page,
            'per_page': per_page,
            'total': paginated.total,
            'pages': paginated.pages,
            'has_next': paginated.has_next,
            'has_prev': paginated.has_prev,
        }
    })


@api_bp.route('/donations/<int:donation_id>', methods=['GET'])
def api_get_donation(donation_id):
    """GET /api/donations/:id — Full donation detail including tracking history."""
    d = FoodDonation.query.get_or_404(donation_id)
    return success(data={'donation': donation_to_dict(d, detail=True)})


@api_bp.route('/donations', methods=['POST'])
@roles_required('donor')
def api_create_donation():
    """
    POST /api/donations
    Body: { food_name, food_category, food_description, quantity, serves_people,
            food_type, storage_info, pickup_address, city, collection_deadline,
            preparation_datetime, lat, lng }
    """
    data = request.get_json(silent=True) or {}
    errors = []

    required = ['food_name', 'food_category', 'quantity', 'serves_people',
                'food_type', 'pickup_address', 'city', 'collection_deadline']
    for field in required:
        if not data.get(field):
            errors.append(f'{field} is required.')

    if errors:
        return error('Validation failed.', errors=errors, code=422)

    try:
        deadline = datetime.fromisoformat(data['collection_deadline'])
        prep_dt = datetime.fromisoformat(data.get('preparation_datetime', datetime.utcnow().isoformat()))
    except (ValueError, TypeError):
        return error('Invalid date format. Use ISO 8601 (YYYY-MM-DDTHH:MM:SS).', code=422)

    if deadline <= datetime.utcnow():
        return error('Collection deadline must be in the future.', code=422)

    if data.get('food_type') not in ('vegetarian', 'non_vegetarian'):
        return error("food_type must be 'vegetarian' or 'non_vegetarian'.", code=422)

    donation = FoodDonation(
        donor_id=current_user.id,
        food_name=data['food_name'].strip(),
        category=data['food_category'].strip(),
        description=data.get('food_description', '').strip(),
        quantity=data['quantity'].strip(),
        serves_people=int(data['serves_people']),
        food_type=data['food_type'],
        storage_info=data.get('storage_info', '').strip(),
        pickup_address=data['pickup_address'].strip(),
        pickup_city=data['city'].strip(),
        collection_deadline=deadline,
        preparation_datetime=prep_dt,
        pickup_latitude=data.get('lat'),
        pickup_longitude=data.get('lng'),
        status='posted',
        created_at=datetime.utcnow()
    )
    db.session.add(donation)
    db.session.flush()

    tracking = DonationTracking(
        donation_id=donation.id,
        status='posted',
        notes='Donation posted.',
        updated_by=current_user.id,
        timestamp=datetime.utcnow()
    )
    db.session.add(tracking)

    # Notify all NGOs and volunteers
    ngos_vols = User.query.filter(
        User.role.in_(['ngo', 'volunteer']),
        User.is_active == True
    ).all()
    for u in ngos_vols:
        db.session.add(Notification(
            user_id=u.id,
            title='New Food Available!',
            message=f'{donation.food_name} posted by {current_user.full_name} in {donation.pickup_city}.',
            notification_type='donation',
            related_donation_id=donation.id
        ))

    db.session.commit()
    return success(
        data={'donation': donation_to_dict(donation, detail=True)},
        message='Donation posted successfully!',
        code=201
    )


@api_bp.route('/donations/<int:donation_id>', methods=['PUT'])
@roles_required('donor')
def api_update_donation(donation_id):
    """PUT /api/donations/:id — Update a donation (donor only, only if posted)."""
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.donor_id != current_user.id:
        return error('You can only edit your own donations.', code=403)
    if donation.status != 'posted':
        return error('Only donations with status "posted" can be edited.', code=400)

    data = request.get_json(silent=True) or {}
    # Map client-side field names to model attribute names
    field_map = {
        'food_name': 'food_name',
        'food_category': 'category',           # client sends food_category → model: category
        'food_description': 'description',     # client sends food_description → model: description
        'quantity': 'quantity',
        'serves_people': 'serves_people',
        'food_type': 'food_type',
        'storage_info': 'storage_info',
        'pickup_address': 'pickup_address',
        'pickup_city': 'pickup_city',
        'collection_deadline': 'collection_deadline',
        'preparation_datetime': 'preparation_datetime',
    }

    for client_field, model_field in field_map.items():
        if client_field in data:
            if model_field in ('collection_deadline', 'preparation_datetime'):
                try:
                    setattr(donation, model_field, datetime.fromisoformat(data[client_field]))
                except ValueError:
                    return error('Invalid date format.', code=422)
            elif model_field == 'serves_people':
                setattr(donation, model_field, int(data[client_field]))
            else:
                setattr(donation, model_field, str(data[client_field]).strip())

    donation.updated_at = datetime.utcnow()
    db.session.commit()
    return success(
        data={'donation': donation_to_dict(donation, detail=True)},
        message='Donation updated successfully.'
    )


@api_bp.route('/donations/<int:donation_id>', methods=['DELETE'])
@roles_required('donor')
def api_delete_donation(donation_id):
    """DELETE /api/donations/:id — Cancel a posted donation."""
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.donor_id != current_user.id:
        return error('You can only delete your own donations.', code=403)
    if donation.status not in ('posted', 'expired'):
        return error('Only posted or expired donations can be deleted.', code=400)

    donation.status = 'cancelled'
    donation.updated_at = datetime.utcnow()

    db.session.add(DonationTracking(
        donation_id=donation.id,
        status='cancelled',
        notes='Donation cancelled by donor.',
        updated_by=current_user.id,
        timestamp=datetime.utcnow()
    ))
    db.session.commit()
    return success(message='Donation cancelled successfully.')


@api_bp.route('/donations/<int:donation_id>/accept', methods=['POST'])
@roles_required('ngo', 'volunteer')
def api_accept_donation(donation_id):
    """POST /api/donations/:id/accept — NGO/Volunteer accepts a posted donation."""
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.status != 'posted':
        return error('This donation is no longer available for acceptance.', code=400)
    if donation.collection_deadline < datetime.utcnow():
        return error('This donation has expired.', code=400)

    donation.status = 'accepted'
    donation.accepted_by_id = current_user.id
    donation.updated_at = datetime.utcnow()

    data = request.get_json(silent=True) or {}
    db.session.add(DonationTracking(
        donation_id=donation.id,
        status='accepted',
        notes=data.get('notes', f'Accepted by {current_user.full_name}.'),
        updated_by=current_user.id,
        timestamp=datetime.utcnow()
    ))

    # Notify donor
    db.session.add(Notification(
        user_id=donation.donor_id,
        title='Your donation was accepted!',
        message=f'{current_user.full_name} ({current_user.role.upper()}) accepted your donation of {donation.food_name}.',
        notification_type='acceptance',
        related_donation_id=donation.id
    ))
    db.session.commit()
    return success(
        data={'donation': donation_to_dict(donation, detail=True)},
        message='Donation accepted successfully!'
    )


@api_bp.route('/donations/<int:donation_id>/status', methods=['POST'])
@roles_required('ngo', 'volunteer')
def api_update_status(donation_id):
    """
    POST /api/donations/:id/status
    Body: { "new_status": "picked_up|delivered|completed", "notes": "..." }
    """
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.accepted_by_id != current_user.id:
        return error('You are not assigned to this donation.', code=403)

    valid_transitions = {
        'accepted': ['picked_up'],
        'picked_up': ['delivered'],
        'delivered': ['completed'],
    }

    data = request.get_json(silent=True) or {}
    new_status = data.get('new_status', '').strip()

    allowed = valid_transitions.get(donation.status, [])
    if new_status not in allowed:
        return error(
            f'Invalid transition: {donation.status} → {new_status}. '
            f'Allowed: {", ".join(allowed) if allowed else "none"}.',
            code=400
        )

    donation.status = new_status
    donation.updated_at = datetime.utcnow()

    db.session.add(DonationTracking(
        donation_id=donation.id,
        status=new_status,
        notes=data.get('notes', f'Status updated to {new_status}.'),
        updated_by=current_user.id,
        timestamp=datetime.utcnow()
    ))

    # Notify donor
    status_labels = {
        'picked_up': 'has been picked up',
        'delivered': 'has been delivered',
        'completed': 'is marked as completed'
    }
    db.session.add(Notification(
        user_id=donation.donor_id,
        title=f'Donation {status_labels.get(new_status, "updated")}!',
        message=f'Your {donation.food_name} {status_labels.get(new_status, "status updated")} by {current_user.full_name}.',
        notification_type=new_status.replace('_', ''),
        related_donation_id=donation.id
    ))
    db.session.commit()
    return success(
        data={'donation': donation_to_dict(donation, detail=True)},
        message=f'Status updated to {new_status}.'
    )


# ============================================================
#  MY DONATIONS / COLLECTIONS
# ============================================================

@api_bp.route('/my/donations', methods=['GET'])
@roles_required('donor')
def api_my_donations():
    """GET /api/my/donations — Donor's own donation history."""
    status = request.args.get('status', '')
    page = request.args.get('page', 1, type=int)

    query = FoodDonation.query.filter_by(donor_id=current_user.id)
    if status:
        query = query.filter(FoodDonation.status == status)

    paginated = query.order_by(FoodDonation.created_at.desc()).paginate(
        page=page, per_page=10, error_out=False
    )
    return success(data={
        'donations': [donation_to_dict(d) for d in paginated.items],
        'pagination': {
            'page': paginated.page,
            'total': paginated.total,
            'pages': paginated.pages
        }
    })


@api_bp.route('/my/collections', methods=['GET'])
@roles_required('ngo', 'volunteer')
def api_my_collections():
    """GET /api/my/collections — NGO/Volunteer's accepted donations."""
    status = request.args.get('status', '')
    page = request.args.get('page', 1, type=int)

    query = FoodDonation.query.filter_by(accepted_by_id=current_user.id)
    if status:
        query = query.filter(FoodDonation.status == status)

    paginated = query.order_by(FoodDonation.updated_at.desc()).paginate(
        page=page, per_page=10, error_out=False
    )
    return success(data={
        'collections': [donation_to_dict(d) for d in paginated.items],
        'pagination': {
            'page': paginated.page,
            'total': paginated.total,
            'pages': paginated.pages
        }
    })


# ============================================================
#  MAP DATA
# ============================================================

@api_bp.route('/map/donations', methods=['GET'])
def api_map_donations():
    """
    GET /api/map/donations
    Returns all active donations with coordinates for map display.
    Optional: ?lat=&lng=&radius_km= for proximity filtering.
    """
    donations = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow(),
        FoodDonation.pickup_latitude.isnot(None),
        FoodDonation.pickup_longitude.isnot(None)
    ).all()

    return success(data={
        'donations': [{
            'id': d.id,
            'food_name': d.food_name,
            'category': d.category,
            'category_display': d.category_display,
            'description': d.description,
            'quantity': d.quantity,
            'serves_people': d.serves_people,
            'food_type': d.food_type,
            'city': d.pickup_city,
            'pickup_address': d.pickup_address,
            'lat': d.pickup_latitude,
            'lng': d.pickup_longitude,
            'deadline': d.collection_deadline.strftime('%d %b %Y %I:%M %p'),
            'expiry_date': d.collection_deadline.isoformat() if d.collection_deadline else None,
            'donor_name': d.donor.full_name,
            'status': d.status,
            'food_image_url': f'/static/uploads/{d.food_image}' if d.food_image else '/static/images/food-placeholder.svg',
        } for d in donations],
        'count': len(donations)
    })


# ——— Legacy alias kept for backward compat with main.js ———
@api_bp.route('/donations/map-data')
def donations_map_data():
    return api_map_donations()


# ============================================================
#  NOTIFICATIONS API
# ============================================================

@api_bp.route('/notifications', methods=['GET'])
@api_login_required
def api_list_notifications():
    """GET /api/notifications — Paginated notifications for current user."""
    page = request.args.get('page', 1, type=int)
    unread_only = request.args.get('unread', 'false').lower() == 'true'

    query = current_user.notifications
    if unread_only:
        query = query.filter_by(is_read=False)

    paginated = query.order_by(Notification.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    return success(data={
        'notifications': [{
            'id': n.id,
            'title': n.title,
            'message': n.message,
            'type': n.notification_type,
            'is_read': n.is_read,
            'related_donation_id': n.related_donation_id if hasattr(n, 'related_donation_id') else None,
            'created_at': n.created_at.isoformat(),
        } for n in paginated.items],
        'unread_count': current_user.notifications.filter_by(is_read=False).count(),
        'pagination': {
            'page': paginated.page,
            'total': paginated.total,
            'pages': paginated.pages,
        }
    })


@api_bp.route('/notifications/unread-count', methods=['GET'])
@api_login_required
def unread_notification_count():
    """GET /api/notifications/unread-count"""
    count = current_user.notifications.filter_by(is_read=False).count()
    return success(data={'count': count})


@api_bp.route('/notifications/<int:notif_id>/read', methods=['POST'])
@api_login_required
def api_mark_notification_read(notif_id):
    """POST /api/notifications/:id/read — Mark one notification as read."""
    notif = Notification.query.filter_by(
        id=notif_id, user_id=current_user.id
    ).first_or_404()
    notif.is_read = True
    db.session.commit()
    return success(message='Notification marked as read.')


# ——— Legacy alias ———
@api_bp.route('/notifications/mark-read/<int:notif_id>', methods=['POST'])
@api_login_required
def mark_notification_read(notif_id):
    return api_mark_notification_read(notif_id)


@api_bp.route('/notifications/read-all', methods=['POST'])
@api_login_required
def api_mark_all_read():
    """POST /api/notifications/read-all — Mark all notifications as read."""
    current_user.notifications.filter_by(is_read=False).update({'is_read': True})
    db.session.commit()
    return success(message='All notifications marked as read.')


# ============================================================
#  HIDDEN ADMIN API (mounted on ADMIN_API_PREFIX from .env)
# ============================================================

@admin_api_bp.route('/users', methods=['GET'])
@api_admin_required
def api_list_users():
    """GET <ADMIN_API_PREFIX>/users — Admin: list all users with filters."""
    role = request.args.get('role', '')
    search = request.args.get('q', '').strip()
    is_active = request.args.get('active', '')
    page = request.args.get('page', 1, type=int)

    query = User.query
    if role:
        query = query.filter_by(role=role)
    if search:
        query = query.filter(
            (User.full_name.ilike(f'%{search}%')) |
            (User.email.ilike(f'%{search}%'))
        )
    if is_active in ('true', 'false'):
        query = query.filter_by(is_active=(is_active == 'true'))

    paginated = query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )
    return success(data={
        'users': [user_to_dict(u, include_private=True) for u in paginated.items],
        'pagination': {
            'page': paginated.page,
            'total': paginated.total,
            'pages': paginated.pages
        }
    })


@admin_api_bp.route('/users/<int:user_id>', methods=['GET'])
@api_admin_required
def api_get_user(user_id):
    """GET <ADMIN_API_PREFIX>/users/:id — Admin: get specific user."""
    u = User.query.get_or_404(user_id)
    return success(data={'user': user_to_dict(u, include_private=True)})


@admin_api_bp.route('/users/<int:user_id>/toggle', methods=['POST'])
@api_admin_required
def api_toggle_user(user_id):
    """POST <ADMIN_API_PREFIX>/users/:id/toggle — Admin: activate or suspend a user."""
    u = User.query.get_or_404(user_id)
    if u.role == 'admin':
        return error('Cannot suspend admin accounts.', code=403)
    u.is_active = not u.is_active
    db.session.commit()
    action = 'activated' if u.is_active else 'suspended'
    return success(
        data={'user': user_to_dict(u)},
        message=f'User {action} successfully.'
    )


@admin_api_bp.route('/users/<int:user_id>', methods=['DELETE'])
@api_admin_required
def api_delete_user(user_id):
    """DELETE <ADMIN_API_PREFIX>/users/:id — Admin: permanently delete a user."""
    u = User.query.get_or_404(user_id)
    if u.role == 'admin':
        return error('Cannot delete admin accounts.', code=403)
    db.session.delete(u)
    db.session.commit()
    return success(message='User deleted successfully.')


# ============================================================
#  STATS / PLATFORM
# ============================================================

@api_bp.route('/stats', methods=['GET'])
def api_platform_stats():
    """GET /api/stats — Public platform statistics."""
    return success(data={
        'total_donations': FoodDonation.query.count(),
        'active_donations': FoodDonation.query.filter(
            FoodDonation.status.in_(['posted', 'accepted', 'picked_up'])
        ).count(),
        'completed_donations': FoodDonation.query.filter_by(status='completed').count(),
        'total_donors': User.query.filter_by(role='donor', is_active=True).count(),
        'total_ngos': User.query.filter_by(role='ngo', is_active=True).count(),
        'total_volunteers': User.query.filter_by(role='volunteer', is_active=True).count(),
        'total_users': User.query.filter_by(is_active=True).count(),
    })


# ——— Legacy alias ———
@api_bp.route('/stats/platform')
def platform_stats():
    return api_platform_stats()


@admin_api_bp.route('/stats/donations-by-month', methods=['GET'])
@api_admin_required
def api_donations_by_month():
    """GET /api/stats/donations-by-month — Admin: monthly donation counts."""
    from sqlalchemy import func, extract
    rows = db.session.query(
        extract('year', FoodDonation.created_at).label('year'),
        extract('month', FoodDonation.created_at).label('month'),
        func.count(FoodDonation.id).label('count')
    ).group_by('year', 'month').order_by('year', 'month').limit(12).all()

    months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']
    return success(data={
        'chart_data': [
            {'label': f"{months[int(r.month)-1]} {int(r.year)}", 'count': r.count}
            for r in rows
        ]
    })


@api_bp.route('/stats/category-distribution', methods=['GET'])
def api_category_stats():
    """GET /api/stats/category-distribution — Donation counts per category."""
    from sqlalchemy import func
    rows = db.session.query(
        FoodDonation.category,
        func.count(FoodDonation.id).label('count')
    ).group_by(FoodDonation.category).order_by(func.count(FoodDonation.id).desc()).all()

    return success(data={
        'categories': [{'category': r.category, 'count': r.count} for r in rows]
    })


# ============================================================
#  SEARCH
# ============================================================

@api_bp.route('/search', methods=['GET'])
def api_search():
    """
    GET /api/search?q=...&city=...&limit=10
    Quick search for public use (autocomplete etc.)
    """
    q = request.args.get('q', '').strip()
    city = request.args.get('city', '').strip()
    limit = min(request.args.get('limit', 10, type=int), 30)

    query = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    )
    if q:
        query = query.filter(FoodDonation.food_name.ilike(f'%{q}%'))
    if city:
        query = query.filter(FoodDonation.pickup_city.ilike(f'%{city}%'))

    results = query.limit(limit).all()
    return success(data={
        'results': [{
            'id': d.id,
            'food_name': d.food_name,
            'category': d.category,
            'city': d.pickup_city,
            'serves_people': d.serves_people,
            'deadline': d.collection_deadline.strftime('%d %b %Y %I:%M %p'),
        } for d in results],
        'count': len(results)
    })


# ——— Legacy alias ———
@api_bp.route('/donations/search')
def search_donations():
    return api_search()


# ============================================================
#  ADMIN BROADCAST
# ============================================================

@admin_api_bp.route('/broadcast', methods=['POST'])
@api_admin_required
def api_broadcast():
    """
    POST <ADMIN_API_PREFIX>/broadcast
    Body: { "title": "...", "message": "...", "target_role": "all|donor|ngo|volunteer" }
    """
    data = request.get_json(silent=True) or {}
    title = data.get('title', '').strip()
    message = data.get('message', '').strip()
    target_role = data.get('target_role', 'all')

    if not title or not message:
        return error('Title and message are required.', code=422)

    query = User.query.filter_by(is_active=True)
    if target_role != 'all':
        query = query.filter_by(role=target_role)

    users = query.all()
    count = 0
    for u in users:
        db.session.add(Notification(
            user_id=u.id,
            title=title,
            message=message,
            notification_type='system'
        ))
        count += 1

    db.session.commit()
    return success(
        data={'recipients': count},
        message=f'Broadcast sent to {count} users.'
    )


# ============================================================
#  HEALTH CHECK
# ============================================================

@api_bp.route('/health', methods=['GET'])
def api_health():
    """GET /api/health — API health check."""
    try:
        db.session.execute(db.text('SELECT 1'))
        db_status = 'connected'
    except Exception:
        db_status = 'error'

    return success(data={
        'status': 'ok',
        'database': db_status,
        'version': '1.0.0',
        'platform': 'FoodShare — Digital Food Donation Platform',
        'institution': 'Basaveshwar Engineering College, Bagalkote'
    })


# ============================================================
#  404 / 405 HANDLERS (for /api/* routes)
# ============================================================

@api_bp.app_errorhandler(404)
def not_found(e):
    admin_api_prefix = current_app.config.get('ADMIN_API_PREFIX', '')
    if request.path.startswith('/api/') or (admin_api_prefix and request.path.startswith(admin_api_prefix)):
        return error('Endpoint not found.', code=404)
    return (
        '<!doctype html><html><head><title>404 Not Found</title></head>'
        '<body style="font-family:sans-serif;text-align:center;padding:4rem">'
        '<h1>404 — Page Not Found</h1>'
        '<p>The requested page could not be found.</p>'
        '<a href="/">Return to Home</a></body></html>',
        404,
    )


@api_bp.app_errorhandler(405)
def method_not_allowed(e):
    admin_api_prefix = current_app.config.get('ADMIN_API_PREFIX', '')
    if request.path.startswith('/api/') or (admin_api_prefix and request.path.startswith(admin_api_prefix)):
        return error('Method not allowed.', code=405)
    return str(e), 405


@api_bp.app_errorhandler(429)
def ratelimit_exceeded(e):
    admin_api_prefix = current_app.config.get('ADMIN_API_PREFIX', '')
    if request.path.startswith('/api/') or (admin_api_prefix and request.path.startswith(admin_api_prefix)):
        return error('Too many requests. Please slow down and try again later.', code=429)
    return 'Too many requests. Please slow down and try again later.', 429
