from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user, logout_user
from app.models import FoodDonation, DonationTracking, Notification, User
from app import db
from datetime import datetime
from functools import wraps

volunteer_bp = Blueprint('volunteer', __name__)


def volunteer_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.path))
        if not current_user.is_active:
            logout_user()
            flash('Your account has been suspended.', 'danger')
            return redirect(url_for('auth.login'))
        if current_user.role != 'volunteer':
            flash('Access denied. This area is for volunteers only.', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


@volunteer_bp.route('/dashboard')
@login_required
@volunteer_required
def dashboard():
    accepted = current_user.accepted_donations.filter_by(status='accepted').count()
    picked_up = current_user.accepted_donations.filter_by(status='picked_up').count()
    delivered = current_user.accepted_donations.filter_by(status='delivered').count()
    completed = current_user.accepted_donations.filter_by(status='completed').count()

    available_count = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    ).count()

    recent_accepted = current_user.accepted_donations.order_by(
        FoodDonation.updated_at.desc()
    ).limit(5).all()

    completed_list = current_user.accepted_donations.filter_by(status='completed').all()
    meals_delivered = sum((d.serves_people or 0) for d in completed_list)

    stats = {
        'total_accepted': current_user.accepted_donations.count(),
        'in_progress': accepted + picked_up + delivered,
        'completed': completed,
        'meals_delivered': meals_delivered,
        'recent_pickups': recent_accepted,
        'available_count': available_count,
    }

    return render_template('volunteer/dashboard.html',
                           stats=stats,
                           accepted=accepted,
                           picked_up=picked_up,
                           delivered=delivered,
                           completed=completed,
                           available_count=available_count,
                           recent_accepted=recent_accepted)


@volunteer_bp.route('/browse')
@login_required
@volunteer_required
def browse():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '')
    city = request.args.get('city', '')
    category = request.args.get('category', '')
    food_type = request.args.get('food_type', '')

    query = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    )

    if search:
        query = query.filter(FoodDonation.food_name.ilike(f'%{search}%'))
    if city:
        query = query.filter(FoodDonation.pickup_city.ilike(f'%{city}%'))
    if category:
        query = query.filter(FoodDonation.category == category)
    if food_type:
        query = query.filter(FoodDonation.food_type == food_type)

    donations = query.order_by(FoodDonation.created_at.desc()).paginate(
        page=page, per_page=12, error_out=False
    )

    return render_template('volunteer/browse.html',
                           donations=donations,
                           search=search, city=city,
                           category=category, food_type=food_type)


@volunteer_bp.route('/donation/<int:donation_id>')
@login_required
@volunteer_required
def donation_detail(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)
    tracking = donation.tracking_history.order_by(DonationTracking.timestamp.asc()).all()
    return render_template('volunteer/donation_detail.html', donation=donation, tracking=tracking)


@volunteer_bp.route('/accept/<int:donation_id>', methods=['POST'])
@login_required
@volunteer_required
def accept_donation(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.status != 'posted':
        flash('This donation is no longer available.', 'warning')
        return redirect(url_for('volunteer.browse'))

    if donation.collection_deadline < datetime.utcnow():
        donation.status = 'expired'
        db.session.commit()
        flash('This donation has expired.', 'warning')
        return redirect(url_for('volunteer.browse'))

    donation.status = 'accepted'
    donation.accepted_by_id = current_user.id
    donation.accepted_at = datetime.utcnow()
    db.session.commit()

    tracking = DonationTracking(
        donation_id=donation.id,
        updated_by=current_user.id,
        status='accepted',
        notes=f'Donation accepted by volunteer {current_user.full_name}.'
    )
    db.session.add(tracking)

    notif = Notification(
        user_id=donation.donor_id,
        title='Your Donation Has Been Accepted!',
        message=f'Volunteer {current_user.full_name} has accepted "{donation.food_name}" '
                f'and will pick it up from {donation.pickup_address}.',
        notification_type='acceptance',
        related_donation_id=donation.id
    )
    db.session.add(notif)
    db.session.commit()

    flash(f'You have accepted "{donation.food_name}". The donor has been notified.', 'success')
    return redirect(url_for('volunteer.my_pickups'))


@volunteer_bp.route('/my-pickups')
@login_required
@volunteer_required
def my_pickups():
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')

    query = current_user.accepted_donations
    if status_filter:
        query = query.filter_by(status=status_filter)

    donations = query.order_by(
        FoodDonation.updated_at.desc()
    ).paginate(page=page, per_page=10, error_out=False)

    return render_template('volunteer/my_pickups.html', donations=donations, status_filter=status_filter)


@volunteer_bp.route('/update-status/<int:donation_id>', methods=['POST'])
@login_required
@volunteer_required
def update_status(donation_id):
    donation = FoodDonation.query.filter_by(
        id=donation_id, accepted_by_id=current_user.id
    ).first_or_404()

    new_status = request.form.get('new_status', '')
    notes = request.form.get('notes', '').strip()

    valid_transitions = {
        'accepted': 'picked_up',
        'picked_up': 'delivered',
        'delivered': 'completed'
    }

    if new_status != valid_transitions.get(donation.status):
        flash('Invalid status transition.', 'danger')
        return redirect(url_for('volunteer.my_pickups'))

    donation.status = new_status
    if new_status == 'picked_up':
        donation.picked_up_at = datetime.utcnow()
        notif_title = 'Donation Picked Up!'
        notif_msg = f'Volunteer {current_user.full_name} has picked up "{donation.food_name}".'
        notif_type = 'pickup'
    elif new_status == 'delivered':
        donation.delivered_at = datetime.utcnow()
        notif_title = 'Donation Delivered!'
        notif_msg = f'"{donation.food_name}" has been delivered to those in need!'
        notif_type = 'delivery'
    elif new_status == 'completed':
        donation.completed_at = datetime.utcnow()
        notif_title = 'Donation Completed! 🎉'
        notif_msg = f'Your donation "{donation.food_name}" has been successfully distributed. Thank you!'
        notif_type = 'completion'

    db.session.commit()

    tracking = DonationTracking(
        donation_id=donation.id,
        updated_by=current_user.id,
        status=new_status,
        notes=notes or f'Status updated to {new_status.replace("_", " ").title()}.'
    )
    db.session.add(tracking)

    notif = Notification(
        user_id=donation.donor_id,
        title=notif_title,
        message=notif_msg,
        notification_type=notif_type,
        related_donation_id=donation.id
    )
    db.session.add(notif)
    db.session.commit()

    flash(f'Status updated to "{new_status.replace("_", " ").title()}"!', 'success')
    return redirect(url_for('volunteer.my_pickups'))
