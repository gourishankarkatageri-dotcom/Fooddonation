import os
from app import create_app, db
from app.models import User, FoodDonation, DonationTracking, Notification

app = create_app(os.getenv('FLASK_ENV', 'development'))


@app.shell_context_processor
def make_shell_context():
    return {
        'db': db,
        'User': User,
        'FoodDonation': FoodDonation,
        'DonationTracking': DonationTracking,
        'Notification': Notification,
    }


if __name__ == '__main__':
    host = os.getenv('FLASK_HOST', '127.0.0.1')
    port = int(os.getenv('FLASK_PORT', '5000'))
    app.run(debug=app.config.get('DEBUG', False), host=host, port=port)
