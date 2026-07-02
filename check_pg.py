import os
from dotenv import load_dotenv
load_dotenv()

try:
    import psycopg2
    conn = psycopg2.connect(
        dbname="localscout",
        user="postgres",
        password=os.getenv("DB_PASSWORD"),
        host="localhost",
        port="5432"
    )
    cur = conn.cursor()

    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
    print("Tables:", cur.fetchall())

    cur.execute("SELECT COUNT(*) FROM locations")
    print("Locations count:", cur.fetchone())

    cur.execute("SELECT id, name, city, category FROM locations LIMIT 10")
    print("Sample rows:")
    for row in cur.fetchall():
        print(" ", row)

    cur.close()
    conn.close()

except Exception as e:
    print("Error:", e)