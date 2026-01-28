# AI Build Instructions: Pakwan Festival Cycling Race Registration & QR Management System

## Goal
Build a Flask web app for cycling race registrations with QR-based tracking, admin management, and live GPS updates.

## Tech Stack
- Python 3.12+
- Flask + Jinja templates
- SQLite (file-based)
- qrcode + Pillow for QR image generation
- openpyxl for Excel exports

## Core Features
- Public registration form with category selection, age validation, and terms acceptance.
- Uploads for payment proof (GCash), optional participant photo, and signature captured as base64 PNG.
- Unique registration code generation and QR creation per participant.
- Admin login with dashboard, category management, and participant management.
- CSV export of registrations and Excel export of paid participants.
- QR scan view and check-in/payment/ID verification toggles.
- Live map view and mobile GPS sender with `/api/location`.

## Data Model
- `categories`: name, group, age limits, description, active flag.
- `participants`: core rider data, category info, payment/verification, files, timestamps.
- `admins`: username, password, role, active flag.
- `audit_logs`: admin actions with timestamps.
- `location_updates`: GPS points by registration code and device.

## Routes
- Public: `/`, `/register`, `/success/<registration_code>`, `/print/<registration_code>`, `/scan`, `/scan/<registration_code>`.
- Media: `/qr/<registration_code>.png`, `/signature/<registration_code>.png`, `/photo/<registration_code>`, `/payment-proof/<registration_code>`.
- Admin: `/admin`, `/admin/login`, `/admin/logout`, `/admin/categories`, `/admin/registrations`, `/admin/users`.
- Exports: `/admin/registrations/export.csv`, `/admin/registrations/paid.xlsx`.
- Live tracking: `/map`, `/mobile`, `POST /api/location`.

## File Layout
- `app.py`: Flask app, routes, DB init, business rules.
- `db.py`: SQLite helpers.
- `utils/qr.py`: QR generation utilities.
- `templates/`: HTML pages and admin UI.
- `static/`: logos, QR output folder.
- `uploads/`: signatures, photos, payment proofs.
- `scripts/init_db.py`: schema and seed data.

## Setup and Run
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts/init_db.py
python app.py
```
App URL: http://127.0.0.1:5009

## Config
- `SECRET_KEY` (default: dev-secret-key)
- `DATABASE_PATH` (default: app.db)
- `UPLOAD_FOLDER` (default: uploads)

## Credits
Created by Wilgrafe Arriola.
