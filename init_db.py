import sqlite3
from pathlib import Path

db_path = Path(__file__).parent / "data" / "university.db"
db_path.parent.mkdir(exist_ok=True)

connection = sqlite3.connect(db_path)

connection.execute("""
    CREATE TABLE IF NOT EXISTS schedule (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_name TEXT NOT NULL,
        weekday INTEGER NOT NULL,
        week_type INTEGER NOT NULL,
        start_time TEXT NOT NULL,
        subject TEXT NOT NULL,
        classroom TEXT
    )
""")

connection.commit()
connection.close()

print("База данных успешно создана")