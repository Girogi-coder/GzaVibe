from app import create_app, db
from app.models import User, Location

app = create_app()

with app.app_context():
    # Create a default admin user first
    user = User(username="admin", email="admin@localscout.com")
    db.session.add(user)
    db.session.flush()  # gets the user.id without full commit

    places = [
        {"name": "Bagrati Cathedral", "category": "Historical"},
        {"name": "Prometheus Cave", "category": "Nature"},
        {"name": "Kutaisi Botanical Garden", "category": "Nature"},
        {"name": "Motsameta Monastery", "category": "Historical"},
        {"name": "Navenakhevi Cave", "category": "Nature"},
        {"name": "Niko Berdzenishvili Museum", "category": "Museum"},
        {"name": "Okatse Canyon", "category": "Nature"},
        {"name": "Geguti Palace", "category": "Historical"},
        {"name": "Tskaltubo", "category": "Nature"},
        {"name": "Giorgi Akhvlediani Museum", "category": "Museum"},
        {"name": "Mukhura Three-Tiered Waterfall", "category": "Nature"},
        {"name": "Kutaisi Central Square", "category": "Landmark"},
        {"name": "Green Bazaar", "category": "Market"},
        {"name": "Okros Chardakhi (Golden Marquee)", "category": "Landmark"},
        {"name": "Mtsvane Kvavila Pantheon", "category": "Historical"},
        {"name": "White Bridge", "category": "Landmark"},
        {"name": "Gaponov Street", "category": "Landmark"},
        {"name": "Museums", "category": "Museum"},
        {"name": "Cable Car", "category": "Attraction"},
        {"name": "Kutaisi Opera Theatre", "category": "Culture"},
        {"name": "Art Gallery", "category": "Culture"},
        {"name": "Museum of Sport", "category": "Museum"},
        {"name": "Colchian Fountain in Imereti", "category": "Landmark"},
    ]

    for place in places:
        location = Location(
            name=place["name"],
            category=place["category"],
            description="",
            latitude=0.0,
            longitude=0.0,
            user_id=user.id
        )
        db.session.add(location)

    db.session.commit()
    print(f"✅ Admin user created and {len(places)} places added!")