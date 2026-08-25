# Run this ONCE from your project folder:
# python migrate.py

import sqlite3
import os
import glob

# Auto-find the .db file in the project folder
db_files = glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), '*.db'))

if not db_files:
    # Also check instance/ folder (Flask default)
    db_files = glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'instance', '*.db'))

if not db_files:
    print("❌ No .db file found. Check your SQLALCHEMY_DATABASE_URI in app.py")
    exit(1)

DB_PATH = db_files[0]
print(f"Found database: {DB_PATH}")

conn = sqlite3.connect(DB_PATH)
cur  = conn.cursor()

# Verify users table exists
cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
if not cur.fetchone():
    print("❌ 'users' table not found. Tables in this DB:")
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    print([r[0] for r in cur.fetchall()])
    conn.close()
    exit(1)

columns_to_add = [
    ("plan",                   "VARCHAR(20) DEFAULT 'free'"),
    ("plan_expires_at",        "DATETIME"),
    ("stripe_customer_id",     "VARCHAR(100)"),
    ("stripe_subscription_id", "VARCHAR(100)"),
]

for col_name, col_def in columns_to_add:
    try:
        cur.execute(f'ALTER TABLE users ADD COLUMN "{col_name}" {col_def}')
        print(f"✓ Added column: {col_name}")
    except sqlite3.OperationalError as e:
        if "duplicate column" in str(e):
            print(f"⚠ Already exists, skipping: {col_name}")
        else:
            raise

conn.commit()
conn.close()
print("\n✅ Done! Restart your Flask app.")
