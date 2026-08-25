from app import create_app, db
from app.models import Location

app = create_app()

coordinates = {
    "Bagrati Cathedral":                   (42.2773, 42.7043),
    "Prometheus Cave":                     (42.3967, 42.5989),
    "Kutaisi Botanical Garden":            (42.2697, 42.7089),
    "Motsameta Monastery":                 (42.2833, 42.6667),
    "Navenakhevi Cave":                    (42.3500, 42.6500),
    "Niko Berdzenishvili Museum":          (42.2671, 42.6976),
    "Okatse Canyon":                       (42.3833, 42.5667),
    "Geguti Palace":                       (42.2500, 42.6833),
    "Tskaltubo":                           (42.3333, 42.6000),
    "Giorgi Akhvlediani Museum":           (42.2689, 42.6981),
    "Mukhura Three-Tiered Waterfall":      (42.4167, 42.5500),
    "Kutaisi Central Square":              (42.2671, 42.6976),
    "Green Bazaar":                        (42.2694, 42.6958),
    "Okros Chardakhi (Golden Marquee)":    (42.2681, 42.6971),
    "Mtsvane Kvavila Pantheon":            (42.2750, 42.7000),
    "White Bridge":                        (42.2667, 42.7083),
    "Gaponov Street":                      (42.2678, 42.6989),
    "Museums":                             (42.2671, 42.6976),
    "Cable Car":                           (42.2800, 42.7050),
    "Kutaisi Opera Theatre":               (42.2689, 42.6994),
    "Art Gallery":                         (42.2675, 42.6983),
    "Museum of Sport":                     (42.2660, 42.6970),
    "Colchian Fountain in Imereti":        (42.2671, 42.6976),
}

with app.app_context():
    updated = 0
    for name, (lat, lng) in coordinates.items():
        loc = Location.query.filter(Location.name.ilike(f'%{name}%')).first()
        if loc:
            loc.latitude = lat
            loc.longitude = lng
            updated += 1
            print(f"✅ Updated: {name}")
        else:
            print(f"⚠️  Not found: {name}")
    db.session.commit()
    print(f"\n✅ Done! Updated {updated} locations.")
