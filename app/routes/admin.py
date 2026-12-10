from datetime import datetime, timedelta
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import extract, func, or_
from sqlalchemy.orm import aliased
from math import isfinite

from app import db
from app.models import DonationTracking, FoodDonation, Notification, User
from app.security import admin_required
from app.routes.donor import save_food_image

admin_bp = Blueprint('admin', __name__)

DONATION_CATEGORIES = (
    'cooked_meal', 'raw_ingredients', 'bakery', 'fruits_vegetables',
    'dairy', 'packaged_food', 'beverages', 'snacks', 'other',
)
FOOD_TYPES = ('vegetarian', 'non_vegetarian', 'vegan')
DONATION_STATUSES = (
    'posted', 'accepted', 'picked_up', 'delivered', 'completed', 'expired', 'cancelled',
)


@admin_bp.before_request
def enforce_hidden_admin_access():
    """
    Fail closed with 404 for every route in admin_bp unless caller is an active admin.
    Prevents endpoint discovery via 302 login redirects or 403 responses.
    """
    if (
        not current_user.is_authenticated
        or not current_user.is_active
        or current_user.role != 'admin'
    ):
        abort(404)


@admin_bp.route('/dashboard')
@admin_required
def dashboard():
    total_users = User.query.filter(User.role != 'admin').count()
    total_donors = User.query.filter_by(role='donor').count()
    total_ngos = User.query.filter_by(role='ngo').count()
    total_volunteers = User.query.filter_by(role='volunteer').count()

    total_donations = FoodDonation.query.count()
    active_donations = FoodDonation.query.filter(
        FoodDonation.status.in_(['posted', 'accepted', 'picked_up', 'delivered'])
    ).count()
    completed_donations = FoodDonation.query.filter_by(status='completed').count()
    expired_donations = FoodDonation.query.filter_by(status='expired').count()

    recent_donations = FoodDonation.query.order_by(
        FoodDonation.created_at.desc()
    ).limit(10).all()
    recent_users = User.query.filter(
        User.role != 'admin'
    ).order_by(User.created_at.desc()).limit(5).all()

    six_months_ago = datetime.utcnow() - timedelta(days=180)
    monthly_rows = db.session.query(
        extract('year', FoodDonation.created_at).label('year'),
        extract('month', FoodDonation.created_at).label('month'),
        func.count(FoodDonation.id).label('count')
    ).filter(
        FoodDonation.created_at >= six_months_ago
    ).group_by('year', 'month').order_by('year', 'month').all()
    monthly_data = [[int(r.year), int(r.month), int(r.count)] for r in monthly_rows]

    category_rows = db.session.query(
        FoodDonation.category,
        func.count(FoodDonation.id).label('count')
    ).group_by(FoodDonation.category).all()
    category_data = [[r[0], int(r[1])] for r in category_rows]

    status_rows = db.session.query(
        FoodDonation.status,
        func.count(FoodDonation.id).label('count')
    ).group_by(FoodDonation.status).all()
    status_data = [[r[0], int(r[1])] for r in status_rows]

    return render_template('admin/dashboard.html',
                           total_users=total_users,
                           total_donors=total_donors,
                           total_ngos=total_ngos,
                           total_volunteers=total_volunteers,
                           total_donations=total_donations,
                           active_donations=active_donations,
                           completed_donations=completed_donations,
                           expired_donations=expired_donations,
                           recent_donations=recent_donations,
                           recent_users=recent_users,
                           monthly_data=monthly_data,
                           category_data=category_data,
                           status_data=status_data)


@admin_bp.route('/users')
@admin_required
def manage_users():
    page = request.args.get('page', 1, type=int)
    role_filter = request.args.get('role', '')
    search = request.args.get('search', '').strip()
    status_filter = request.args.get('status', '')

    query = User.query

    if role_filter:
        query = query.filter_by(role=role_filter)
    if search:
        query = query.filter(
            or_(
                User.full_name.ilike(f'%{search}%'),
                User.email.ilike(f'%{search}%'),
                User.phone.ilike(f'%{search}%'),
                User.address.ilike(f'%{search}%'),
                User.city.ilike(f'%{search}%'),
                User.organisation_name.ilike(f'%{search}%'),
            )
        )
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'suspended':
        query = query.filter_by(is_active=False)

    users = query.order_by(User.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )

    return render_template('admin/users.html', users=users,
                           role_filter=role_filter, search=search, status_filter=status_filter)


