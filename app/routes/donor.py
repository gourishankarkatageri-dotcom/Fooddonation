from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from flask_login import login_required, current_user, logout_user
from app.models import FoodDonation, DonationTracking, Notification, User
from app import db
from datetime import datetime
from functools import wraps
import os
import uuid
from werkzeug.utils import secure_filename

donor_bp = Blueprint('donor', __name__)


def donor_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.path))
        if not current_user.is_active:
            logout_user()
            flash('Your account has been suspended.', 'danger')
            return redirect(url_for('auth.login'))
        if current_user.role != 'donor':
            flash('Access denied. This area is for food donors only.', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


def allowed_file(filename):
    return '.' in filename and \
        filename.rsplit('.', 1)[1].lower() in current_app.config['ALLOWED_EXTENSIONS']


def save_food_image(file):
    if not file or not file.filename:
        return None
    if not allowed_file(file.filename):
        flash('Invalid image format. Use PNG, JPG, JPEG, GIF, or WEBP.', 'danger')
        return None
    if not file.mimetype.startswith('image/'):
        flash('The uploaded file is not a valid image.', 'danger')
        return None

    ext = secure_filename(file.filename).rsplit('.', 1)[1].lower()
    filename = f"{uuid.uuid4().hex}.{ext}"
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)
    return filename
    return None


def notify_ngos_volunteers(donation):
    """Notify all NGOs and volunteers about a new donation."""
    recipients = User.query.filter(
        User.role.in_(['ngo', 'volunteer']),
        User.is_active == True
    ).all()

    for recipient in recipients:
        notif = Notification(
            user_id=recipient.id,
            title='New Food Donation Available!',
            message=f'{donation.food_name} ({donation.quantity}) is available for pickup in {donation.pickup_city}. '
                    f'Can serve approximately {donation.serves_people} people. '
                    f'Deadline: {donation.collection_deadline.strftime("%d %b %Y %I:%M %p")}',
            notification_type='donation',
            related_donation_id=donation.id
        )
        db.session.add(notif)
    db.session.commit()


@donor_bp.route('/dashboard')
@login_required
@donor_required
def dashboard():
    total = current_user.donations.count()
    available = current_user.donations.filter_by(status='posted').count()
    accepted = current_user.donations.filter_by(status='accepted').count()
    completed = current_user.donations.filter_by(status='completed').count()
    picked_up = current_user.donations.filter_by(status='picked_up').count()
    delivered = current_user.donations.filter_by(status='delivered').count()

    recent = current_user.donations.order_by(
        FoodDonation.created_at.desc()
    ).limit(5).all()

    return render_template('donor/dashboard.html',
                           total=total,
                           available=available,
                           accepted=accepted,
                           completed=completed,
                           picked_up=picked_up,
                           delivered=delivered,
                           recent=recent)


@donor_bp.route('/add-donation', methods=['GET', 'POST'])
@login_required
@donor_required
def add_donation():
    if request.method == 'POST':
        food_name = request.form.get('food_name', '').strip()
        category = request.form.get('category', '')
        description = request.form.get('description', '').strip()
        quantity = request.form.get('quantity', '').strip()
        serves_people = request.form.get('serves_people', 0, type=int)
        food_type = request.form.get('food_type', '')
        preparation_datetime_str = request.form.get('preparation_datetime', '')
        storage_info = request.form.get('storage_info', '').strip()
        pickup_address = request.form.get('pickup_address', '').strip()
        pickup_city = request.form.get('pickup_city', '').strip()
        collection_deadline_str = request.form.get('collection_deadline', '')
        latitude = request.form.get('latitude', None, type=float)
        longitude = request.form.get('longitude', None, type=float)

        errors = []
        if not food_name:
            errors.append('Food name is required.')
        if not category:
            errors.append('Food category is required.')
        if not quantity:
            errors.append('Quantity is required.')
        if serves_people <= 0:
            errors.append('Number of people to serve must be positive.')
        if not food_type:
            errors.append('Food type is required.')
        if not pickup_address or not pickup_city:
            errors.append('Pickup address and city are required.')

        prep_dt = None
        deadline_dt = None
        try:
            prep_dt = datetime.strptime(preparation_datetime_str, '%Y-%m-%dT%H:%M')
        except:
            errors.append('Invalid preparation date/time.')

        try:
            deadline_dt = datetime.strptime(collection_deadline_str, '%Y-%m-%dT%H:%M')
            if deadline_dt <= datetime.utcnow():
                errors.append('Collection deadline must be in the future.')
        except:
            errors.append('Invalid collection deadline.')

        if errors:
            for e in errors:
                flash(e, 'danger')
            return render_template('donor/add_donation.html', form_data=request.form)

        image_filename = None
        if 'food_image' in request.files:
            image_filename = save_food_image(request.files['food_image'])

        donation = FoodDonation(
            donor_id=current_user.id,
            food_name=food_name,
            category=category,
            description=description,
            quantity=quantity,
            serves_people=serves_people,
            food_type=food_type,
            preparation_datetime=prep_dt,
            storage_info=storage_info,
            pickup_address=pickup_address,
            pickup_city=pickup_city,
            pickup_latitude=latitude,
            pickup_longitude=longitude,
            collection_deadline=deadline_dt,
            food_image=image_filename,
            status='posted'
        )
        db.session.add(donation)
        db.session.commit()

        # Add tracking entry
        tracking = DonationTracking(
            donation_id=donation.id,
            updated_by=current_user.id,
            status='posted',
            notes='Donation listed by donor.'
        )
        db.session.add(tracking)
        db.session.commit()

        # Notify NGOs and volunteers
        notify_ngos_volunteers(donation)

        flash(f'"{food_name}" has been listed successfully! NGOs and volunteers have been notified.', 'success')
        return redirect(url_for('donor.my_donations'))

    return render_template('donor/add_donation.html', form_data={})


