"""Read the prototype's single medication catalog."""
import sqlite3
from contextlib import closing
from config import DATABASE_PATH

def get_pill_by_id(pill_id):
    with closing(sqlite3.connect(DATABASE_PATH.as_uri() + "?mode=ro", uri=True)) as conn:
        return conn.execute("SELECT * FROM pills WHERE pill_id = ?", (pill_id,)).fetchone()

def get_pill_record(pill_id):
    with closing(sqlite3.connect(DATABASE_PATH.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM pills WHERE pill_id = ?", (pill_id,)).fetchone()
        return dict(row) if row else None
