<<<<<<< HEAD
echo "# bcc" >> README.md
git init
git add README.md
git commit -m "first commit"
git branch -M main
git remote add origin https://github.com/wilgrafe/bcc.git
git push -u origin main
=======
# Pakwan Festival Cycling Race Registration & QR Management System

Simple Flask scaffold for rider registrations and QR tracking.

## Requirements
- Python 3.12+
- pip
- SQLite (bundled with Python)

## Setup
```bash
python -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

## Run
```bash
python scripts/init_db.py
```

```bash
python app.py
```

The app runs at http://127.0.0.1:5009.

## Admin Access
- Login at `/admin/login` with default credentials: `admin` / `admin123`
- Dashboard: `/admin`
- Categories: `/admin/categories`
- Registrations: `/admin/registrations`
- CSV Export: `/admin/registrations/export.csv`
- Participant QR scan view: `/scan/<registration_code>`

## QR Scan
- Scan QR or open `/scan/<registration_code>` to view a participant record.

## Live Map & Mobile GPS
- Map viewer: `/map` (auto-refreshes every 10 seconds)
- Mobile sender: `/mobile` (posts GPS updates every 10 seconds)
- API endpoint: `POST /api/location` (JSON: `registration_code`, `device_id`, `lat`, `lng`, optional `admin_username`, `accuracy`, `captured_at`)

## Registration & Payment Manual
1. Open `/register` and complete the rider details (name, contact info, age, category, address, emergency contact, signature).
2. Choose a payment option:
   - On Site Payment: submit the form and pay during event check-in.
   - GCash: send payment to **0945 647 9465** (Account Name: **Ivan Cyrille Cruz**), then upload the receipt.
3. Submit the form. The success page will show your **Registration Code** and a QR download link.
4. Save the Registration Code and QR image. These are required for verification.
5. For staff verification, log in at `/admin/login`, then open `/admin/registrations`.
6. Use the QR scan page `/scan/<registration_code>` or `/scan` to view the participant record.
7. Confirm payment by clicking the payment icon (cash) in the registrations list or scan view. Status changes to **Paid**.
8. Complete ID verification and Check-in using the shield and clipboard actions as needed.

## Configuration
Environment variables (optional):
- `SECRET_KEY`
- `DATABASE_PATH` (default: app.db)
- `UPLOAD_FOLDER` (default: uploads)

## AI Build Instructions
See `AI_INSTRUCTIONS.md`.

## Credits
Created by Wilgrafe Arriola.
>>>>>>> defdc5d (Update: BCC VCA + dashboard UI)
