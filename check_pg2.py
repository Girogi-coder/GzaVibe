import os
from dotenv import load_dotenv
load_dotenv()

import psycopg2
conn = psycopg2.connect(
    dbname="localscout",
    user="postgres",
    password=os.getenv("DB_PASSWORD"),
    host="localhost",
    port="5432"
)
cur = conn.cursor()

# Show all columns
cur.execute("""
    SELECT column_name, data_type
    FROM information_schema.columns
    WHERE table_name = 'locations'
    ORDER BY ordinal_position
""")
print("Columns:")
for row in cur.fetchall():
    print(" ", row)

# Show sample rows (all columns)
cur.execute("SELECT * FROM locations LIMIT 5")
rows = cur.fetchall()
print("\nSample rows:")
for row in rows:
    print(" ", row)

cur.close()
conn.close()