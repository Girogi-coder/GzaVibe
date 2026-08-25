# Run this ONCE from your project folder:
# python fix_db.py

import sqlite3
import os
import glob

# Find ALL .db files in the project
search_dirs = [
    os.path.dirname(os.path.abspath(__file__)),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'instance'),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app'),
]

db_files = []
for d in search_dirs:
    db_files += glob.glob(os.path.join(d, '*.db'))

print("All .db files found:")
for f in db_files:
    print(f"  {f}")

# Check each one for the users table
target = None
for path in db_files:
    try:
        conn = sqlite3.connect(path)
        cur  = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
        if cur.fetchone():
            print(f"\n✓ Found 'users' table in: {path}")
            target = path
            conn.close()
            break
        conn.close()
    except Exception as e:
        print(f"  Could not open {path}: {e}")

if not target:
    print("\n❌ Could not find 'users' table in any .db file.")
    print("Check your app.py for SQLALCHEMY_DATABASE_URI to find the correct path.")
    exit(1)

# Add missing columns
conn = sqlite3.connect(target)
cur  = conn.cursor()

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