@admin_bp.route('/verify-user/<int:user_id>', methods=['POST'])
@admin_required
def toggle_verify_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.role == 'admin':
        flash('Cannot modify admin accounts.', 'danger')
        return redirect(url_for('admin.manage_users'))

    user.is_verified = not user.is_verified
    db.session.commit()

    state = 'verified' if user.is_verified else 'unverified'
    db.session.add(Notification(
        user_id=user.id,
        title='Account Verification Update',
        message=f'Your account has been marked as {state} by the platform manager.',
        notification_type='system',
    ))
    db.session.commit()

    flash(f'{user.full_name} is now {state}.', 'success')
    return redirect(url_for('admin.manage_users'))


@admin_bp.route('/toggle-user/<int:user_id>', methods=['POST'])
@admin_required
def toggle_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.role == 'admin':
        flash('Cannot modify admin accounts.', 'danger')
        return redirect(url_for('admin.manage_users'))

    user.is_active = not user.is_active
    db.session.commit()

    action = 'activated' if user.is_active else 'suspended'
    flash(f'Account for {user.full_name} has been {action}.', 'success')

    notif = Notification(
        user_id=user.id,
        title='Account Status Update',
        message=f'Your account has been {action} by an administrator.',
        notification_type='system'
    )
    db.session.add(notif)
    db.session.commit()

    return redirect(url_for('admin.manage_users'))