@donor_bp.route('/my-donations')
@login_required
@donor_required
def my_donations():
    page = request.args.get('page', 1, type=int)
    status_filter = request.args.get('status', '')

    query = current_user.donations
    if status_filter:
        query = query.filter_by(status=status_filter)

    donations = query.order_by(
        FoodDonation.created_at.desc()
    ).paginate(page=page, per_page=10, error_out=False)

    return render_template('donor/my_donations.html', donations=donations, status_filter=status_filter)


@donor_bp.route('/donation/<int:donation_id>')
@login_required
@donor_required
def donation_detail(donation_id):
    donation = FoodDonation.query.filter_by(
        id=donation_id, donor_id=current_user.id
    ).first_or_404()
    tracking = donation.tracking_history.order_by(DonationTracking.timestamp.asc()).all()
    return render_template('donor/donation_detail.html', donation=donation, tracking=tracking)


@donor_bp.route('/edit-donation/<int:donation_id>', methods=['GET', 'POST'])
@login_required
@donor_required
def edit_donation(donation_id):
    donation = FoodDonation.query.filter_by(
        id=donation_id, donor_id=current_user.id
    ).first_or_404()

    if donation.status != 'posted':
        flash('Only pending donations can be edited.', 'warning')
        return redirect(url_for('donor.my_donations'))

    if request.method == 'POST':
        donation.food_name = request.form.get('food_name', donation.food_name).strip()
        donation.category = request.form.get('category', donation.category)
        donation.description = request.form.get('description', '').strip()
        donation.quantity = request.form.get('quantity', donation.quantity).strip()
        donation.serves_people = request.form.get('serves_people', donation.serves_people, type=int)
        donation.food_type = request.form.get('food_type', donation.food_type)
        donation.storage_info = request.form.get('storage_info', '').strip()
        donation.pickup_address = request.form.get('pickup_address', '').strip()
        donation.pickup_city = request.form.get('pickup_city', '').strip()

        try:
            prep_str = request.form.get('preparation_datetime', '')
            donation.preparation_datetime = datetime.strptime(prep_str, '%Y-%m-%dT%H:%M')
        except:
            pass

        try:
            deadline_str = request.form.get('collection_deadline', '')
            donation.collection_deadline = datetime.strptime(deadline_str, '%Y-%m-%dT%H:%M')
        except:
            pass

        lat = request.form.get('latitude', None, type=float)
        lon = request.form.get('longitude', None, type=float)
        if lat:
            donation.pickup_latitude = lat
        if lon:
            donation.pickup_longitude = lon

        if 'food_image' in request.files and request.files['food_image'].filename:
            new_image = save_food_image(request.files['food_image'])
            if new_image:
                donation.food_image = new_image

        db.session.commit()
        flash('Donation updated successfully!', 'success')
        return redirect(url_for('donor.my_donations'))

    return render_template('donor/edit_donation.html', donation=donation)


@donor_bp.route('/delete-donation/<int:donation_id>', methods=['POST'])
@login_required
@donor_required
def delete_donation(donation_id):
    donation = FoodDonation.query.filter_by(
        id=donation_id, donor_id=current_user.id
    ).first_or_404()

    if donation.status not in ['posted', 'expired']:
        flash('Only pending or expired donations can be deleted.', 'warning')
        return redirect(url_for('donor.my_donations'))

    db.session.delete(donation)
    db.session.commit()
    flash('Donation removed successfully.', 'success')
    return redirect(url_for('donor.my_donations'))
