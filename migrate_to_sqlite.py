"""
Migrates all 23 locations from PostgreSQL into the SQLite localscout.db.
Run once from the project root:
    .venv\Scripts\python.exe migrate_to_sqlite.py
"""
import os
import sqlite3
import psycopg2
from dotenv import load_dotenv

load_dotenv()

# ── 1. Pull data from PostgreSQL ──────────────────────────────────────────────
pg = psycopg2.connect(
    dbname="localscout",
    user="postgres",
    password=os.getenv("DB_PASSWORD"),
    host="localhost",
    port="5432"
)
pg_cur = pg.cursor()
pg_cur.execute("""
    SELECT name, description, history, latitude, longitude, category, created_at
    FROM locations
""")
rows = pg_cur.fetchall()
pg_cur.close()
pg.close()
print(f"Fetched {len(rows)} rows from PostgreSQL.")

# ── 2. Insert into SQLite ─────────────────────────────────────────────────────
sq = sqlite3.connect('instance/localscout.db')
sq_cur = sq.cursor()

inserted = 0
skipped  = 0
for row in rows:
    name, description, history, lat, lng, category, created_at = row

    # Skip if already exists by name
    sq_cur.execute("SELECT id FROM locations WHERE name = ?", (name,))
    if sq_cur.fetchone():
        print(f"  SKIP (already exists): {name}")
        skipped += 1
        continue

    sq_cur.execute("""
            INSERT INTO locations (name, description, history, latitude, longitude, category, city, created_at, user_id)
            VALUES (?, ?, ?, ?, ?, ?, 'Kutaisi', ?, 1)
        """, (name, description or '', history or '', lat, lng, category, str(created_at)))
    inserted += 1
    print(f"  INSERTED: {name}")

sq.commit()
sq.close()

print(f"\nDone. Inserted: {inserted}, Skipped: {skipped}")