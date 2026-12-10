# 🍱 Digital Food Donation and Redistribution Platform

A complete, professional full-stack web application that connects **food donors** (restaurants, hotels, bakeries, event organisers, individuals) with **NGOs and volunteers** who collect and redistribute surplus food to people in need.

**Developed by:** CSE Engineering Students — Community Project  
**Institution:** Basaveshwar Engineering College, Bagalkote, Karnataka  
**Tech Stack:** Python · Flask · MySQL · Bootstrap 5 · Google Maps JavaScript API · Chart.js

---

## 📸 Features

| Feature | Description |
|---------|-------------|
| 🔐 Authentication | Register/login as Donor, NGO, Volunteer, or Admin |
| 🍽 Donation Posting | Add food with image, quantity, deadline, map pin |
| Public Donation Details | Shared responsive detail pages with pickup maps, directions, and coordination actions |
| 🗺 Interactive Map | Browse active donation locations on Google Maps |
| 📦 Status Tracking | Posted → Accepted → Picked Up → Delivered → Completed |
| 🔔 Notifications | In-app notifications for every status change |
| 📊 Admin Dashboard | Charts, user management, platform statistics, and donation create/edit/delete |
| 📱 Responsive | Works perfectly on mobile, tablet, and desktop |

---

## 🛠 Technology Stack

- **Backend:** Python 3.10+, Flask 3.x, Flask-SQLAlchemy, Flask-Login, Flask-Migrate
- **Database:** MySQL 8.x (via PyMySQL)
- **Frontend:** HTML5, CSS3, Bootstrap 5.3, Vanilla JavaScript
- **Maps:** Google Maps JavaScript API
  - Configure `GOOGLE_MAPS_API_KEY` in `.env`.
  - Enable Maps JavaScript API and billing in Google Cloud.
  - Restrict the browser key to your website's HTTP referrers and the Maps JavaScript API.
  - Donation markers also link to Google Maps directions/search.
- **Charts:** Chart.js 4.x
- **Icons:** Bootstrap Icons
- **Security:** Werkzeug password hashing, session management

---

## ⚡ Quick Start

### Prerequisites

- Python 3.10 or higher
- MySQL 8.x running locally
- pip / virtualenv

---

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd food-donation-platform
```

### 2. Create a virtual environment

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS / Linux
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
```

Open `.env` and update with your secrets (never commit `.env`):

```env
# Database — update with your MySQL credentials
DATABASE_URL=mysql+pymysql://db_user:YOUR_DB_PASSWORD@localhost/food_donation_db

# Generate strong secret key:
#   python -c "import secrets; print(secrets.token_hex(32))"
SECRET_KEY=CHANGE_ME_GENERATE_64_HEX_CHARS

# Non-obvious hidden admin prefixes
ADMIN_URL_PREFIX=/portal-CHANGE_ME-ops
ADMIN_API_PREFIX=/internal-CHANGE_ME-api

# Initial admin credentials (used ONLY by create_db.py CLI)
ADMIN_EMAIL=admin@yourdomain.org
ADMIN_PASSWORD=CHANGE_ME_STRONG_ADMIN_PASSWORD

# Production security
FLASK_ENV=development
FLASK_DEBUG=0
SESSION_COOKIE_SECURE=False

# Google Maps JavaScript API — enable billing and Maps JavaScript API;
# restrict this browser key by HTTP referrer and API.
GOOGLE_MAPS_API_KEY=YOUR_RESTRICTED_GOOGLE_MAPS_API_KEY
```

### 4b. Restrict `.env` File Permissions

- **Linux / macOS:**
  ```bash
  chmod 600 .env
  ```
- **Windows (PowerShell):**
  ```powershell
  icacls .env /inheritance:r /grant:r "$($env:USERNAME):(R,W)"
  ```

### 5. Create the MySQL database

Open MySQL and run:

```sql
CREATE DATABASE food_donation_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

### 6. Initialize and migrate the database

```bash
flask db init
flask db migrate -m "Initial migration"
flask db upgrade
```

### 7. Create the admin account and seed data

```bash
# Create admin from .env (or prompts securely if ADMIN_PASSWORD is unset)
python create_db.py

