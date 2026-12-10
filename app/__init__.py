import os
from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect, CSRFError
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from config import config

db = SQLAlchemy()
login_manager = LoginManager()
migrate = Migrate()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)

login_manager.login_view = 'auth.login'
login_manager.login_message = 'Please log in to access this page.'
login_manager.login_message_category = 'warning'
login_manager.session_protection = 'strong'


def create_app(config_name='default'):
    app = Flask(__name__)
    cfg_cls = config[config_name]
    if hasattr(cfg_cls, 'validate'):
        cfg_cls.validate()
    app.config.from_object(cfg_cls)

    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    # Ensure upload and instance directories exist
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.instance_path, exist_ok=True)

    # Zero-config local SQLite bootstrap when running without a paid/external DB server
    db_uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if db_uri.startswith('sqlite:///') and not app.config.get('TESTING'):
        with app.app_context():
            from app.models import User  # noqa: F401
            db.create_all()
            columns = {column['name'] for column in db.inspect(db.engine).get_columns('users')}
            if 'last_login_at' not in columns:
                db.session.execute(db.text('ALTER TABLE users ADD COLUMN last_login_at DATETIME'))
                db.session.commit()
            if User.query.filter_by(role='admin').first() is None:
                admin_email = os.environ.get('ADMIN_EMAIL', '').strip().lower()
                admin_pwd = os.environ.get('ADMIN_PASSWORD', '').strip()
                if admin_email and admin_pwd and 'CHANGE_ME' not in admin_pwd:
                    admin = User(
                        full_name='Platform Administrator',
                        email=admin_email,
                        phone='9999999999',
                        role='admin',
                        city='Bagalkote',
                        address='Basaveshwar Engineering College, Bagalkote, Karnataka',
                        is_active=True,
                        is_verified=True,
                    )
                    admin.set_password(admin_pwd)
                    db.session.add(admin)
                    db.session.commit()

    # Register blueprints
    from app.routes.main import main_bp
    from app.routes.auth import auth_bp
    from app.routes.donor import donor_bp
    from app.routes.ngo import ngo_bp
    from app.routes.volunteer import volunteer_bp
    from app.routes.admin import admin_bp
    from app.routes.api import api_bp, admin_api_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(donor_bp, url_prefix='/donor')
    app.register_blueprint(ngo_bp, url_prefix='/ngo')
    app.register_blueprint(volunteer_bp, url_prefix='/volunteer')

    # Mount admin web & API blueprints on non-obvious .env prefixes
    app.register_blueprint(admin_bp, url_prefix=app.config['ADMIN_URL_PREFIX'])
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(admin_api_bp, url_prefix=app.config['ADMIN_API_PREFIX'])

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.headers.setdefault('Permissions-Policy', 'geolocation=(self)')

        admin_prefix = app.config['ADMIN_URL_PREFIX']
        admin_api_prefix = app.config['ADMIN_API_PREFIX']
        if (
            request.path.startswith('/auth')
            or request.path.startswith(admin_prefix)
            or request.path.startswith(admin_api_prefix)
        ):
            response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
            response.headers['Pragma'] = 'no-cache'
        return response

    @app.errorhandler(CSRFError)
    def handle_csrf_error(e):
        if request.path.startswith('/api/') or request.path.startswith(app.config['ADMIN_API_PREFIX']):
            return jsonify({
                'success': False,
                'message': 'CSRF token missing or invalid.',
                'errors': [],
            }), 400
        return e.description, 400

    return app
