import sqlite3

conn = sqlite3.connect('instance/localscout.db')
cur = conn.cursor()

cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
print('Tables:', cur.fetchall())

try:
    cur.execute('SELECT COUNT(*) FROM locations')
    print('Locations count:', cur.fetchone())
    cur.execute('SELECT id, name, city, category FROM locations LIMIT 5')
    print('Sample rows:')
    for row in cur.fetchall():
        print(' ', row)
except Exception as e:
    print('Error:', e)

conn.close()