@admin_bp.route('/delete-user/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.role == 'admin':
        flash('Cannot delete admin accounts.', 'danger')
        return redirect(url_for('admin.manage_users'))

    db.session.delete(user)
    db.session.commit()
    flash(f'User {user.full_name} has been deleted.', 'success')
    return redirect(url_for('admin.manage_users'))


@admin_bp.route('/donations')
@admin_required
def manage_donations():
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')
    search = request.args.get('search', '').strip()
    city_filter = request.args.get('city', '').strip()
    collector_role = request.args.get('collector_role', '').strip()

    donor_alias = aliased(User)
    acceptor_alias = aliased(User)

    query = (
        FoodDonation.query
        .outerjoin(donor_alias, FoodDonation.donor_id == donor_alias.id)
        .outerjoin(acceptor_alias, FoodDonation.accepted_by_id == acceptor_alias.id)
    )

    if status_filter:
        query = query.filter(FoodDonation.status == status_filter)
    if search:
        query = query.filter(
            or_(
                FoodDonation.food_name.ilike(f'%{search}%'),
                donor_alias.full_name.ilike(f'%{search}%'),
                acceptor_alias.full_name.ilike(f'%{search}%'),
                acceptor_alias.organisation_name.ilike(f'%{search}%'),
            )
        )
    if city_filter:
        query = query.filter(FoodDonation.pickup_city.ilike(f'%{city_filter}%'))
    if collector_role == 'unassigned':
        query = query.filter(FoodDonation.accepted_by_id.is_(None))
    elif collector_role in ('ngo', 'volunteer'):
        query = query.filter(acceptor_alias.role == collector_role)

    donations = query.order_by(FoodDonation.created_at.desc()).paginate(
        page=page, per_page=20, error_out=False
    )

    return render_template('admin/donations.html', donations=donations,
                           status_filter=status_filter, search=search,
                           city_filter=city_filter, collector_role=collector_role)


def _read_donation_form():
    values = {
        'food_name': request.form.get('food_name', '').strip(),
        'category': request.form.get('category', ''),
        'description': request.form.get('description', '').strip(),
        'quantity': request.form.get('quantity', '').strip(),
        'serves_people': request.form.get('serves_people', type=int),
        'food_type': request.form.get('food_type', ''),
        'preparation_datetime': None,
        'storage_info': request.form.get('storage_info', '').strip(),
        'collection_deadline': None,
        'pickup_address': request.form.get('pickup_address', '').strip(),
        'pickup_city': request.form.get('pickup_city', '').strip(),
        'pickup_latitude': None,
        'pickup_longitude': None,
        'status': request.form.get('status', 'posted'),
        'donor_id': request.form.get('donor_id', type=int),
    }
    errors = []
    if not values['food_name']:
        errors.append('Food name is required.')
    if values['category'] not in DONATION_CATEGORIES:
        errors.append('Choose a valid food category.')
    if not values['quantity']:
        errors.append('Quantity is required.')
    if not values['serves_people'] or values['serves_people'] < 1:
        errors.append('Servings must be a positive whole number.')
    if values['food_type'] not in FOOD_TYPES:
        errors.append('Choose a valid food type.')
    if not values['pickup_address'] or not values['pickup_city']:
        errors.append('Pickup address and city are required.')
    if values['status'] not in DONATION_STATUSES:
        errors.append('Choose a valid donation status.')
    if not User.query.filter_by(id=values['donor_id'], role='donor').first():
        errors.append('Choose a valid donor account.')

    for field in ('preparation_datetime', 'collection_deadline'):
        raw_value = request.form.get(field, '')
        try:
            values[field] = datetime.fromisoformat(raw_value)
        except ValueError:
            errors.append(f'Enter a valid {field.replace("_", " ")}.')

    for field in ('pickup_latitude', 'pickup_longitude'):
        raw_value = request.form.get(field, '').strip()
        if raw_value:
            try:
                values[field] = float(raw_value)
            except ValueError:
                errors.append(f'Enter a valid {field.replace("_", " ")}.')

    latitude = values['pickup_latitude']
    longitude = values['pickup_longitude']
    if (latitude is None) != (longitude is None):
        errors.append('Enter both coordinates or leave both empty.')
    if latitude is not None and (not isfinite(latitude) or not -90 <= latitude <= 90):
        errors.append('Latitude must be between -90 and 90.')
    if longitude is not None and (not isfinite(longitude) or not -180 <= longitude <= 180):
        errors.append('Longitude must be between -180 and 180.')

    return values, errors


def _donation_form_context(donation=None):
    donors = User.query.filter_by(role='donor').order_by(User.full_name.asc()).all()
    return {
        'donation': donation,
        'donors': donors,
        'categories': DONATION_CATEGORIES,
        'food_types': FOOD_TYPES,
        'statuses': DONATION_STATUSES,
        'form_data': request.form if request.method == 'POST' else {},
    }


@admin_bp.route('/donations/new', methods=['GET', 'POST'])
@admin_required
def create_donation():
    if request.method == 'POST':
        values, errors = _read_donation_form()
        if errors:
            for message in errors:
                flash(message, 'danger')
            return render_template('admin/donation_form.html', **_donation_form_context())

        image_file = request.files.get('food_image')
        image = save_food_image(image_file)
        if image_file and image_file.filename and not image:
            return render_template('admin/donation_form.html', **_donation_form_context())
        donation = FoodDonation(**values, food_image=image)
        db.session.add(donation)
        db.session.flush()
        db.session.add(DonationTracking(
            donation_id=donation.id,
            updated_by=current_user.id,
            status=donation.status,
            notes='Donation created by platform administrator.',
        ))
        db.session.commit()
        flash(f'"{donation.food_name}" was added.', 'success')
        return redirect(url_for('admin.donation_detail', donation_id=donation.id))

    return render_template('admin/donation_form.html', **_donation_form_context())


@admin_bp.route('/donation/<int:donation_id>/edit', methods=['GET', 'POST'])
@admin_required
def edit_donation(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)
    if request.method == 'POST':
        values, errors = _read_donation_form()
        if errors:
            for message in errors:
                flash(message, 'danger')
            return render_template(
                'admin/donation_form.html',
                **_donation_form_context(donation),
            )

        previous_status = donation.status
        for field, value in values.items():
            setattr(donation, field, value)
        image_file = request.files.get('food_image')
        image = save_food_image(image_file)
        if image_file and image_file.filename and not image:
            return render_template(
                'admin/donation_form.html',
                **_donation_form_context(donation),
            )
        if image:
            donation.food_image = image
        donation.updated_at = datetime.utcnow()
        if donation.status != previous_status:
            db.session.add(DonationTracking(
                donation_id=donation.id,
                updated_by=current_user.id,
                status=donation.status,
                notes=f'Status changed to {donation.status_display} by platform administrator.',
            ))
        db.session.commit()
        flash(f'"{donation.food_name}" was updated.', 'success')
        return redirect(url_for('admin.donation_detail', donation_id=donation.id))

    return render_template('admin/donation_form.html', **_donation_form_context(donation))


@admin_bp.route('/donation/<int:donation_id>')
@admin_required
def donation_detail(donation_id):
    """Full Website Manager view of Who Got Who: Donor -> Food -> NGO/Volunteer + timeline."""
    donation = FoodDonation.query.get_or_404(donation_id)
    tracking = donation.tracking_history.order_by(DonationTracking.timestamp.asc()).all()
    collectors = User.query.filter(
        User.role.in_(['ngo', 'volunteer']),
        User.is_active == True,
    ).order_by(User.role, User.full_name).all()

    return render_template(
        'admin/donation_detail.html',
        donation=donation,
        tracking=tracking,
        collectors=collectors,
    )


@admin_bp.route('/donation/<int:donation_id>/assign', methods=['POST'])
@admin_required
def assign_collector(donation_id):
    """Assign or reassign a donation to an active NGO or volunteer (or unassign back to posted)."""
    donation = FoodDonation.query.get_or_404(donation_id)
    collector_id = request.form.get('collector_id', type=int)

    if not collector_id:
        donation.accepted_by_id = None
        donation.status = 'posted'
        donation.accepted_at = None
        donation.updated_at = datetime.utcnow()
        db.session.add(DonationTracking(
            donation_id=donation.id,
            updated_by=current_user.id,
            status='posted',
            notes='Collector unassigned by platform manager; returned to available pool.',
        ))
        db.session.commit()
        flash('Collector unassigned. Donation is now back in the posted pool.', 'info')
        return redirect(url_for('admin.donation_detail', donation_id=donation.id))

    collector = User.query.filter(
        User.id == collector_id,
        User.role.in_(['ngo', 'volunteer']),
        User.is_active == True,
    ).first()
    if not collector:
        flash('Selected NGO or volunteer is invalid or inactive.', 'danger')
        return redirect(url_for('admin.donation_detail', donation_id=donation.id))

    donation.accepted_by_id = collector.id
    if donation.status == 'posted':
        donation.status = 'accepted'
        donation.accepted_at = datetime.utcnow()
    donation.updated_at = datetime.utcnow()

    collector_label = collector.organisation_name or collector.full_name
    db.session.add(DonationTracking(
        donation_id=donation.id,
        updated_by=current_user.id,
        status=donation.status,
        notes=f'Assigned by platform manager to {collector_label} ({collector.role.upper()}).',
    ))
    db.session.add(Notification(
        user_id=collector.id,
        title='Donation Assigned to You',
        message=f'Platform manager assigned "{donation.food_name}" in {donation.pickup_city} to you.',
        notification_type='acceptance',
        related_donation_id=donation.id,
    ))
    db.session.add(Notification(
        user_id=donation.donor_id,
        title='Collector Assigned to Your Donation',
        message=f'{collector_label} ({collector.role.upper()}) has been assigned to collect "{donation.food_name}".',
        notification_type='acceptance',
        related_donation_id=donation.id,
    ))
    db.session.commit()

    flash(f'Assigned "{donation.food_name}" to {collector_label} ({collector.role.upper()}).', 'success')
    return redirect(url_for('admin.donation_detail', donation_id=donation.id))


@admin_bp.route('/donation/<int:donation_id>/status', methods=['POST'])
@admin_required
def update_donation_status(donation_id):
    """Allow website manager to update lifecycle status cleanly with audit trail."""
    donation = FoodDonation.query.get_or_404(donation_id)
    new_status = request.form.get('status', '').strip()
    notes = request.form.get('notes', '').strip()

    allowed = ('posted', 'accepted', 'picked_up', 'delivered', 'completed', 'expired', 'cancelled')
    if new_status not in allowed:
        flash('Invalid status selected.', 'danger')
        return redirect(url_for('admin.donation_detail', donation_id=donation.id))

    now = datetime.utcnow()
    donation.status = new_status
    donation.updated_at = now
    if new_status == 'picked_up' and not donation.picked_up_at:
        donation.picked_up_at = now
    elif new_status == 'delivered' and not donation.delivered_at:
        donation.delivered_at = now
    elif new_status == 'completed' and not donation.completed_at:
        donation.completed_at = now

    db.session.add(DonationTracking(
        donation_id=donation.id,
        updated_by=current_user.id,
        status=new_status,
        notes=notes or f'Status updated to {new_status.replace("_", " ").title()} by platform manager.',
    ))
    db.session.commit()

    flash(f'Donation status updated to {donation.status_display}.', 'success')
    return redirect(url_for('admin.donation_detail', donation_id=donation.id))


@admin_bp.route('/delete-donation/<int:donation_id>', methods=['POST'])
@admin_required
def delete_donation(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)
    donor_id = donation.donor_id
    food_name = donation.food_name
    db.session.delete(donation)
    db.session.commit()

    notif = Notification(
        user_id=donor_id,
        title='Donation Removed',
        message=f'Your donation "{food_name}" has been removed by an administrator.',
        notification_type='alert'
    )
    db.session.add(notif)
    db.session.commit()

    flash(f'Donation "{food_name}" has been removed.', 'success')
    return redirect(url_for('admin.manage_donations'))


@admin_bp.route('/broadcast-notification', methods=['POST'])
@admin_required
def broadcast_notification():
    title = request.form.get('title', '').strip()
    message = request.form.get('message', '').strip()
    target_role = request.form.get('target_role', 'all')

    if not title or not message:
        flash('Title and message are required.', 'danger')
        return redirect(url_for('admin.dashboard'))

    query = User.query
    if target_role != 'all':
        query = query.filter_by(role=target_role)

    users = query.filter_by(is_active=True).all()
    count = 0
    for user in users:
        notif = Notification(
            user_id=user.id,
            title=title,
            message=message,
            notification_type='system'
        )
        db.session.add(notif)
        count += 1

    db.session.commit()
    flash(f'Notification sent to {count} users.', 'success')
    return redirect(url_for('admin.dashboard'))
