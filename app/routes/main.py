from flask import Blueprint, render_template, redirect, url_for, request
from flask_login import login_required, current_user
from app.models import FoodDonation, User
from app import db
from datetime import datetime

main_bp = Blueprint('main', __name__)


@main_bp.route('/')
def index():
    # Get statistics for homepage
    total_donations = FoodDonation.query.count()
    completed_donations = FoodDonation.query.filter_by(status='completed').count()
    total_donors = User.query.filter_by(role='donor').count()
    total_ngos = User.query.filter_by(role='ngo').count()
    total_volunteers = User.query.filter_by(role='volunteer').count()

    # Recent available donations
    recent_donations = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    ).order_by(FoodDonation.created_at.desc()).limit(6).all()

    stats = {
        'total_donations': total_donations,
        'completed_donations': completed_donations,
        'total_donors': total_donors,
        'total_ngos': total_ngos,
        'total_volunteers': total_volunteers,
        'people_served': completed_donations * 15  # Estimated average
    }

    return render_template('main/index.html',
                           stats=stats,
                           recent_donations=recent_donations)


@main_bp.route('/about')
def about():
    return render_template('main/about.html')


@main_bp.route('/contact')
def contact():
    return render_template('main/contact.html')


@main_bp.route('/listings')
def listings():
    page = request.args.get('page', 1, type=int)
    category = request.args.get('category', '')
    city = request.args.get('city', '')
    food_type = request.args.get('food_type', '')
    search = request.args.get('q', '').strip()
    sort = request.args.get('sort', 'newest')

    query = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow()
    )

    if category:
        query = query.filter(FoodDonation.category == category)
    if city:
        query = query.filter(FoodDonation.pickup_city.ilike(f'%{city}%'))
    if food_type:
        query = query.filter(FoodDonation.food_type == food_type)
    if search:
        query = query.filter(FoodDonation.food_name.ilike(f'%{search}%'))

    ordering = {
        'deadline': FoodDonation.collection_deadline.asc(),
        'newest': FoodDonation.created_at.desc(),
        'serves': FoodDonation.serves_people.desc(),
    }

    donations = query.order_by(ordering.get(sort, ordering['newest'])).paginate(
        page=page, per_page=12, error_out=False
    )

    return render_template('main/listings.html',
                           donations=donations,
                           category=category,
                           city=city,
                           food_type=food_type,
                           search=search,
                           sort=sort,
                           now=datetime.utcnow())


@main_bp.route('/donations/<int:donation_id>')
def donation_detail(donation_id):
    donation = FoodDonation.query.filter(
        FoodDonation.id == donation_id,
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow(),
    ).first_or_404()
    return render_template('main/donation_detail.html', donation=donation)


@main_bp.route('/map')
def map_view():
    donations = FoodDonation.query.filter(
        FoodDonation.status == 'posted',
        FoodDonation.collection_deadline > datetime.utcnow(),
        FoodDonation.pickup_latitude.isnot(None)
    ).all()
    return render_template('main/map.html', donations=donations)


@main_bp.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'admin':
        return redirect(url_for('admin.dashboard'))
    elif current_user.role == 'donor':
        return redirect(url_for('donor.dashboard'))
    elif current_user.role == 'ngo':
        return redirect(url_for('ngo.dashboard'))
    elif current_user.role == 'volunteer':
        return redirect(url_for('volunteer.dashboard'))
    return redirect(url_for('main.index'))
