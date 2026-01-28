import os
import sqlite3


SCHEMA_SQL = """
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


DEFAULT_CATEGORIES = []


def main():
    db_path = os.environ.get("DATABASE_PATH", "app.db")
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA_SQL)
    ensure_participants_columns(conn)
    ensure_admin_columns(conn)
    ensure_category_columns(conn)
    ensure_location_tables(conn)
    ensure_race_details(conn)
    ensure_news_updates(conn)
    conn.execute(
        "INSERT OR IGNORE INTO admins (username, password, role) VALUES (?, ?, ?)",
        ("admin", "admin123", "admin"),
    )
    conn.executemany(
        "INSERT OR IGNORE INTO categories (name, category_group, min_age, max_age, description) "
        "VALUES (?, ?, ?, ?, ?)",
        DEFAULT_CATEGORIES,
    )
    conn.commit()
    conn.close()


def ensure_participants_columns(conn):
    cur = conn.execute("PRAGMA table_info(participants)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "age" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN age INTEGER")
    if "verification_status" not in existing:
        conn.execute(
            "ALTER TABLE participants ADD COLUMN verification_status TEXT DEFAULT 'VERIFIED'"
        )
    if "payment_status" not in existing:
        conn.execute(
            "ALTER TABLE participants ADD COLUMN payment_status TEXT DEFAULT 'UNPAID'"
        )
    if "id_verified" not in existing:
        conn.execute(
            "ALTER TABLE participants ADD COLUMN id_verified INTEGER DEFAULT 0"
        )
    if "check_in_at" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN check_in_at TEXT")
    if "signature" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN signature TEXT")
    if "terms_accepted" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN terms_accepted INTEGER DEFAULT 0")
    if "address" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN address TEXT")
    if "emergency_contact_person" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN emergency_contact_person TEXT")
    if "emergency_relationship" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN emergency_relationship TEXT")
    if "emergency_contact_number" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN emergency_contact_number TEXT")
    if "birthday" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN birthday TEXT")
    if "payment_method" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN payment_method TEXT")
    if "payment_proof" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN payment_proof TEXT")
    if "participant_photo" not in existing:
        conn.execute("ALTER TABLE participants ADD COLUMN participant_photo TEXT")


def ensure_category_columns(conn):
    cur = conn.execute("PRAGMA table_info(categories)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "category_group" not in existing:
        conn.execute("ALTER TABLE categories ADD COLUMN category_group TEXT")


def ensure_admin_columns(conn):
    cur = conn.execute("PRAGMA table_info(admins)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "is_active" not in existing:
        conn.execute("ALTER TABLE admins ADD COLUMN is_active INTEGER DEFAULT 1")


def ensure_location_tables(conn):
    conn.executescript(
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


def ensure_race_details(conn):
    conn.executescript(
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
    cur = conn.execute("PRAGMA table_info(race_details)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "hero_background_filename" not in existing:
        conn.execute(
            "ALTER TABLE race_details ADD COLUMN hero_background_filename TEXT"
        )
    conn.execute(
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


def ensure_news_updates(conn):
    conn.executescript(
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
    cur = conn.execute("PRAGMA table_info(news_updates)")
    existing = {row[1] for row in cur.fetchall()}
    cur.close()
    if "image_filename" not in existing:
        conn.execute("ALTER TABLE news_updates ADD COLUMN image_filename TEXT")


if __name__ == "__main__":
    main()
