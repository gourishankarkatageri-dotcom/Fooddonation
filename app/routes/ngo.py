from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_required, current_user, logout_user
from app.models import FoodDonation, DonationTracking, Notification, User
from app import db
from datetime import datetime
from functools import wraps

ngo_bp = Blueprint('ngo', __name__)


def ngo_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.path))
        if not current_user.is_active:
            logout_user()
            flash('Your account has been suspended.', 'danger')
            return redirect(url_for('auth.login'))
        if current_user.role != 'ngo':
            flash('Access denied. This area is for NGOs only.', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


@ngo_bp.route('/dashboard')
@login_required
@ngo_required
def dashboard():
    accepted = current_user.accepted_donations.filter_by(status='accepted').count()
    picked_up = current_user.accepted_donations.filter_by(status='picked_up').count()
    delivered = current_user.accepted_donations.filter_by(status='delivered').count()
    completed = current_user.accepted_donations.filter_by(status='completed').count()

    # Available donations
    available_count = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    ).count()

    recent_accepted = current_user.accepted_donations.order_by(
        FoodDonation.updated_at.desc()
    ).limit(5).all()

    return render_template('ngo/dashboard.html',
                           accepted=accepted,
                           picked_up=picked_up,
                           delivered=delivered,
                           completed=completed,
                           available_count=available_count,
                           recent_accepted=recent_accepted)


@ngo_bp.route('/browse')
@login_required
@ngo_required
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

    return render_template('ngo/browse.html',
                           donations=donations,
                           search=search, city=city,
                           category=category, food_type=food_type)


@ngo_bp.route('/donation/<int:donation_id>')
@login_required
@ngo_required
def donation_detail(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)
    tracking = donation.tracking_history.order_by(DonationTracking.timestamp.asc()).all()
    return render_template('ngo/donation_detail.html', donation=donation, tracking=tracking)


@ngo_bp.route('/accept/<int:donation_id>', methods=['POST'])
@login_required
@ngo_required
def accept_donation(donation_id):
    donation = FoodDonation.query.get_or_404(donation_id)

    if donation.status != 'posted':
        flash('This donation is no longer available.', 'warning')
        return redirect(url_for('ngo.browse'))

    if donation.collection_deadline < datetime.utcnow():
        donation.status = 'expired'
        db.session.commit()
        flash('This donation has expired.', 'warning')
        return redirect(url_for('ngo.browse'))

    donation.status = 'accepted'
    donation.accepted_by_id = current_user.id
    donation.accepted_at = datetime.utcnow()
    db.session.commit()

    tracking = DonationTracking(
        donation_id=donation.id,
        updated_by=current_user.id,
        status='accepted',
        notes=f'Donation accepted by {current_user.full_name} '
              f'({current_user.organisation_name or "NGO"}).'
    )
    db.session.add(tracking)

    # Notify donor
    notif = Notification(
        user_id=donation.donor_id,
        title='Your Donation Has Been Accepted!',
        message=f'Great news! "{donation.food_name}" has been accepted by '
                f'{current_user.organisation_name or current_user.full_name}. '
                f'They will pick it up from {donation.pickup_address} before '
                f'{donation.collection_deadline.strftime("%d %b %Y %I:%M %p")}.',
        notification_type='acceptance',
        related_donation_id=donation.id
    )
    db.session.add(notif)
    db.session.commit()

    flash(f'You have accepted "{donation.food_name}". The donor has been notified.', 'success')
    return redirect(url_for('ngo.my_collections'))


@ngo_bp.route('/my-collections')
@login_required
@ngo_required
def my_collections():
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')

    query = current_user.accepted_donations
    if status_filter:
        query = query.filter_by(status=status_filter)

    donations = query.order_by(
        FoodDonation.updated_at.desc()
    ).paginate(page=page, per_page=10, error_out=False)

    return render_template('ngo/my_collections.html', donations=donations, status_filter=status_filter)


@ngo_bp.route('/update-status/<int:donation_id>', methods=['POST'])
@login_required
@ngo_required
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
        return redirect(url_for('ngo.my_collections'))

    donation.status = new_status
    if new_status == 'picked_up':
        donation.picked_up_at = datetime.utcnow()
        notif_msg = f'Your donation "{donation.food_name}" has been picked up by {current_user.organisation_name or current_user.full_name}.'
        notif_type = 'pickup'
        notif_title = 'Donation Picked Up!'
    elif new_status == 'delivered':
        donation.delivered_at = datetime.utcnow()
        notif_msg = f'"{donation.food_name}" has been delivered to those in need!'
        notif_type = 'delivery'
        notif_title = 'Donation Delivered!'
    elif new_status == 'completed':
        donation.completed_at = datetime.utcnow()
        notif_msg = f'Your donation "{donation.food_name}" has been successfully distributed. Thank you for your generosity!'
        notif_type = 'completion'
        notif_title = 'Donation Completed! 🎉'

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

    flash(f'Status updated to "{new_status.replace("_", " ").title()}" successfully.', 'success')
    return redirect(url_for('ngo.my_collections'))
