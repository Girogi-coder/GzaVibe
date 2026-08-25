from app import db
from app import create_app  # try this first

flask_app = create_app()
with flask_app.app_context():
    db.create_all()
    print("✅ All tables created. Restart your Flask app.")
