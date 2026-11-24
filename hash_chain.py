
import sqlite3
import hashlib


def get_db():
    return sqlite3.connect("data/activity.db")


def make_table():
    db = get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS hash_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event TEXT,
            prev_hash TEXT,
            hash TEXT
        )
    """)
    db.commit()
    db.close()


def add_event(event):
    db = get_db()
    cursor = db.cursor()

    cursor.execute(
        "SELECT hash FROM hash_log ORDER BY id DESC LIMIT 1"
    )

    last = cursor.fetchone()

    if last is None:
        prev_hash = "0" * 64
    else:
        prev_hash = last[0]

    text = prev_hash + event
    new_hash = hashlib.sha256(text.encode()).hexdigest()

    cursor.execute(
        "INSERT INTO hash_log (event, prev_hash, hash) VALUES (?, ?, ?)",
        (event, prev_hash, new_hash)
    )

    db.commit()
    db.close()


make_table()
