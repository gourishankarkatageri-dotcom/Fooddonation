import re
from datetime import datetime
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app import db, limiter
from app.models import Notification, User
from app.security import (
    is_account_locked,
    is_safe_redirect_url,
    record_failed_login,
    reset_failed_logins,
    validate_password_strength,
)

auth_bp = Blueprint('auth', __name__)


def is_valid_email(email):
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


def is_valid_phone(phone):
    pattern = r'^[6-9]\d{9}$'
    return re.match(pattern, phone) is not None


@auth_bp.route('/login', methods=['GET', 'POST'])
@limiter.limit('5 per minute; 20 per hour', methods=['POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = bool(request.form.get('remember', False))

        if not email or not password:
            flash('Please fill in all fields.', 'danger')
            return render_template('auth/login.html')

        user = User.query.filter_by(email=email).first()

        if user and is_account_locked(user):
            db.session.commit()
            flash('Account temporarily locked due to too many failed attempts. Please try again later.', 'danger')
            return render_template('auth/login.html'), 429

        if user and user.check_password(password):
            if not user.is_active:
                flash('Your account has been suspended. Contact support.', 'danger')
                return render_template('auth/login.html'), 403

            reset_failed_logins(user, db.session)
            user.last_login_at = datetime.utcnow()
            db.session.commit()  # persist login timestamp and any transparent hash upgrade

            session.clear()
            session.permanent = True
            login_user(user, remember=remember)
            flash(f'Welcome back, {user.full_name}!', 'success')

            next_page = request.args.get('next', '')
            if next_page and is_safe_redirect_url(next_page):
                return redirect(next_page)
            return redirect(url_for('main.dashboard'))

        if user:
            locked = record_failed_login(user, db.session)
            if locked:
                flash('Too many failed login attempts. Your account has been temporarily locked.', 'danger')
                return render_template('auth/login.html'), 429

        flash('Invalid email or password. Please try again.', 'danger')
        return render_template('auth/login.html'), 401

    return render_template('auth/login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
@limiter.limit('5 per hour', methods=['POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        full_name = request.form.get('full_name', '').strip()
        email = request.form.get('email', '').strip().lower()
        phone = request.form.get('phone', '').strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')
        role = request.form.get('role', '').strip().lower()
        address = request.form.get('address', '').strip()
        city = request.form.get('city', '').strip()
        organisation_name = request.form.get('organisation_name', '').strip()

        errors = []

        if not full_name or len(full_name) < 3:
            errors.append('Full name must be at least 3 characters.')
        if not is_valid_email(email):
            errors.append('Please enter a valid email address.')
        if not is_valid_phone(phone):
            errors.append('Please enter a valid 10-digit Indian mobile number.')
        errors.extend(validate_password_strength(password))
        if password != confirm_password:
            errors.append('Passwords do not match.')
        # Never permit self-registration as 'admin'
        if role not in ('donor', 'ngo', 'volunteer'):
            errors.append('Please select a valid role.')
        if not city:
            errors.append('City is required.')
        if role == 'ngo' and not organisation_name:
            errors.append('Organisation name is required for NGO accounts.')

        if User.query.filter_by(email=email).first():
            errors.append('An account with this email already exists.')

        if errors:
            for error in errors:
                flash(error, 'danger')
            return render_template('auth/register.html', form_data=request.form), 400

        user = User(
            full_name=full_name,
            email=email,
            phone=phone,
            role=role,
            address=address,
            city=city,
            organisation_name=organisation_name if role == 'ngo' else None,
        )
        user.set_password(password)

        db.session.add(user)
        db.session.flush()

        welcome_notif = Notification(
            user_id=user.id,
            title='Welcome to FoodShare Platform!',
            message=(
                f'Hello {full_name}! Your account has been created successfully. '
                f'You are registered as a {"Food Donor" if role == "donor" else role.upper()}. '
                'Start making a difference today!'
            ),
            notification_type='system',
        )
        db.session.add(welcome_notif)
        db.session.commit()

        flash('Account created successfully! Please log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html', form_data={})


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    session.clear()
    flash('You have been logged out successfully.', 'info')
    return redirect(url_for('main.index'))


@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    if request.method == 'POST':
        current_user.full_name = request.form.get('full_name', current_user.full_name).strip()
        current_user.phone = request.form.get('phone', current_user.phone).strip()
        current_user.address = request.form.get('address', current_user.address).strip()
        current_user.city = request.form.get('city', current_user.city).strip()
        if current_user.role == 'ngo':
            current_user.organisation_name = request.form.get('organisation_name', '').strip()

        new_password = request.form.get('new_password', '')
        if new_password:
            current_password = request.form.get('current_password', '')
            if current_password and not current_user.check_password(current_password):
                flash('Current password is incorrect.', 'danger')
                return render_template('auth/profile.html'), 400
            pwd_errors = validate_password_strength(new_password)
            if pwd_errors:
                for err in pwd_errors:
                    flash(err, 'danger')
                return render_template('auth/profile.html'), 400
            current_user.set_password(new_password)

        db.session.commit()
        flash('Profile updated successfully!', 'success')
        return redirect(url_for('auth.profile'))

    return render_template('auth/profile.html')


@auth_bp.route('/notifications')
@login_required
def notifications():
    page = request.args.get('page', 1, type=int)
    notifs = current_user.notifications.order_by(
        Notification.created_at.desc()
    ).paginate(page=page, per_page=20, error_out=False)

    current_user.notifications.filter_by(is_read=False).update({'is_read': True})
    db.session.commit()

    return render_template('auth/notifications.html', notifications=notifs)
