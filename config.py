import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

# Load .env before any config class reads os.environ
basedir = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(basedir, '.env'))

_INSECURE_PLACEHOLDERS = {
    '',
    'dev-secret-key-change-in-prod',
    'your-very-secret-key-change-this-in-production',
    'CHANGE_ME_GENERATE_64_HEX_CHARS',
}


def _env_bool(name, default=False):
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ('1', 'true', 'yes', 'on')


def _normalized_prefix(env_name, default):
    val = os.environ.get(env_name, default).strip()
    if not val.startswith('/'):
        val = '/' + val
    return val.rstrip('/') or default


class Config:
    # Never fall back to a known static string
    SECRET_KEY = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Uploads
    UPLOAD_FOLDER = os.path.join(basedir, os.environ.get('UPLOAD_FOLDER', os.path.join('app', 'static', 'uploads')))
    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_CONTENT_LENGTH', 16 * 1024 * 1024))
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

    # Session & Remember Cookie Hardening
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = _env_bool('SESSION_COOKIE_SECURE', False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE
    PERMANENT_SESSION_LIFETIME = timedelta(
        minutes=int(os.environ.get('SESSION_LIFETIME_MINUTES', 60))
    )

    # CSRF Protection
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # Brute-force & Rate Limiting
    MAX_LOGIN_ATTEMPTS = int(os.environ.get('MAX_LOGIN_ATTEMPTS', 5))
    LOCKOUT_DURATION_MINUTES = int(os.environ.get('LOCKOUT_DURATION_MINUTES', 15))
    RATELIMIT_STORAGE_URI = os.environ.get('RATELIMIT_STORAGE_URI', 'memory://')
    RATELIMIT_HEADERS_ENABLED = True

    # Hidden Admin Prefixes (loaded from .env, never hardcoded in templates)
    ADMIN_URL_PREFIX = _normalized_prefix('ADMIN_URL_PREFIX', '/portal-x9k4m2-ops')
    ADMIN_API_PREFIX = _normalized_prefix('ADMIN_API_PREFIX', '/internal-x9k4m2-api')

    # Maps
    GOOGLE_MAPS_API_KEY = os.environ.get('GOOGLE_MAPS_API_KEY', '').strip()


def _resolve_dev_database_uri():
    """Use DATABASE_URL if configured with real credentials; otherwise fall back to free local SQLite."""
    db_url = os.environ.get('DATABASE_URL', '').strip()
    if not db_url or any(tok in db_url for tok in ('CHANGE_ME', 'YOUR_DB_PASSWORD', 'YOUR_PASSWORD')):
        return f"sqlite:///{os.path.join(basedir, 'instance', 'foodshare.db')}"
    return db_url


class DevelopmentConfig(Config):
    DEBUG = _env_bool('FLASK_DEBUG', False)
    SQLALCHEMY_DATABASE_URI = _resolve_dev_database_uri()


class TestingConfig(Config):
    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URI = 'memory://'
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_SECURE = False
    ADMIN_URL_PREFIX = '/portal-test-ops'
    ADMIN_API_PREFIX = '/internal-test-api'


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _env_bool('SESSION_COOKIE_SECURE', True)
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    @classmethod
    def validate(cls):
        secret = os.environ.get('SECRET_KEY', '').strip()
        if secret in _INSECURE_PLACEHOLDERS or len(secret) < 32:
            raise RuntimeError(
                'ProductionConfig requires a strong SECRET_KEY (>= 32 chars) in .env.'
            )
        db_uri = os.environ.get('DATABASE_URL', '').strip()
        if not db_uri or 'CHANGE_ME' in db_uri or 'password@localhost' in db_uri:
            raise RuntimeError(
                'ProductionConfig requires a valid DATABASE_URL in .env.'
            )
        admin_prefix = cls.ADMIN_URL_PREFIX
        if admin_prefix == '/admin' or 'CHANGE_ME' in admin_prefix:
            raise RuntimeError(
                'ProductionConfig requires a non-obvious ADMIN_URL_PREFIX in .env.'
            )


config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}
