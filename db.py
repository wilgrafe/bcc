import sqlite3
from flask import current_app, g


def get_db():
    if "db" not in g:
        db_path = current_app.config["DATABASE_PATH"]
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


def query_one(query, params=()):
    cur = get_db().execute(query, params)
    row = cur.fetchone()
    cur.close()
    return dict(row) if row else None


def query_all(query, params=()):
    cur = get_db().execute(query, params)
    rows = cur.fetchall()
    cur.close()
    return [dict(row) for row in rows]


def execute(query, params=()):
    db = get_db()
    cur = db.execute(query, params)
    db.commit()
    cur.close()
