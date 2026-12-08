"""
Security utilities for FoodShare Platform:
- Argon2id password hashing with legacy Werkzeug migration support
- Password complexity validation
- Safe redirect URL checking (prevents open redirects)
- Database-backed account lockout against brute-force logins
- Server-side RBAC decorators (including fail-closed 404 for hidden admin routes)
"""

from datetime import datetime, timedelta
from functools import wraps
from urllib.parse import urljoin, urlparse

from flask import abort, current_app, flash, jsonify, redirect, request, url_for
from flask_login import current_user, logout_user
from werkzeug.security import check_password_hash as werkzeug_check_hash
from werkzeug.security import generate_password_hash as werkzeug_gen_hash

try:
    from argon2 import PasswordHasher
    from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

    _ph = PasswordHasher(
        time_cost=3,
        memory_cost=65536,
        parallelism=4,
        hash_len=32,
        salt_len=16,
    )
    HAS_ARGON2 = True
except ImportError:  # Fallback to OpenSSL memory-hard scrypt when argon2-cffi is unavailable
    _ph = None
    HAS_ARGON2 = False


# ---------------------------------------------------------------------------
# Password hashing & strength policy
# ---------------------------------------------------------------------------

def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id (preferred) or memory-hard scrypt."""
    if HAS_ARGON2:
        return _ph.hash(password)
    return werkzeug_gen_hash(password, method='scrypt')


def verify_password(stored_hash: str, password: str) -> tuple[bool, bool]:
    """
    Verify a password against stored_hash.
    Returns (is_valid, needs_rehash). Supports Argon2id, scrypt, and legacy PBKDF2
    hashes and flags weaker hashes for transparent upgrade on login.
    """
    if not stored_hash or not password:
        return False, False

    if stored_hash.startswith('$argon2') and HAS_ARGON2:
        try:
            _ph.verify(stored_hash, password)
            return True, _ph.check_needs_rehash(stored_hash)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False, False

    if werkzeug_check_hash(stored_hash, password):
        # Upgrade legacy pbkdf2 hashes (or scrypt if argon2 became available)
        needs_upgrade = HAS_ARGON2 or not stored_hash.startswith('scrypt:')
        return True, needs_upgrade
    return False, False


def validate_password_strength(password: str) -> list[str]:
    """Enforce password complexity requirements. Returns a list of error strings."""
    errors = []
    if len(password) < 8:
        errors.append('Password must be at least 8 characters long.')
    if not any(c.isupper() for c in password):
        errors.append('Password must include at least one uppercase letter.')
    if not any(c.islower() for c in password):
        errors.append('Password must include at least one lowercase letter.')
    if not any(c.isdigit() for c in password):
        errors.append('Password must include at least one number.')
    if not any(not c.isalnum() for c in password):
        errors.append('Password must include at least one special character.')
    return errors


# ---------------------------------------------------------------------------
# Safe redirect URL validation
# ---------------------------------------------------------------------------

def is_safe_redirect_url(target: str) -> bool:
    """Validate that a redirect target stays on the same origin."""
    if not target:
        return False
    # Reject protocol-relative or backslash-prefixed bypasses (e.g. //evil.com or /\evil.com)
    if target.startswith('//') or '\\' in target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return (
        test_url.scheme in ('http', 'https')
        and ref_url.netloc == test_url.netloc
    )


# ---------------------------------------------------------------------------
# Account lockout helpers (DB-backed)
# ---------------------------------------------------------------------------

def is_account_locked(user) -> bool:
    """Return True if the user account is currently in a brute-force lockout window."""
    if not user or not user.locked_until:
        return False
    if user.locked_until > datetime.utcnow():
        return True
    # Lockout window expired — clear stale timestamp
    user.locked_until = None
    user.failed_login_attempts = 0
    return False


def record_failed_login(user, db_session) -> bool:
    """
    Increment failed login counter and lock the account when threshold is reached.
    Returns True if the account is now locked.
    """
    if not user:
        return False

    max_attempts = current_app.config.get('MAX_LOGIN_ATTEMPTS', 5)
    lock_minutes = current_app.config.get('LOCKOUT_DURATION_MINUTES', 15)

    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    user.last_failed_login_at = datetime.utcnow()

    locked = False
    if user.failed_login_attempts >= max_attempts:
        user.locked_until = datetime.utcnow() + timedelta(minutes=lock_minutes)
        locked = True

    db_session.commit()
    return locked


def reset_failed_logins(user, db_session) -> None:
    """Reset brute-force counters after a successful authentication."""
    if not user:
        return
    if user.failed_login_attempts or user.locked_until:
        user.failed_login_attempts = 0
        user.locked_until = None
        user.last_failed_login_at = None
        db_session.commit()


# ---------------------------------------------------------------------------
# Server-side RBAC decorators
# ---------------------------------------------------------------------------

def admin_required(f):
    """
    Restrict web routes strictly to active, authenticated admins.
    Returns 404 (not 302/403) so the hidden admin panel cannot be enumerated.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if (
            not current_user.is_authenticated
            or not current_user.is_active
            or current_user.role != 'admin'
        ):
            abort(404)
        return f(*args, **kwargs)
    return decorated


def roles_required(*roles):
    """Restrict web routes to specific active user roles."""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                flash('Please log in to access this page.', 'warning')
                return redirect(url_for('auth.login', next=request.path))
            if not current_user.is_active:
                logout_user()
                flash('Your account has been suspended. Contact support.', 'danger')
                return redirect(url_for('auth.login'))
            if current_user.role not in roles:
                flash('Access denied. Insufficient permissions.', 'danger')
                return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated
    return decorator


def api_login_required(f):
    """Return 401/403 JSON instead of HTML redirects for protected API routes."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({
                'success': False,
                'message': 'Authentication required. Please log in.',
                'errors': [],
            }), 401
        if not current_user.is_active:
            logout_user()
            return jsonify({
                'success': False,
                'message': 'Your account has been suspended.',
                'errors': [],
            }), 403
        return f(*args, **kwargs)
    return decorated


def api_roles_required(*roles):
    """Restrict JSON API routes to specific active roles."""
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                return jsonify({
                    'success': False,
                    'message': 'Authentication required.',
                    'errors': [],
                }), 401
            if not current_user.is_active:
                logout_user()
                return jsonify({
                    'success': False,
                    'message': 'Your account has been suspended.',
                    'errors': [],
                }), 403
            if current_user.role not in roles:
                return jsonify({
                    'success': False,
                    'message': f'Access denied. Required role: {" or ".join(roles)}.',
                    'errors': [],
                }), 403
            return f(*args, **kwargs)
        return decorated
    return decorator


def api_admin_required(f):
    """
    Restrict hidden admin API endpoints strictly to active admins.
    Returns 404 JSON for non-admins/unauthenticated callers to avoid endpoint discovery.
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if (
            not current_user.is_authenticated
            or not current_user.is_active
            or current_user.role != 'admin'
        ):
            return jsonify({
                'success': False,
                'message': 'Endpoint not found.',
                'errors': [],
            }), 404
        return f(*args, **kwargs)
    return decorated
