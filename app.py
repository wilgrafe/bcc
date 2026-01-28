from flask import (
    Flask,
    Response,
    abort,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
import base64
import csv
import io
import os
import re
import uuid
from datetime import datetime, timezone

from openpyxl import Workbook
from werkzeug.utils import secure_filename

from db import execute, get_db, query_all, query_one
from utils.qr import ensure_qr_code


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key")
    app.config["DATABASE_PATH"] = os.environ.get("DATABASE_PATH", "app.db")
    app.config["UPLOAD_FOLDER"] = os.environ.get("UPLOAD_FOLDER", "uploads")

    @app.teardown_appcontext
    def close_db(_exception):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.route("/")
    def index():
        race_details = query_one(
            """
            SELECT hero_badge, event_title, event_subtitle, event_date, start_time,
                   location, proceeds, registration_fee, eligibility, poster_filename,
                   hero_background_filename
            FROM race_details
            WHERE id = 1
            """
        )
        if race_details is None:
            race_details = {
                "hero_badge": "Cycling Challenge 2026",
                "event_title": "Mayor Facundo Palafox Cycling Challenge",
                "event_subtitle": "Road Bike and Mountain Bike Race for a Cause",
                "event_date": "January 31, 2026 (Saturday)",
                "start_time": "7:00 AM",
                "location": "Bani, Pangasinan",
                "proceeds": "Ambabaay Catholic Church Repair",
                "registration_fee": "P250 (with snack and shirt)",
                "eligibility": "Amateur & Retired Pro Riders Only",
                "poster_filename": None,
                "hero_background_filename": None,
            }
        hero_background_url = (
            url_for("race_poster", filename=race_details["hero_background_filename"])
            if race_details.get("hero_background_filename")
            else url_for("static", filename="racehero.png")
        )
        poster_url = (
            url_for("race_poster", filename=race_details["poster_filename"])
            if race_details.get("poster_filename")
            else url_for("static", filename="610174532_712086451785286_6962703008853476672_n.jpg")
        )
        categories = query_all(
            "SELECT name, category_group FROM categories WHERE is_active = 1 "
            "ORDER BY category_group, name"
        )
        category_groups = {}
        for row in categories:
            group = row["category_group"] or "Categories"
            category_groups.setdefault(group, []).append(row["name"])
        news_rows = query_all(
            """
            SELECT id, title, body, image_filename, created_at
            FROM news_updates
            WHERE is_published = 1
            ORDER BY created_at DESC
            LIMIT 1
            """
        )
        news_items = []
        for row in news_rows:
            item = dict(row)
            item["excerpt"] = _news_excerpt(item.get("body", ""))
            news_items.append(item)
        return render_template(
            "index.html",
            race_details=race_details,
            hero_background_url=hero_background_url,
            poster_url=poster_url,
            category_groups=category_groups,
            news_items=news_items,
        )

    @app.route("/news")
    def news_list():
        q = request.args.get("q", "").strip()
        page = request.args.get("page", "1").strip()
        try:
            page_num = max(1, int(page))
        except ValueError:
            page_num = 1
        per_page = 10
        params = []
        where_clause = "WHERE is_published = 1"
        if q:
            where_clause += " AND (title LIKE ? OR body LIKE ?)"
            like = f"%{q}%"
            params.extend([like, like])
        total_row = query_one(
            f"SELECT COUNT(*) AS total FROM news_updates {where_clause}",
            tuple(params),
        )
        total = total_row["total"] if total_row else 0
        total_pages = max(1, (total + per_page - 1) // per_page)
        if page_num > total_pages:
            page_num = total_pages
        offset = (page_num - 1) * per_page
        rows = query_all(
            f"""
            SELECT id, title, body, image_filename, created_at
            FROM news_updates
            {where_clause}
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?
            """,
            tuple(params + [per_page, offset]),
        )
        items = []
        for row in rows:
            item = dict(row)
            item["excerpt"] = _news_excerpt(item.get("body", ""))
            items.append(item)
        return render_template(
            "news.html",
            items=items,
            q=q,
            page=page_num,
            total_pages=total_pages,
        )

    @app.route("/news/<int:news_id>")
    def news_detail(news_id):
        item = query_one(
            """
            SELECT id, title, body, image_filename, created_at
            FROM news_updates
            WHERE id = ? AND is_published = 1
            """,
            (news_id,),
        )
        if item is None:
            abort(404)
        return render_template("news_detail.html", item=item)

    @app.route("/news-image/<filename>")
    def news_image(filename):
        image_dir = os.path.join(app.config["UPLOAD_FOLDER"], "news")
        safe_name = secure_filename(filename)
        path = os.path.join(image_dir, safe_name)
        if not os.path.exists(path):
            abort(404)
        return send_file(path)

    @app.route("/poster/<filename>")
    def race_poster(filename):
        poster_dir = os.path.join(app.config["UPLOAD_FOLDER"], "posters")
        safe_name = secure_filename(filename)
        path = os.path.join(poster_dir, safe_name)
        if not os.path.exists(path):
            abort(404)
        return send_file(path)

    @app.route("/admin/registrations")
    def admin_registrations():
        require_admin()
        category_filter = request.args.get("category_id", "").strip()
        search = request.args.get("q", "").strip()
        categories = query_all("SELECT id, name FROM categories ORDER BY name")
        params = []
        clauses = []
        if category_filter:
            clauses.append("p.category_id = ?")
            params.append(category_filter)
        if search:
            clauses.append(
                "(p.full_name LIKE ? OR p.registration_code LIKE ? OR p.phone LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like, like])
        where_clause = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = query_all(
            """
            SELECT p.id, p.full_name, p.email, p.phone, p.bib_number, p.qr_code,
                   p.registration_code, p.category_name, p.age, p.verification_status,
                   p.payment_status, p.id_verified, p.check_in_at, p.created_at,
                   c.min_age, c.max_age,
                   CASE
                       WHEN p.age IS NOT NULL AND (
                           (c.min_age IS NOT NULL AND p.age < c.min_age) OR
                           (c.max_age IS NOT NULL AND p.age > c.max_age)
                       ) THEN 1
                       ELSE 0
                   END AS age_violation
            FROM participants p
            LEFT JOIN categories c ON p.category_id = c.id
            """
            + where_clause
            + " ORDER BY p.created_at DESC",
            tuple(params),
        )
        return render_template(
            "registrations.html",
            participants=rows,
            categories=categories,
            category_filter=category_filter,
            search=search,
        )

    @app.route("/admin/registrations/export.csv")
    def admin_registrations_export():
        require_admin()
        category_filter = request.args.get("category_id", "").strip()
        params = []
        where_clause = ""
        if category_filter:
            where_clause = "WHERE category_id = ?"
            params.append(category_filter)
        rows = query_all(
            """
            SELECT registration_code, full_name, age, category_name, phone,
                   payment_status, verification_status, check_in_at, created_at,
                   address, emergency_contact_person, emergency_relationship,
                   emergency_contact_number, birthday
            FROM participants
            """
            + where_clause
            + " ORDER BY created_at DESC",
            tuple(params),
        )

        output = []
        output.append(
            [
                "registration_code",
                "full_name",
                "age",
                "category_name",
                "phone",
                "payment_status",
                "verification_status",
                "checkin_status",
                "created_at",
                "address",
                "emergency_contact_person",
                "emergency_relationship",
                "emergency_contact_number",
                "birthday",
            ]
        )
        for row in rows:
            output.append(
                [
                    row["registration_code"] or "",
                    row["full_name"] or "",
                    row["age"] if row["age"] is not None else "",
                    row["category_name"] or "",
                    row["phone"] or "",
                    row["payment_status"] or "",
                    row["verification_status"] or "",
                    "CHECKED_IN" if row["check_in_at"] else "NOT_CHECKED_IN",
                    row["created_at"] or "",
                    row["address"] or "",
                    row["emergency_contact_person"] or "",
                    row["emergency_relationship"] or "",
                    row["emergency_contact_number"] or "",
                    row["birthday"] or "",
                ]
            )

        def generate():
            for line in output:
                buf = io.StringIO()
                writer = csv.writer(buf)
                writer.writerow(line)
                yield buf.getvalue()

        headers = {"Content-Disposition": "attachment; filename=participants.csv"}
        return Response(generate(), mimetype="text/csv", headers=headers)

    @app.route("/admin/registrations/paid")
    def admin_paid_participants():
        require_admin()
        rows = query_all(
            """
            SELECT registration_code, full_name, age, category_name, phone,
                   payment_status, verification_status, check_in_at, created_at
            FROM participants
            WHERE payment_status = 'PAID'
            ORDER BY created_at DESC
            """
        )
        return render_template("admin/paid_participants.html", participants=rows)

    @app.route("/admin/registrations/paid.xlsx")
    def admin_paid_participants_export():
        require_admin()
        rows = query_all(
            """
            SELECT registration_code, full_name, age, category_name, phone,
                   payment_status, verification_status, check_in_at, created_at
            FROM participants
            WHERE payment_status = 'PAID'
            ORDER BY created_at DESC
            """
        )
        wb = Workbook()
        ws = wb.active
        ws.title = "Paid Participants"
        ws.append(
            [
                "registration_code",
                "full_name",
                "age",
                "category_name",
                "phone",
                "payment_status",
                "verification_status",
                "checkin_status",
                "created_at",
            ]
        )
        for row in rows:
            ws.append(
                [
                    row["registration_code"] or "",
                    row["full_name"] or "",
                    row["age"] if row["age"] is not None else "",
                    row["category_name"] or "",
                    row["phone"] or "",
                    row["payment_status"] or "",
                    row["verification_status"] or "",
                    "CHECKED_IN" if row["check_in_at"] else "NOT_CHECKED_IN",
                    row["created_at"] or "",
                ]
            )
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name="paid_participants.xlsx",
        )

    @app.route("/register", methods=["GET", "POST"])
    def register():
        race_details = query_one(
            """
            SELECT hero_badge, event_title, event_subtitle, event_date, start_time,
                   location, proceeds, registration_fee, eligibility, poster_filename
            FROM race_details
            WHERE id = 1
            """
        )
        if race_details is None:
            race_details = {
                "hero_badge": "Cycling Challenge 2026",
                "event_title": "Mayor Facundo Palafox Cycling Challenge",
                "event_subtitle": "Road Bike and Mountain Bike Race for a Cause",
                "event_date": "January 31, 2026 (Saturday)",
                "start_time": "7:00 AM",
                "location": "Bani, Pangasinan",
                "proceeds": "Ambabaay Catholic Church Repair",
                "registration_fee": "P250 (with snack and shirt)",
                "eligibility": "Amateur & Retired Pro Riders Only",
                "poster_filename": None,
            }
        categories = query_all(
            "SELECT id, name, category_group FROM categories WHERE is_active = 1 "
            "ORDER BY category_group, name"
        )
        warning = None
        error = None
        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip()
            bib_number = request.form.get("bib_number", "").strip()
            qr_code = request.form.get("qr_code", "").strip()
            age = request.form.get("age", "").strip()
            birthday = request.form.get("birthday", "").strip()
            address = request.form.get("address", "").strip()
            emergency_contact_person = request.form.get("emergency_contact_person", "").strip()
            emergency_relationship = request.form.get("emergency_relationship", "").strip()
            emergency_contact_number = request.form.get("emergency_contact_number", "").strip()
            payment_method = request.form.get("payment_method", "").strip()
            payment_proof_file = request.files.get("payment_proof")
            participant_photo = request.files.get("participant_photo")
            signature_data = request.form.get("signature_data", "").strip()
            terms_accepted = request.form.get("terms_accepted") == "on"
            category_id = request.form.get("category_id", "").strip()
            category_name = None
            category_id_value = None
            verification_status = "PENDING_VERIFICATION"

            if not full_name and error is None:
                error = "Full name is required."
            if not address and error is None:
                error = "Address is required."
            if not emergency_contact_person and error is None:
                error = "Emergency contact person is required."
            if not emergency_relationship and error is None:
                error = "Emergency contact relationship is required."
            if not emergency_contact_number and error is None:
                error = "Emergency contact number is required."
            if not birthday and error is None:
                error = "Birthday is required."
            if (
                (not signature_data or not signature_data.startswith("data:image"))
                and error is None
            ):
                error = "Signature is required."
            if not terms_accepted and error is None:
                error = "You must agree to the terms and conditions."
            try:
                age_value = int(age) if age else None
            except ValueError:
                age_value = None
                if error is None:
                    error = "Age must be a number."
            if payment_method not in ("ONSITE", "GCASH") and error is None:
                error = "Select a payment option."

            if category_id:
                selected = query_one(
                    "SELECT id, name, min_age, max_age FROM categories WHERE id = ?",
                    (category_id,),
                )
                if selected:
                    category_id_value = selected["id"]
                    category_name = selected["name"]
                    if age_value is not None:
                        min_age = selected["min_age"]
                        max_age = selected["max_age"]
                        if (min_age is not None and age_value < min_age) or (
                            max_age is not None and age_value > max_age
                        ):
                            verification_status = "PENDING_REVIEW"
                            warning = (
                                "Age does not match the selected category. "
                                "Submission allowed but marked for review."
                            )
                else:
                    if error is None:
                        error = "Select a valid category."
            else:
                if error is None:
                    error = "Category is required."

            registration_code = generate_registration_code()

            if not error:
                payment_proof_path = None
                if payment_method == "GCASH":
                    if not payment_proof_file or not payment_proof_file.filename:
                        error = "Payment proof is required for this option."
                    else:
                        safe_name = secure_filename(payment_proof_file.filename)
                        proof_dir = os.path.join(app.config["UPLOAD_FOLDER"], "payments")
                        os.makedirs(proof_dir, exist_ok=True)
                        proof_name = f"{registration_code}_{safe_name}"
                        payment_proof_path = os.path.join(proof_dir, proof_name)
                        payment_proof_file.save(payment_proof_path)
                photo_path = None
                if participant_photo and participant_photo.filename:
                    safe_name = secure_filename(participant_photo.filename)
                    photo_dir = os.path.join(app.config["UPLOAD_FOLDER"], "photos")
                    os.makedirs(photo_dir, exist_ok=True)
                    photo_name = f"{registration_code}_{safe_name}"
                    photo_path = os.path.join(photo_dir, photo_name)
                    participant_photo.save(photo_path)

            if not error:
                signature_path = save_signature(signature_data, registration_code)
                execute(
                    "INSERT INTO participants (full_name, email, phone, bib_number, qr_code, "
                    "registration_code, category_id, category_name, age, verification_status, "
                    "payment_status, "
                    "signature, terms_accepted, address, emergency_contact_person, "
                    "emergency_relationship, emergency_contact_number, birthday, payment_method, payment_proof, "
                    "participant_photo) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        full_name,
                        email,
                        phone,
                        bib_number,
                        qr_code,
                        registration_code,
                        category_id_value,
                        category_name,
                        age_value,
                        verification_status,
                        "UNPAID",
                        signature_path,
                        1 if terms_accepted else 0,
                        address,
                        emergency_contact_person,
                        emergency_relationship,
                        emergency_contact_number,
                        birthday,
                        payment_method,
                        payment_proof_path,
                        photo_path,
                    ),
                )
                return redirect(url_for("registration_success", registration_code=registration_code))

            form_data = {
                "full_name": full_name,
                "email": email,
                "phone": phone,
                "bib_number": bib_number,
                "qr_code": qr_code,
                "age": age,
                "birthday": birthday,
                "address": address,
                "emergency_contact_person": emergency_contact_person,
                "emergency_relationship": emergency_relationship,
                "emergency_contact_number": emergency_contact_number,
                "category_id": category_id,
                "terms_accepted": terms_accepted,
                "signature_data": signature_data,
                "payment_method": payment_method,
            }
            return render_template(
                "register.html",
                categories=categories,
                warning=warning,
                error=error,
                form_data=form_data,
                race_details=race_details,
            )

        return render_template(
            "register.html",
            categories=categories,
            warning=warning,
            error=error,
            form_data={},
            race_details=race_details,
        )

    @app.route("/success/<registration_code>")
    def registration_success(registration_code):
        participant = query_one(
            "SELECT full_name, category_name, registration_code, created_at "
            "FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None:
            abort(404)
        return render_template("success.html", participant=participant)

    @app.route("/print/<registration_code>")
    def registration_print(registration_code):
        participant = query_one(
            "SELECT full_name, category_name, registration_code, qr_code, bib_number, created_at "
            "FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None:
            abort(404)
        return render_template("print.html", participant=participant)

    @app.route("/scan/<registration_code>")
    def scan_registration(registration_code):
        participant = query_one(
            """
            SELECT p.full_name, p.age, p.category_name, p.registration_code,
                   p.payment_status, p.verification_status, p.id_verified,
                   p.check_in_at, p.created_at, p.address, p.emergency_contact_person,
                   p.emergency_relationship, p.emergency_contact_number, p.signature,
                   p.birthday, p.participant_photo, p.payment_method, p.payment_proof,
                   c.min_age, c.max_age
            FROM participants p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.registration_code = ?
            """,
            (registration_code,),
        )
        if participant is None:
            abort(404)
        age_violation = False
        if participant["age"] is not None:
            min_age = participant["min_age"]
            max_age = participant["max_age"]
            if (min_age is not None and participant["age"] < min_age) or (
                max_age is not None and participant["age"] > max_age
            ):
                age_violation = True
        return render_template(
            "scan.html",
            participant=participant,
            age_violation=age_violation,
        )

    @app.route("/scan", methods=["GET", "POST"])
    def scan_search():
        registration_code = ""
        participant = None
        if request.method == "POST":
            registration_code = request.form.get("registration_code", "").strip()
            if registration_code:
                return redirect(
                    url_for("scan_registration", registration_code=registration_code)
                )
        return render_template(
            "scan_search.html",
            registration_code=registration_code,
            participant=participant,
        )

    @app.route("/qr/<registration_code>.png")
    def registration_qr(registration_code):
        output_dir = os.path.join(app.static_folder, "qrcodes")
        path = ensure_qr_code(registration_code, output_dir)
        return send_file(path, mimetype="image/png")

    @app.route("/signature/<registration_code>.png")
    def registration_signature(registration_code):
        participant = query_one(
            "SELECT signature FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None or not participant["signature"]:
            abort(404)
        path = os.path.join(os.getcwd(), participant["signature"])
        return send_file(path, mimetype="image/png")

    @app.route("/photo/<registration_code>")
    def registration_photo(registration_code):
        participant = query_one(
            "SELECT participant_photo FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None or not participant["participant_photo"]:
            abort(404)
        path = os.path.join(os.getcwd(), participant["participant_photo"])
        return send_file(path)

    @app.route("/payment-proof/<registration_code>")
    def registration_payment_proof(registration_code):
        participant = query_one(
            "SELECT payment_proof FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None or not participant["payment_proof"]:
            abort(404)
        path = os.path.join(os.getcwd(), participant["payment_proof"])
        return send_file(path)

    @app.route("/map")
    def live_map():
        return render_template("map.html")

    @app.route("/mobile")
    def mobile_tracker():
        return render_template("mobile.html")

    @app.route("/api/location", methods=["POST"])
    def api_location():
        payload = request.get_json(silent=True) or {}
        registration_code = (payload.get("registration_code") or "").strip()
        device_id = (payload.get("device_id") or "").strip()
        admin_username = (payload.get("admin_username") or "").strip() or session.get(
            "username"
        )
        try:
            lat = float(payload.get("lat"))
            lng = float(payload.get("lng"))
        except (TypeError, ValueError):
            return {"error": "Invalid coordinates."}, 400
        accuracy = payload.get("accuracy")
        captured_at = payload.get("captured_at") or datetime.now(timezone.utc).isoformat()

        if not registration_code or not device_id:
            return {"error": "registration_code and device_id are required."}, 400

        execute(
            """
            INSERT INTO location_updates (
                registration_code, device_id, admin_username, lat, lng, accuracy, captured_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                registration_code,
                device_id,
                admin_username,
                lat,
                lng,
                accuracy,
                captured_at,
            ),
        )
        return {"status": "ok"}

    @app.route("/api/locations/latest")
    def api_locations_latest():
        rows = query_all(
            """
            SELECT l.id, l.registration_code, l.device_id, l.admin_username, l.lat, l.lng,
                   l.accuracy, l.captured_at
            FROM location_updates l
            INNER JOIN (
                SELECT registration_code, device_id, MAX(id) AS max_id
                FROM location_updates
                GROUP BY registration_code, device_id
            ) latest
            ON l.id = latest.max_id
            ORDER BY l.captured_at DESC
            """
        )
        return {"locations": rows}

    @app.route("/health")
    def health():
        query_one("SELECT 1")
        return {"status": "ok"}

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(403)
    def forbidden(_error):
        if session.get("role") != "admin":
            return redirect(url_for("admin_login"))
        return "Forbidden", 403

    @app.errorhandler(500)
    def server_error(_error):
        return render_template("errors/500.html"), 500

    def require_admin():
        if session.get("role") != "admin":
            abort(403)

    def parse_int(value):
        if value is None:
            return None
        value = value.strip()
        if value == "":
            return None
        return int(value)

    def log_action(action, details):
        admin_id = session.get("admin_id")
        execute(
            "INSERT INTO audit_logs (admin_id, action, details) VALUES (?, ?, ?)",
            (admin_id, action, details),
        )

    @app.route("/admin/categories")
    def admin_categories():
        require_admin()
        error = request.args.get("error")
        rows = query_all(
            """
            SELECT c.id, c.name, c.category_group, c.min_age, c.max_age, c.description, c.is_active,
                   c.created_at, COUNT(p.id) AS participant_count
            FROM categories c
            LEFT JOIN participants p ON p.category_id = c.id
            GROUP BY c.id
            ORDER BY c.name
            """
        )
        return render_template("admin/categories.html", categories=rows, error=error)

    @app.route("/admin")
    def admin_dashboard():
        require_admin()
        totals = {
            "participants": query_one("SELECT COUNT(*) AS count FROM participants")["count"],
            "categories_active": query_one(
                "SELECT COUNT(*) AS count FROM categories WHERE is_active = 1"
            )["count"],
            "categories_inactive": query_one(
                "SELECT COUNT(*) AS count FROM categories WHERE is_active = 0"
            )["count"],
            "admins": query_one("SELECT COUNT(*) AS count FROM admins")["count"],
        }
        recent_participants = query_all(
            """
            SELECT id, full_name, registration_code, category_name, created_at
            FROM participants
            ORDER BY created_at DESC
            LIMIT 5
            """
        )
        category_breakdown = query_all(
            """
            SELECT c.name, c.is_active, COUNT(p.id) AS participant_count
            FROM categories c
            LEFT JOIN participants p ON p.category_id = c.id
            GROUP BY c.id
            ORDER BY c.name
            """
        )
        return render_template(
            "admin/dashboard.html",
            totals=totals,
            category_breakdown=category_breakdown,
            recent_participants=recent_participants,
        )

    @app.route("/admin/categories/create", methods=["GET", "POST"])
    def admin_categories_create():
        require_admin()
        error = None
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            category_group = request.form.get("category_group", "").strip()
            try:
                min_age = parse_int(request.form.get("min_age", ""))
                max_age = parse_int(request.form.get("max_age", ""))
            except ValueError:
                min_age = None
                max_age = None
                error = "Min and max age must be numbers."
            description = request.form.get("description", "").strip()
            is_active = 1 if request.form.get("is_active") == "on" else 0

            if name and category_group and error is None:
                if min_age is not None and max_age is not None and min_age > max_age:
                    error = "Min age cannot be greater than max age."
                else:
                    execute(
                        "INSERT INTO categories (name, category_group, min_age, max_age, description, is_active) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (name, category_group, min_age, max_age, description, is_active),
                    )
                    log_action(
                        "CATEGORY_CREATE",
                        f"Created category '{name}' in '{category_group}' (min_age={min_age}, max_age={max_age}).",
                    )
                    return redirect(url_for("admin_categories"))
            elif not category_group and error is None:
                error = "Category group is required."

        return render_template("admin/category_form.html", category=None, error=error)

    @app.route("/admin/users")
    def admin_users():
        require_admin()
        users = query_all(
            "SELECT id, username, role, is_active, created_at FROM admins ORDER BY username"
        )
        return render_template("admin/users.html", users=users)

    @app.route("/admin/users/create", methods=["GET", "POST"])
    def admin_users_create():
        require_admin()
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()
            role = request.form.get("role", "admin").strip()
            is_active = 1 if request.form.get("is_active") == "on" else 0

            if not username or not password:
                error = "Username and password are required."
            else:
                execute(
                    "INSERT INTO admins (username, password, role, is_active) VALUES (?, ?, ?, ?)",
                    (username, password, role, is_active),
                )
                log_action(
                    "ADMIN_CREATE",
                    f"Created admin user '{username}' with role={role}.",
                )
                return redirect(url_for("admin_users"))

        return render_template("admin/user_form.html", user=None, error=error)

    @app.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
    def admin_users_edit(user_id):
        require_admin()
        user = query_one(
            "SELECT id, username, role, is_active FROM admins WHERE id = ?",
            (user_id,),
        )
        if user is None:
            abort(404)
        error = None
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()
            role = request.form.get("role", "admin").strip()
            is_active = 1 if request.form.get("is_active") == "on" else 0

            if not username:
                error = "Username is required."
            elif user_id == session.get("admin_id") and not is_active:
                error = "You cannot deactivate your own account."
            else:
                execute(
                    "UPDATE admins SET username = ?, role = ?, is_active = ? WHERE id = ?",
                    (username, role, is_active, user_id),
                )
                if password:
                    execute(
                        "UPDATE admins SET password = ? WHERE id = ?",
                        (password, user_id),
                    )
                log_action(
                    "ADMIN_UPDATE",
                    f"Updated admin user id={user_id}.",
                )
                return redirect(url_for("admin_users"))

        return render_template("admin/user_form.html", user=user, error=error)

    @app.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
    def admin_users_toggle(user_id):
        require_admin()
        user = query_one(
            "SELECT id, username, is_active FROM admins WHERE id = ?",
            (user_id,),
        )
        if user is None:
            abort(404)
        if user_id == session.get("admin_id"):
            abort(400)
        new_value = 0 if user["is_active"] else 1
        execute(
            "UPDATE admins SET is_active = ? WHERE id = ?",
            (new_value, user_id),
        )
        log_action(
            "ADMIN_TOGGLE",
            f"Toggled admin user id={user_id} to is_active={new_value}.",
        )
        return redirect(url_for("admin_users"))

    @app.route("/admin/categories/<int:category_id>/edit", methods=["GET", "POST"])
    def admin_categories_edit(category_id):
        require_admin()
        category = query_one(
            "SELECT id, name, category_group, min_age, max_age, description, is_active "
            "FROM categories WHERE id = ?",
            (category_id,),
        )
        if category is None:
            abort(404)

        error = None
        if request.method == "POST":
            name = request.form.get("name", "").strip()
            category_group = request.form.get("category_group", "").strip()
            try:
                min_age = parse_int(request.form.get("min_age", ""))
                max_age = parse_int(request.form.get("max_age", ""))
            except ValueError:
                min_age = None
                max_age = None
                error = "Min and max age must be numbers."
            description = request.form.get("description", "").strip()
            is_active = 1 if request.form.get("is_active") == "on" else 0

            if name and category_group and error is None:
                if min_age is not None and max_age is not None and min_age > max_age:
                    error = "Min age cannot be greater than max age."
                else:
                    execute(
                        "UPDATE categories SET name = ?, category_group = ?, min_age = ?, max_age = ?, "
                        "description = ?, is_active = ? WHERE id = ?",
                        (
                            name,
                            category_group,
                            min_age,
                            max_age,
                            description,
                            is_active,
                            category_id,
                        ),
                    )
                    log_action(
                        "CATEGORY_UPDATE",
                        f"Updated category '{name}' (id={category_id}).",
                    )
                    return redirect(url_for("admin_categories"))
            elif not category_group and error is None:
                error = "Category group is required."

        return render_template("admin/category_form.html", category=category, error=error)

    @app.route("/admin/categories/<int:category_id>/toggle", methods=["POST"])
    def admin_categories_toggle(category_id):
        require_admin()
        category = query_one(
            "SELECT id, is_active FROM categories WHERE id = ?", (category_id,)
        )
        if category is None:
            abort(404)
        new_value = 0 if category["is_active"] else 1
        execute(
            "UPDATE categories SET is_active = ? WHERE id = ?",
            (new_value, category_id),
        )
        log_action(
            "CATEGORY_TOGGLE",
            f"Toggled category id={category_id} to is_active={new_value}.",
        )
        return redirect(url_for("admin_categories"))

    @app.route("/admin/categories/<int:category_id>/delete", methods=["POST"])
    def admin_categories_delete(category_id):
        require_admin()
        category = query_one(
            """
            SELECT c.id, c.name, COUNT(p.id) AS participant_count
            FROM categories c
            LEFT JOIN participants p ON p.category_id = c.id
            WHERE c.id = ?
            GROUP BY c.id
            """,
            (category_id,),
        )
        if category is None:
            abort(404)
        if category["participant_count"]:
            return redirect(
                url_for(
                    "admin_categories",
                    error="Category cannot be deleted because it is assigned to participants.",
                )
            )
        execute("DELETE FROM categories WHERE id = ?", (category_id,))
        log_action("CATEGORY_DELETE", f"Deleted category '{category['name']}' (id={category_id}).")
        return redirect(url_for("admin_categories"))

    @app.route("/admin/race-details", methods=["GET", "POST"])
    def admin_race_details():
        require_admin()
        details = query_one(
            """
            SELECT hero_badge, event_title, event_subtitle, event_date, start_time,
                   location, proceeds, registration_fee, eligibility, poster_filename,
                   hero_background_filename
            FROM race_details
            WHERE id = 1
            """
        )
        if details is None:
            details = {
                "hero_badge": "",
                "event_title": "",
                "event_subtitle": "",
                "event_date": "",
                "start_time": "",
                "location": "",
                "proceeds": "",
                "registration_fee": "",
                "eligibility": "",
                "poster_filename": None,
                "hero_background_filename": None,
            }
        if request.method == "POST":
            hero_badge = request.form.get("hero_badge", "").strip()
            event_title = request.form.get("event_title", "").strip()
            event_subtitle = request.form.get("event_subtitle", "").strip()
            event_date = request.form.get("event_date", "").strip()
            start_time = request.form.get("start_time", "").strip()
            location = request.form.get("location", "").strip()
            proceeds = request.form.get("proceeds", "").strip()
            registration_fee = request.form.get("registration_fee", "").strip()
            eligibility = request.form.get("eligibility", "").strip()
            poster_file = request.files.get("poster")
            hero_background_file = request.files.get("hero_background")
            poster_filename = details.get("poster_filename")
            hero_background_filename = details.get("hero_background_filename")

            if poster_file and poster_file.filename:
                safe_name = secure_filename(poster_file.filename)
                poster_dir = os.path.join(app.config["UPLOAD_FOLDER"], "posters")
                os.makedirs(poster_dir, exist_ok=True)
                poster_filename = f"{uuid.uuid4().hex[:8]}_{safe_name}"
                poster_path = os.path.join(poster_dir, poster_filename)
                poster_file.save(poster_path)
            if hero_background_file and hero_background_file.filename:
                safe_name = secure_filename(hero_background_file.filename)
                poster_dir = os.path.join(app.config["UPLOAD_FOLDER"], "posters")
                os.makedirs(poster_dir, exist_ok=True)
                hero_background_filename = f"{uuid.uuid4().hex[:8]}_{safe_name}"
                poster_path = os.path.join(poster_dir, hero_background_filename)
                hero_background_file.save(poster_path)

            execute(
                """
                INSERT INTO race_details (
                    id, hero_badge, event_title, event_subtitle, event_date, start_time,
                    location, proceeds, registration_fee, eligibility, poster_filename,
                    hero_background_filename
                )
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    hero_badge = excluded.hero_badge,
                    event_title = excluded.event_title,
                    event_subtitle = excluded.event_subtitle,
                    event_date = excluded.event_date,
                    start_time = excluded.start_time,
                    location = excluded.location,
                    proceeds = excluded.proceeds,
                    registration_fee = excluded.registration_fee,
                    eligibility = excluded.eligibility,
                    poster_filename = excluded.poster_filename,
                    hero_background_filename = excluded.hero_background_filename
                """,
                (
                    hero_badge,
                    event_title,
                    event_subtitle,
                    event_date,
                    start_time,
                    location,
                    proceeds,
                    registration_fee,
                    eligibility,
                    poster_filename,
                    hero_background_filename,
                ),
            )
            return redirect(url_for("admin_race_details"))
        return render_template("admin/race_details.html", details=details)

    @app.route("/admin/news", methods=["GET", "POST"])
    def admin_news():
        require_admin()
        error = None
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            body = request.form.get("body", "").strip()
            is_published = 1 if request.form.get("is_published") == "on" else 0
            image_file = request.files.get("image")
            image_filename = None
            if not title:
                error = "Title is required."
            elif not body:
                error = "Body is required."
            else:
                if image_file and image_file.filename:
                    safe_name = secure_filename(image_file.filename)
                    image_dir = os.path.join(app.config["UPLOAD_FOLDER"], "news")
                    os.makedirs(image_dir, exist_ok=True)
                    image_filename = f"{uuid.uuid4().hex[:8]}_{safe_name}"
                    image_path = os.path.join(image_dir, image_filename)
                    image_file.save(image_path)
                execute(
                    "INSERT INTO news_updates (title, body, image_filename, is_published) "
                    "VALUES (?, ?, ?, ?)",
                    (title, body, image_filename, is_published),
                )
                return redirect(url_for("admin_news"))
        items = query_all(
            "SELECT id, title, body, image_filename, is_published, created_at "
            "FROM news_updates ORDER BY created_at DESC"
        )
        return render_template("admin/news.html", items=items, error=error)

    @app.route("/admin/news/<int:news_id>/edit", methods=["GET", "POST"])
    def admin_news_edit(news_id):
        require_admin()
        item = query_one(
            "SELECT id, title, body, image_filename, is_published "
            "FROM news_updates WHERE id = ?",
            (news_id,),
        )
        if item is None:
            abort(404)
        error = None
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            body = request.form.get("body", "").strip()
            is_published = 1 if request.form.get("is_published") == "on" else 0
            image_file = request.files.get("image")
            image_filename = item["image_filename"]
            if not title:
                error = "Title is required."
            elif not body:
                error = "Body is required."
            else:
                if image_file and image_file.filename:
                    safe_name = secure_filename(image_file.filename)
                    image_dir = os.path.join(app.config["UPLOAD_FOLDER"], "news")
                    os.makedirs(image_dir, exist_ok=True)
                    image_filename = f"{uuid.uuid4().hex[:8]}_{safe_name}"
                    image_path = os.path.join(image_dir, image_filename)
                    image_file.save(image_path)
                execute(
                    "UPDATE news_updates SET title = ?, body = ?, image_filename = ?, "
                    "is_published = ? WHERE id = ?",
                    (title, body, image_filename, is_published, news_id),
                )
                return redirect(url_for("admin_news"))
        return render_template("admin/news_edit.html", item=item, error=error)

    @app.route("/admin/news/<int:news_id>/delete", methods=["POST"])
    def admin_news_delete(news_id):
        require_admin()
        execute("DELETE FROM news_updates WHERE id = ?", (news_id,))
        return redirect(url_for("admin_news"))

    @app.route("/admin/participants/<int:participant_id>/edit", methods=["GET", "POST"])
    def admin_participant_edit(participant_id):
        require_admin()
        participant = query_one(
            """
            SELECT p.id, p.full_name, p.email, p.phone, p.bib_number, p.age,
                   p.address, p.emergency_contact_person, p.emergency_relationship,
                   p.emergency_contact_number, p.birthday, p.category_id, p.category_name, p.check_in_at,
                   c.min_age, c.max_age
            FROM participants p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.id = ?
            """,
            (participant_id,),
        )
        if participant is None:
            abort(404)
        categories = query_all(
            "SELECT id, name, min_age, max_age FROM categories WHERE is_active = 1 ORDER BY name"
        )
        error = None
        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip()
            bib_number = request.form.get("bib_number", "").strip()
            age = request.form.get("age", "").strip()
            birthday = request.form.get("birthday", "").strip()
            address = request.form.get("address", "").strip()
            emergency_contact_person = request.form.get("emergency_contact_person", "").strip()
            emergency_relationship = request.form.get("emergency_relationship", "").strip()
            emergency_contact_number = request.form.get("emergency_contact_number", "").strip()
            try:
                age_value = int(age) if age else None
            except ValueError:
                age_value = None
                error = "Age must be a number."

            new_category_id = request.form.get("category_id", "").strip()
            category_id_value = participant["category_id"]
            category_name_value = participant["category_name"]
            if new_category_id:
                selected = query_one(
                    "SELECT id, name FROM categories WHERE id = ?",
                    (new_category_id,),
                )
                if selected:
                    if participant["check_in_at"] and selected["id"] != participant["category_id"]:
                        error = "Category cannot be changed after check-in."
                    else:
                        category_id_value = selected["id"]
                        category_name_value = selected["name"]
                else:
                    error = "Select a valid category."
            elif category_id_value is None and error is None:
                error = "Category is required."

            if not full_name:
                error = "Full name is required."

            if error is None:
                execute(
                    """
                    UPDATE participants
                    SET full_name = ?, email = ?, phone = ?, bib_number = ?, age = ?,
                        address = ?, emergency_contact_person = ?, emergency_relationship = ?,
                        emergency_contact_number = ?, birthday = ?,
                        category_id = ?, category_name = ?
                    WHERE id = ?
                    """,
                    (
                        full_name,
                        email,
                        phone,
                        bib_number,
                        age_value,
                        address,
                        emergency_contact_person,
                        emergency_relationship,
                        emergency_contact_number,
                        birthday,
                        category_id_value,
                        category_name_value,
                        participant_id,
                    ),
                )
                log_action(
                    "PARTICIPANT_UPDATE",
                    f"Updated participant id={participant_id} details.",
                )
                if category_id_value != participant["category_id"]:
                    log_action(
                        "PARTICIPANT_CATEGORY_CHANGE",
                        f"Participant id={participant_id} category set to {category_name_value} ({category_id_value}).",
                    )
                return redirect(url_for("admin_registrations"))
        return render_template(
            "admin/participant_edit.html",
            participant=participant,
            categories=categories,
            error=error,
        )

    @app.route("/admin/participants/<int:participant_id>/payment", methods=["POST"])
    def admin_participant_payment(participant_id):
        require_admin()
        participant = query_one(
            "SELECT id, payment_status FROM participants WHERE id = ?",
            (participant_id,),
        )
        if participant is None:
            abort(404)
        new_status = "PAID" if participant["payment_status"] != "PAID" else "UNPAID"
        execute(
            "UPDATE participants SET payment_status = ? WHERE id = ?",
            (new_status, participant_id),
        )
        log_action(
            "PAYMENT_UPDATE",
            f"Participant id={participant_id} payment_status={new_status}.",
        )
        return redirect(url_for("admin_registrations"))

    @app.route("/admin/participants/<int:participant_id>/verify", methods=["POST"])
    def admin_participant_verify(participant_id):
        require_admin()
        participant = query_one(
            "SELECT id, id_verified FROM participants WHERE id = ?",
            (participant_id,),
        )
        if participant is None:
            abort(404)
        new_value = 0 if participant["id_verified"] else 1
        execute(
            "UPDATE participants SET id_verified = ? WHERE id = ?",
            (new_value, participant_id),
        )
        log_action(
            "ID_VERIFICATION_UPDATE",
            f"Participant id={participant_id} id_verified={new_value}.",
        )
        return redirect(url_for("admin_registrations"))

    @app.route("/admin/participants/<int:participant_id>/check-in", methods=["POST"])
    def admin_participant_check_in(participant_id):
        require_admin()
        participant = query_one(
            "SELECT id, check_in_at FROM participants WHERE id = ?",
            (participant_id,),
        )
        if participant is None:
            abort(404)
        if participant["check_in_at"]:
            return redirect(url_for("admin_registrations"))
        execute(
            "UPDATE participants SET check_in_at = CURRENT_TIMESTAMP WHERE id = ?",
            (participant_id,),
        )
        log_action(
            "CHECK_IN",
            f"Participant id={participant_id} checked in.",
        )
        return redirect(url_for("admin_registrations"))

    @app.route("/admin/participants/by-code/<registration_code>/payment", methods=["POST"])
    def admin_participant_payment_by_code(registration_code):
        require_admin()
        participant = query_one(
            "SELECT id, payment_status FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None:
            abort(404)
        new_status = "PAID" if participant["payment_status"] != "PAID" else "UNPAID"
        execute(
            "UPDATE participants SET payment_status = ? WHERE id = ?",
            (new_status, participant["id"]),
        )
        log_action(
            "PAYMENT_UPDATE",
            f"Participant code={registration_code} payment_status={new_status}.",
        )
        return redirect(url_for("scan_registration", registration_code=registration_code))

    @app.route("/admin/participants/by-code/<registration_code>/verify", methods=["POST"])
    def admin_participant_verify_by_code(registration_code):
        require_admin()
        participant = query_one(
            "SELECT id, id_verified FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None:
            abort(404)
        new_value = 0 if participant["id_verified"] else 1
        execute(
            "UPDATE participants SET id_verified = ? WHERE id = ?",
            (new_value, participant["id"]),
        )
        log_action(
            "ID_VERIFICATION_UPDATE",
            f"Participant code={registration_code} id_verified={new_value}.",
        )
        return redirect(url_for("scan_registration", registration_code=registration_code))

    @app.route("/admin/participants/by-code/<registration_code>/check-in", methods=["POST"])
    def admin_participant_check_in_by_code(registration_code):
        require_admin()
        participant = query_one(
            "SELECT id, check_in_at FROM participants WHERE registration_code = ?",
            (registration_code,),
        )
        if participant is None:
            abort(404)
        if participant["check_in_at"]:
            return redirect(url_for("scan_registration", registration_code=registration_code))
        execute(
            "UPDATE participants SET check_in_at = CURRENT_TIMESTAMP WHERE id = ?",
            (participant["id"],),
        )
        log_action(
            "CHECK_IN",
            f"Participant code={registration_code} checked in.",
        )
        return redirect(url_for("scan_registration", registration_code=registration_code))

    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()
            admin = query_one(
                "SELECT id, username, role, is_active FROM admins WHERE username = ? AND password = ?",
                (username, password),
            )
            if admin and admin["role"] == "admin" and admin["is_active"]:
                session["admin_id"] = admin["id"]
                session["role"] = admin["role"]
                session["username"] = admin["username"]
                return redirect(url_for("admin_dashboard"))
            return render_template(
                "admin/login.html", error="Invalid credentials."
            )
        return render_template("admin/login.html", error=None)

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        session.clear()
        return redirect(url_for("index"))

    return app


def generate_registration_code():
    while True:
        code = uuid.uuid4().hex[:10].upper()
        exists = query_one(
            "SELECT 1 AS found FROM participants WHERE registration_code = ?",
            (code,),
        )
        if not exists:
            return code


def save_signature(signature_data, registration_code):
    header, encoded = signature_data.split("base64,", 1)
    data = base64.b64decode(encoded)
    base_dir = os.path.join(os.getcwd(), "uploads", "signatures")
    os.makedirs(base_dir, exist_ok=True)
    filename = f"{registration_code}.png"
    path = os.path.join(base_dir, filename)
    with open(path, "wb") as handle:
        handle.write(data)
    return os.path.join("uploads", "signatures", filename)


app = create_app()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            category_group TEXT NOT NULL,
            min_age INTEGER,
            max_age INTEGER,
            description TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS participants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            bib_number TEXT,
            qr_code TEXT,
            registration_code TEXT,
            category_id INTEGER,
            category_name TEXT,
            age INTEGER,
            verification_status TEXT DEFAULT 'VERIFIED',
            payment_status TEXT DEFAULT 'UNPAID',
            id_verified INTEGER DEFAULT 0,
            check_in_at TEXT,
            signature TEXT,
            terms_accepted INTEGER DEFAULT 0,
            address TEXT,
            emergency_contact_person TEXT,
            emergency_relationship TEXT,
            emergency_contact_number TEXT,
            birthday TEXT,
            payment_method TEXT,
            payment_proof TEXT,
            participant_photo TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        );

        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER,
            action TEXT NOT NULL,
            details TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (admin_id) REFERENCES admins(id)
        );

        CREATE TABLE IF NOT EXISTS location_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_code TEXT NOT NULL,
            device_id TEXT NOT NULL,
            admin_username TEXT,
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            accuracy REAL,
            captured_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS race_details (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            hero_badge TEXT,
            event_title TEXT,
            event_subtitle TEXT,
            event_date TEXT,
            start_time TEXT,
            location TEXT,
            proceeds TEXT,
            registration_fee TEXT,
            eligibility TEXT,
            poster_filename TEXT,
            hero_background_filename TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS news_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            image_filename TEXT,
            is_published INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_participants_registration_code
            ON participants (registration_code);
        CREATE INDEX IF NOT EXISTS idx_participants_phone
            ON participants (phone);
        CREATE INDEX IF NOT EXISTS idx_participants_full_name
            ON participants (full_name);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_name
            ON categories (name);
        CREATE INDEX IF NOT EXISTS idx_location_updates_reg_device
            ON location_updates (registration_code, device_id);
        CREATE INDEX IF NOT EXISTS idx_location_updates_captured
            ON location_updates (captured_at);
        """
    )
    _ensure_participants_columns(db)
    _ensure_admin_columns(db)
    _ensure_category_columns(db)
    _ensure_location_tables(db)
    _ensure_race_details_table(db)
    _ensure_news_table(db)
    db.execute(
        "INSERT OR IGNORE INTO admins (username, password, role) VALUES (?, ?, ?)",
        ("admin", "admin123", "admin"),
    )
    db.executemany(
        "INSERT OR IGNORE INTO categories (name, category_group, min_age, max_age, description) "
        "VALUES (?, ?, ?, ?, ?)",
        [],
    )
    db.commit()


def _ensure_participants_columns(db):
    cur = db.execute("PRAGMA table_info(participants)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "age" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN age INTEGER")
    if "verification_status" not in existing:
        db.execute(
            "ALTER TABLE participants ADD COLUMN verification_status TEXT DEFAULT 'VERIFIED'"
        )
    if "payment_status" not in existing:
        db.execute(
            "ALTER TABLE participants ADD COLUMN payment_status TEXT DEFAULT 'UNPAID'"
        )
    if "id_verified" not in existing:
        db.execute(
            "ALTER TABLE participants ADD COLUMN id_verified INTEGER DEFAULT 0"
        )
    if "check_in_at" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN check_in_at TEXT")
    if "signature" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN signature TEXT")
    if "terms_accepted" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN terms_accepted INTEGER DEFAULT 0")
    if "address" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN address TEXT")
    if "emergency_contact_person" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN emergency_contact_person TEXT")
    if "emergency_relationship" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN emergency_relationship TEXT")
    if "emergency_contact_number" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN emergency_contact_number TEXT")
    if "birthday" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN birthday TEXT")
    if "payment_method" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN payment_method TEXT")
    if "payment_proof" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN payment_proof TEXT")
    if "participant_photo" not in existing:
        db.execute("ALTER TABLE participants ADD COLUMN participant_photo TEXT")


def _ensure_category_columns(db):
    cur = db.execute("PRAGMA table_info(categories)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "category_group" not in existing:
        db.execute("ALTER TABLE categories ADD COLUMN category_group TEXT")


def _ensure_admin_columns(db):
    cur = db.execute("PRAGMA table_info(admins)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "is_active" not in existing:
        db.execute("ALTER TABLE admins ADD COLUMN is_active INTEGER DEFAULT 1")


def _ensure_location_tables(db):
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS location_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_code TEXT NOT NULL,
            device_id TEXT NOT NULL,
            admin_username TEXT,
            lat REAL NOT NULL,
            lng REAL NOT NULL,
            accuracy REAL,
            captured_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_location_updates_reg_device
            ON location_updates (registration_code, device_id);
        CREATE INDEX IF NOT EXISTS idx_location_updates_captured
            ON location_updates (captured_at);
        """
    )


def _ensure_race_details_table(db):
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS race_details (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            hero_badge TEXT,
            event_title TEXT,
            event_subtitle TEXT,
            event_date TEXT,
            start_time TEXT,
            location TEXT,
            proceeds TEXT,
            registration_fee TEXT,
            eligibility TEXT,
            poster_filename TEXT,
            hero_background_filename TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cur = db.execute("PRAGMA table_info(race_details)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "hero_background_filename" not in existing:
        db.execute("ALTER TABLE race_details ADD COLUMN hero_background_filename TEXT")
    db.execute(
        """
        INSERT OR IGNORE INTO race_details (
            id, hero_badge, event_title, event_subtitle, event_date, start_time,
            location, proceeds, registration_fee, eligibility, poster_filename,
            hero_background_filename
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            1,
            "Cycling Challenge 2026",
            "Mayor Facundo Palafox Cycling Challenge",
            "Road Bike and Mountain Bike Race for a Cause",
            "January 31, 2026 (Saturday)",
            "7:00 AM",
            "Bani, Pangasinan",
            "Ambabaay Catholic Church Repair",
            "P250 (with snack and shirt)",
            "Amateur & Retired Pro Riders Only",
            None,
            None,
        ),
    )


def _ensure_news_table(db):
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS news_updates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            image_filename TEXT,
            is_published INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    cur = db.execute("PRAGMA table_info(news_updates)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "image_filename" not in existing:
        db.execute("ALTER TABLE news_updates ADD COLUMN image_filename TEXT")


def _news_excerpt(html, word_limit=30):
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    words = text.split(" ")
    if len(words) <= word_limit:
        return text
    return " ".join(words[:word_limit]) + "..."


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True, port=5009)
