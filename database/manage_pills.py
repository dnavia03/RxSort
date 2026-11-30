"""Read-only catalog inspection. Edit verified metadata separately."""
import argparse
from contextlib import closing
import sqlite3
from config import DATABASE_PATH

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id", type=int)
    a = p.parse_args()
    with closing(sqlite3.connect(DATABASE_PATH.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM pills" if a.id is None else "SELECT * FROM pills WHERE pill_id = ?", () if a.id is None else (a.id,))
        for row in rows:
            print(dict(row))

if __name__ == "__main__":
    main()
