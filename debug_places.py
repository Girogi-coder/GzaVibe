from app import app, db, Place

with app.app_context():
    total = Place.query.count()
    print(f"\n📊 Total places in DB: {total}\n")

    if total == 0:
        print("⚠️  Table is empty! You need to seed it.\n")
    else:
        print("First 5 places:")
        for p in Place.query.limit(5).all():
            print(f"  - {p.name} | city={p.city!r} | category={p.category}")
        print()

        # Test the exact query your function uses
        sample = Place.query.filter(Place.city.ilike('%delhi%')).all()
        print(f"🔍 Search 'delhi' (case-insensitive): {len(sample)} results")

        sample2 = Place.query.filter(Place.city.ilike('%Delhi%')).all()
        print(f"🔍 Search 'Delhi' (exact case):        {len(sample2)} results")
