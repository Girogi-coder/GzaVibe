# ── Add these columns to your User model in app.py ───────────────────────────

class User(db.Model):
    __tablename__ = 'users'
    id           = db.Column(db.Integer, primary_key=True)
    name         = db.Column(db.String(100), nullable=False)
    email        = db.Column(db.String(120), unique=True, nullable=False)
    password     = db.Column(db.String(255), nullable=False)
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)

    # ── Subscription fields (add these) ──────────────────────────────────────
    plan                    = db.Column(db.String(20), default='free')
    # values: 'free' | 'premium' | 'premium_plus'

    plan_expires_at         = db.Column(db.DateTime, nullable=True)
    stripe_customer_id      = db.Column(db.String(100), nullable=True)
    stripe_subscription_id  = db.Column(db.String(100), nullable=True)


# ── Add plan to session at login ──────────────────────────────────────────────
# Inside your login route, after verifying password:

session['user_id']   = user.id
session['user_name'] = user.name
session['plan']      = user.plan   # ← add this line


# ── Helper: check if user has a given plan or above ──────────────────────────
PLAN_RANK = {'free': 0, 'premium': 1, 'premium_plus': 2}

def has_plan(required: str) -> bool:
    """Check if the logged-in user has at least the required plan."""
    user_plan = session.get('plan', 'free')
    return PLAN_RANK.get(user_plan, 0) >= PLAN_RANK.get(required, 0)

# Usage in routes:
#   if not has_plan('premium'):
#       return jsonify({'error': 'Upgrade to Premium to access Hidden Gems for all cities.'}), 403


# ── After adding columns, run this once to migrate ───────────────────────────
# with app.app_context():
#     db.create_all()   # adds new columns if using SQLite
#
# For PostgreSQL use Flask-Migrate:
#   flask db migrate -m "add subscription fields"
#   flask db upgrade