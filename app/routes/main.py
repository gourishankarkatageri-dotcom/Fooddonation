from flask import Blueprint, render_template, redirect, url_for
from flask_login import login_required, current_user
from app.models import FoodDonation, User
from app import db
from datetime import datetime
from sqlalchemy import func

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
    page = 1
    from flask import request
    page = request.args.get('page', 1, type=int)
    category = request.args.get('category', '')
    city = request.args.get('city', '')
    food_type = request.args.get('food_type', '')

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

    donations = query.order_by(FoodDonation.created_at.desc()).paginate(
        page=page, per_page=12, error_out=False
    )

    return render_template('main/listings.html',
                           donations=donations,
                           category=category,
                           city=city,
                           food_type=food_type,
                           now=datetime.utcnow())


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