# Create admin + sample non-admin demo accounts (development only)
python create_db.py --seed
```

### 8. Run the application

```bash
python run.py
```

Open your browser at: **http://127.0.0.1:5000**

---

## 🔒 Security Features & Checklist

- **Secret Management:** All keys (`SECRET_KEY`, `DATABASE_URL`, `ADMIN_URL_PREFIX`, `ADMIN_API_PREFIX`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`) live in `.env` (gitignored).
- **Restricted `.env` Access:** `.env` permissions restricted (`chmod 600` / Windows ACLs) and excluded from `app/static/` client assets.
- **Hidden Admin Panel:** Mounted on `ADMIN_URL_PREFIX` / `ADMIN_API_PREFIX` from `.env`, unlinked from public UI/docs, returns `404 Not Found` to non-admins.
- **Strong Auth:** Argon2id password hashing (`argon2-cffi`), password complexity validation, `HttpOnly` + `SameSite=Lax` + `Secure` cookies, CSRF protection (`Flask-WTF`), IP rate limiting (`Flask-Limiter`), and DB-backed account lockout.
- **Role-Based Access Control:** Server-side checks on every donor, NGO, volunteer, and admin route & API.

---

## 📁 Project Structure

```
food-donation-platform/
├── run.py                    # Application entry point
├── config.py                 # Configuration classes
├── create_db.py              # DB initializer + seeder
├── requirements.txt
├── .env.example
├── .gitignore
│
└── app/
    ├── __init__.py           # App factory
    ├── models.py             # SQLAlchemy models
    │
    ├── routes/
    │   ├── main.py           # Homepage, listings, public details, map, about, contact
    │   ├── auth.py           # Login, register, logout, profile, notifications
    │   ├── donor.py          # Donor dashboard and donation management
    │   ├── ngo.py            # NGO dashboard, browse, accept, update status
    │   ├── volunteer.py      # Volunteer dashboard, browse, pick up, deliver
    │   ├── admin.py          # Admin dashboard, user and donation CRUD
    │   └── api.py            # JSON API: map data, notifications, search
    │
    ├── templates/
    │   ├── base.html
    │   ├── main/             # index, listings, donation details, map, about, contact
    │   ├── auth/             # login, register, profile, notifications
    │   ├── donor/            # dashboard, add, edit, detail, my_donations
    │   ├── ngo/              # dashboard, browse, detail, my_collections
    │   ├── volunteer/        # dashboard, browse, detail, my_pickups
    │   └── admin/            # dashboard, users, donations, donation form
    │
    └── static/
        ├── css/style.css     # Custom styles
        ├── js/main.js        # Custom JavaScript
        ├── images/           # Static images
        └── uploads/          # User-uploaded food images (auto-created)
```

---

## 🗺 Database Models

### User
Stores all users with a `role` field: `donor`, `ngo`, `volunteer`, `admin`.

### FoodDonation
Every food listing with its current `status` and foreign keys to donor and acceptor.

### DonationTracking
Audit log — one row per status change with timestamp and notes.

### Notification
In-app messages sent to users on key events.

---

## 🔄 Donation Lifecycle

```
POSTED → ACCEPTED → PICKED UP → DELIVERED → COMPLETED
```

- Only NGOs/Volunteers can accept a posted donation (first come, first served)
- Status transitions are strictly enforced — no skipping steps
- Every transition creates a tracking record and notifies the donor

---

## 📡 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/map-data` | All active donation locations (JSON) |
| GET | `/api/notifications/unread-count` | Unread notification count |
| POST | `/api/notifications/<id>/mark-read` | Mark one notification read |
| GET | `/api/search?q=...` | Search donations |
| GET | `/api/stats` | Platform statistics |

---

## 🚀 Deployment Notes

For production deployment:

1. Set `FLASK_ENV=production` and `FLASK_DEBUG=0`
2. Use a strong random `SECRET_KEY`
3. Use Gunicorn + Nginx instead of Flask dev server:
   ```bash
   gunicorn -w 4 -b 0.0.0.0:8000 "app:create_app('production')"
   ```
4. Set up MySQL user with minimal privileges
5. Configure HTTPS via Let's Encrypt
6. Use a persistent volume for `app/static/uploads/`

---

## 🧑‍💻 Contributing

This project was built as an educational community project by CSE students at **Basaveshwar Engineering College, Bagalkote**. Contributions and improvements are welcome.

---

## 📄 License

MIT License — Free to use and modify for educational and non-commercial purposes.
